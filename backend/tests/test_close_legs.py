"""到價自動減碼: confirmed local conditions that fire the native market close once."""
import pytest

from backend.close_legs import CloseLegs, LegMonitor, reached
from backend.engine import DomainError
from backend.tests.test_broker_close import service
from decimal import Decimal as D


def legs_for(tmp_path, side='BUY'):
    orders = service(tmp_path, side)            # position 123: 0.1025 lot, bid 2500.00 / ask 2500.30
    orders.stream.value['connection_status'] = 'CONNECTED'
    legs = CloseLegs(orders, tmp_path / 'legs.sqlite3')
    orders.legs = legs
    return orders, legs


def confirmed(orders, legs, kind='TP', price='2510.00', pct='50', key='k1'):
    draft = legs.create_draft(orders.stream.snapshot(), '123', kind=kind, trigger_price=price, volume_pct=pct)
    return legs.confirm(draft['id'], draft['revision'], key, orders.stream.snapshot())


def move(orders, bid, ask):
    orders.stream.value['quote'].update(bid=bid, ask=ask)


def test_trigger_side_follows_the_closing_quote():
    assert reached('TP', 'BUY', D('2510'), D('2510'), D('2510.3'))
    assert not reached('TP', 'SELL', D('2490'), D('2489'), D('2490.3'))   # a short closes at the ask
    assert reached('SL', 'SELL', D('2505'), D('2504.8'), D('2505.1'))


def test_a_condition_is_reviewed_then_confirmed_and_sends_nothing_until_the_price_is_reached(tmp_path):
    orders, legs = legs_for(tmp_path)
    draft = legs.create_draft(orders.stream.snapshot(), '123', kind='TP', trigger_price='2510.00', volume_pct='50')
    assert (draft['lot'], draft['pct'], draft['trigger_price']) == ('0.05', '48.78', '2510.00')
    assert '本機後端開著' in draft['explanation'] and 'account_key' not in draft
    leg = legs.confirm(draft['id'], draft['revision'], 'k1', orders.stream.snapshot())
    assert leg['status'] == 'ACTIVE' and legs.confirm(draft['id'], 1, 'k1', orders.stream.snapshot())['id'] == leg['id']
    assert legs.check(orders.stream.snapshot()) == [] and orders.stream.calls == []
    move(orders, '2510.00', '2510.30')
    assert legs.check(orders.stream.snapshot()) == [leg['id']]
    assert orders.stream.calls == [dict(orders.stream.calls[0], intent='CLOSE', position_id='123', volume_cents=500,
                                        position_volume_cents=1025)]
    assert legs.check(orders.stream.snapshot()) == []                      # fires at most once
    assert len(orders.stream.calls) == 1
    assert legs.list('demo-A')[0]['status'] == 'SENT'                       # broker said ACCEPTED


def test_conditions_already_reached_or_over_the_held_volume_are_refused(tmp_path):
    orders, legs = legs_for(tmp_path)
    for kind, price in (('TP', '2499.00'), ('SL', '2501.00')):
        with pytest.raises(DomainError, match='平倉／減碼'):
            legs.create_draft(orders.stream.snapshot(), '123', kind=kind, trigger_price=price, volume_pct='50')
    confirmed(orders, legs, 'TP', '2510.00', '50')
    with pytest.raises(DomainError, match='會超過持有'):
        legs.create_draft(orders.stream.snapshot(), '123', kind='SL', trigger_price='2490.00', volume_pct='60')
    assert legs.create_draft(orders.stream.snapshot(), '123', kind='SL', trigger_price='2490.00', volume_pct='50')['lot'] == '0.05'
    with pytest.raises(DomainError, match='剩下的不夠'):                      # a manual 減碼 may not starve it
        orders.create_close(orders.stream.snapshot(), '123', volume_pct='75')
    assert orders.create_close(orders.stream.snapshot(), '123')['partial'] is False


def test_stale_quotes_never_fire_and_a_vanished_position_voids_the_condition(tmp_path):
    orders, legs = legs_for(tmp_path)
    leg = confirmed(orders, legs)
    move(orders, '2511.00', '2511.30')
    orders.stream.value['quote']['age_seconds'] = 9
    assert legs.check(orders.stream.snapshot()) == [] and orders.stream.calls == []
    orders.stream.value['quote']['age_seconds'] = .1
    orders.stream.value['account']['positions'] = []
    legs.check(orders.stream.snapshot())
    assert legs.list('demo-A')[0]['status'] == 'ACTIVE'                     # one read is not enough
    legs.check(orders.stream.snapshot())
    assert legs.list('demo-A')[0]['status'] == 'VOIDED' and orders.stream.calls == []
    with pytest.raises(DomainError):
        legs.cancel(leg['id'], 'demo-A')


def test_a_refused_trigger_re_arms_and_a_crash_mid_send_is_never_resent(tmp_path, monkeypatch):
    orders, legs = legs_for(tmp_path)
    leg = confirmed(orders, legs)
    move(orders, '2511.00', '2511.30')
    monkeypatch.setattr(orders, 'trigger_close', lambda *a: (_ for _ in ()).throw(DomainError('報價變動超過 0.50 美元')))
    legs.check(orders.stream.snapshot())
    row = legs.list('demo-A')[0]
    assert row['status'] == 'ACTIVE' and '稍後重試' in row['note']
    with legs._db() as db:                                                  # simulate a crash after the claim
        db.execute("UPDATE legs SET status='SENDING' WHERE id=?", (leg['id'],))
    legs._open = None
    legs.check(orders.stream.snapshot())
    assert legs.list('demo-A')[0]['status'] == 'UNKNOWN' and orders.stream.calls == []


def test_user_can_cancel_an_active_condition_and_the_monitor_skips_empty_stores(tmp_path):
    orders, legs = legs_for(tmp_path)
    leg = confirmed(orders, legs)
    assert legs.cancel(leg['id'], 'demo-A')['status'] == 'CANCELLED'
    with pytest.raises(DomainError):
        legs.cancel(leg['id'], 'demo-B')
    calls = []
    assert LegMonitor(legs, lambda: calls.append(1)).tick() == [] and calls == []


def test_live_orders_accept_the_arguments_a_triggered_condition_sends(monkeypatch):
    # 2026-11-23 LIVE: two fired 到價自動減碼 conditions ended UNKNOWN and never reached the broker,
    # because LiveBrokerOrders.create_close rejected volume_cents/_from_leg with a TypeError.
    import inspect
    from backend.broker_orders import BrokerOrders
    from backend.live_orders import LiveBrokerOrders
    base = set(inspect.signature(BrokerOrders.create_close).parameters) - {'self'}
    live = inspect.signature(LiveBrokerOrders.create_close).parameters
    assert base <= set(live) or any(p.kind is p.VAR_KEYWORD for p in live.values())
    seen = {}
    monkeypatch.setattr(BrokerOrders, 'create_close', lambda self, snapshot, position_id, **kw: seen.update(kw, position_id=position_id) or {'id': 'd1', 'revision': 1})
    monkeypatch.setattr(BrokerOrders, 'confirm', lambda self, draft_id, revision, key: {'status': 'ACCEPTED', 'key': key})
    orders = LiveBrokerOrders.__new__(LiveBrokerOrders)
    monkeypatch.setattr(orders, '_limits', lambda: None)
    draft_id, receipt = orders.trigger_close({}, 'p-live', 200, 'leg-abc')
    assert (draft_id, receipt['key']) == ('d1', 'leg-abc')
    assert seen == dict(volume_cents=200, _from_leg=True, position_id='p-live')
