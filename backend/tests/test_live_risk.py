from copy import deepcopy
from datetime import datetime, timezone

import pytest

from backend.engine import DomainError
from backend.live_risk import LiveLimits, check_live_open


def snapshot():
    return {
        'environment': 'live', 'source': 'ctrader_live_xauusd',
        'order_connection': True, 'token_scope': 'TRADE',
        'quote': {'status': 'CURRENT', 'bid': '2500.00', 'ask': '2500.20',
                  'age_seconds': 0.1, 'source_time_utc': datetime.now(timezone.utc).isoformat()},
        'account': {'status': 'CURRENT', 'currency': 'USD', 'account_key': 'live-hash',
                    'equity': '10000', 'positions': [], 'pending_orders': [],
                    'all_positions_count': 0, 'all_pending_orders_count': 0},
        'symbol': {'lot_size_cents': 10000, 'min_volume_cents': 100,
                   'max_volume_cents': 1000000, 'step_volume_cents': 100, 'digits': 2},
    }


def draft():
    return {'environment': 'live', 'side': 'BUY', 'order_type': 'MARKET',
            'lot': '0.10', 'price': '2500.20', 'sl': '2490.20',
            'volume_cents': 1000, 'lot_size_cents': 10000,
            'account_key': 'live-hash'}


def margin():
    return {'status': 'AVAILABLE', 'currency': 'USD', 'buy': '850.00',
            'sell': '850.00'}


def limits():
    return LiveLimits('200.00')


def test_live_open_requires_explicit_positive_limits_and_stop():
    with pytest.raises(DomainError, match='上限'):
        LiveLimits('')
    with pytest.raises(DomainError, match='上限'):
        LiveLimits('0')
    row = draft(); row['sl'] = None
    with pytest.raises(DomainError, match='停損'):
        check_live_open(snapshot(), row, limits(), margin())


def test_live_open_checks_stop_loss_gross_lots_and_broker_margin():
    result = check_live_open(snapshot(), draft(), limits(), margin())
    assert result['stop_loss_usd'] == '100.00'
    assert result['gross_after_lot'] == '0.10'
    assert result['broker_margin_usd'] == '850.00'
    row = draft(); row['sl'] = '2470.20'
    with pytest.raises(DomainError, match='單筆停損') as caught:
        check_live_open(snapshot(), row, limits(), margin())
    # The rejection names the loss, the cap and the farthest allowed stop distance.
    assert '300.00' in str(caught.value) and '200' in str(caught.value) and '20.00' in str(caught.value)
    # No local gross-lots cap since 2026-11-13: existing exposure only shows in the result.
    state = snapshot(); state['account']['pending_orders'] = [{'volume_units': '50', 'limit_price': '2500', 'sl': '2490'}]
    state['account']['all_pending_orders_count'] = 1
    assert check_live_open(state, draft(), limits(), margin())['gross_after_lot'] == '0.60'
    with pytest.raises(DomainError, match='保證金'):
        check_live_open(snapshot(), draft(), limits(), None)


def test_live_open_fails_closed_on_environment_scope_account_and_unknown_exposure():
    for change in ('environment', 'token_scope', 'account_key', 'all_positions_count', 'currency'):
        state, row = snapshot(), draft()
        if change == 'account_key': row['account_key'] = 'other'
        elif change == 'all_positions_count': state['account'][change] = 1
        elif change == 'currency': state['account'][change] = 'EUR'
        else: state[change] = 'demo' if change == 'environment' else 'VIEW'
        with pytest.raises(DomainError):
            check_live_open(state, row, limits(), margin())
    state = deepcopy(snapshot()); state['account']['equity'] = '0'
    with pytest.raises(DomainError, match='淨值'):
        check_live_open(state, draft(), limits(), margin())


def test_live_open_fails_closed_on_malformed_quote_age():
    for age in ('NaN', 'not-a-time', None, -1, 6):
        state = snapshot()
        state['quote']['age_seconds'] = age
        with pytest.raises(DomainError, match='報價'):
            check_live_open(state, draft(), limits(), margin())


def _holding(side, used_margin='72.30'):
    state = snapshot()
    state['account'].update(equity='84.10', all_positions_count=1, positions=[
        {'id': '1', 'side': side, 'volume_units': '2.00', 'entry': '2500.00', 'sl': '2510.00', 'used_margin': used_margin}])
    return state


def _small(side='SELL'):
    row = draft()
    row.update(side=side, lot='0.02', volume_cents=200, price='2500.00', sl='2508.00' if side == 'SELL' else '2492.00')
    return row


def test_live_open_requires_free_margin_after_existing_positions():
    # 2026-11-24 LIVE: equity 84.10 already used 72.30; a second 0.02 SELL needing 72.40
    # passed the equity-only check and cTrader rejected it with NOT_ENOUGH_MONEY.
    need = {'status': 'AVAILABLE', 'currency': 'USD', 'buy': '72.40', 'sell': '72.40'}
    with pytest.raises(DomainError, match='可用保證金') as caught:
        check_live_open(_holding('SELL'), _small('SELL'), limits(), need)
    assert caught.value.status == 409 and '11.80' in str(caught.value)
    state = _holding('SELL'); state['account']['equity'] = '200'
    assert check_live_open(state, _small('SELL'), limits(), need)['free_margin_usd'] == '127.70'


def test_free_margin_rule_leaves_opposite_side_to_broker_and_fails_closed_on_missing_margin():
    need = {'status': 'AVAILABLE', 'currency': 'USD', 'buy': '72.40', 'sell': '72.40'}
    # A hedge may not add margin under cTrader's hedged-margin modes: keep the equity rule.
    assert check_live_open(_holding('SELL'), _small('BUY'), limits(), need)['broker_margin_usd'] == '72.40'
    with pytest.raises(DomainError, match='已用保證金'):
        check_live_open(_holding('SELL', used_margin=None), _small('SELL'), limits(), need)
