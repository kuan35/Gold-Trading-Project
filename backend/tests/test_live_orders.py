from copy import deepcopy

import pytest

from backend.engine import DomainError
from backend.live_orders import LiveBrokerOrders
from backend.live_risk import LiveLimits
from backend.tests.test_live_risk import snapshot, margin


class FakeLiveStream:
    def __init__(self):
        self.value = snapshot()
        self.calls = []

    def snapshot(self):
        return deepcopy(self.value)

    def expected_margin(self, _snapshot, _volume):
        return margin()

    def place_order(self, command):
        self.calls.append(command)
        return {'client_order_id': command['client_order_id'], 'status': 'ACCEPTED', 'order_id': '123'}

    def order_status(self, _ident):
        return None


def create(service, **changes):
    kwargs = dict(side='BUY', lot='0.10', order_type='MARKET', limit_price=None,
                  sl='2490.20', tp='2510.20', retrieval={'total': 0})
    kwargs.update(changes)
    return service.create(service.stream.snapshot(), **kwargs)


def service(tmp_path, stream=None):
    stream = stream or FakeLiveStream()
    return LiveBrokerOrders(stream, tmp_path / 'live.sqlite3', limits_provider=lambda: LiveLimits('200'))


def test_live_order_requires_stop_and_no_send_before_human_confirm(tmp_path):
    orders = service(tmp_path)
    with pytest.raises(DomainError, match='停損'):
        create(orders, sl=None)
    reviewed = create(orders)
    assert reviewed['environment'] == 'live'
    assert reviewed['risk']['live']['stop_loss_usd'] == '100.00'
    assert orders.stream.calls == []
    result = orders.confirm(reviewed['id'], 1, 'human-confirm')
    assert result['status'] == 'ACCEPTED'
    assert len(orders.stream.calls) == 1
    assert orders.stream.calls[0]['client_order_id'].startswith('gd-live-')
    assert orders.confirm(reviewed['id'], 1, 'human-confirm')['status'] == 'ACCEPTED'
    assert len(orders.stream.calls) == 1


def test_live_refuses_position_tied_limit_close_and_changed_account(tmp_path):
    orders = service(tmp_path)
    orders.stream.value['account']['positions'] = [dict(id='7', side='SELL', volume_units='20', entry='2500.00')]
    with pytest.raises(DomainError, match='到價自動減碼'):
        orders.create_close(orders.stream.snapshot(), '7', order_type='LIMIT', limit_price='2400.00', volume_pct='50')
    orders.stream.value['account']['positions'] = []
    reviewed = create(orders)
    orders.stream.value['account']['account_key'] = 'different'
    with pytest.raises(DomainError):
        orders.confirm(reviewed['id'], 1, 'human-confirm')
    assert orders.stream.calls == []


def test_live_fails_closed_if_margin_or_limits_disappear_at_confirmation(tmp_path):
    orders = service(tmp_path)
    reviewed = create(orders)
    orders.stream.expected_margin = lambda _snapshot, _volume: None
    with pytest.raises(DomainError, match='保證金'):
        orders.confirm(reviewed['id'], 1, 'human-confirm')
    assert orders.stream.calls == []


def test_live_partial_close_uses_the_same_reviewed_flow(tmp_path):
    orders = service(tmp_path)
    orders.stream.value['account']['positions'] = [dict(id='7', side='SELL', volume_units='20', entry='2500.00')]
    draft = orders.create_close(orders.stream.snapshot(), '7', volume_pct='25')
    assert draft['environment'] == 'live' and draft['lot'] == '0.05' and draft['remaining_lot'] == '0.15'
    assert orders.stream.calls == []
    orders.confirm(draft['id'], draft['revision'], 'owner-confirm')
    assert orders.stream.calls[0]['volume_cents'] == 500 and orders.stream.calls[0]['position_volume_cents'] == 2000


def test_first_check_waits_for_the_broker_margin_reply(tmp_path, monkeypatch):
    # The margin query is nonblocking: the first call only asks the broker.
    stream = FakeLiveStream()
    replies = [None, None, margin()]
    stream.expected_margin = lambda _snapshot, _volume: replies.pop(0) if replies else margin()
    reviewed = create(service(tmp_path, stream))
    assert reviewed['risk']['live']['broker_margin_usd']
    from backend import live_orders
    monkeypatch.setattr(live_orders, 'MARGIN_WAIT_SECONDS', 0.3)
    silent = FakeLiveStream()
    silent.expected_margin = lambda _snapshot, _volume: None
    with pytest.raises(DomainError, match='預估保證金尚未就緒'):    # a broker that never answers still blocks
        create(service(tmp_path / 'silent', silent))


def test_a_check_racing_an_account_change_says_to_check_again(tmp_path, monkeypatch):
    from backend import live_orders
    monkeypatch.setattr(live_orders, 'MARGIN_WAIT_SECONDS', 2)
    stream = FakeLiveStream()
    replies = [None, dict(status='UNAVAILABLE')]
    def margin_reply(_snapshot, _volume):
        if replies:
            return replies.pop(0)
        stream.value['account']['all_pending_orders_count'] = 1     # an order changed meanwhile
        stream.value['account']['pending_orders'] = [dict(id='9', side='SELL', volume_units='2')]
        return None
    stream.expected_margin = margin_reply
    with pytest.raises(DomainError, match='請再按一次'):
        create(service(tmp_path, stream))
    assert stream.calls == []
