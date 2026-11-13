from decimal import Decimal
from types import SimpleNamespace

import pytest

from backend import trade_advice as advice


def outcome(entry='100', close='102', *, end=1800, low='99', high='103'):
    return {'anchor_price': entry, 'anchor_time': end - 1800, 'horizons': {'30': {
        'status': 'AVAILABLE', 'end_time': end, 'bars': [
            {'time': end - 1800 + i * 300, 'open': entry, 'close': close,
             'high': high, 'low': low, 'observed_minutes': 5} for i in range(6)
        ],
    }}}


COSTS = {'baseline_usd_per_oz': '0.20', 'stress_usd_per_oz': '0.40'}


@pytest.mark.parametrize(('state', 'side'), [
    ('ABOVE', 'BUY'), ('LOWER_RECLAIM', 'BUY'), ('BELOW', 'SELL'),
    ('UPPER_RECLAIM', 'SELL'), ('BOTH_RECLAIM', None),
])
def test_signal_direction(monkeypatch, state, side):
    monkeypatch.setattr(advice, 'market_features', lambda _: {'event': state})
    assert advice.signal_for_query({})['side'] == side


def test_pair_shares_market_window_and_subtracts_cost():
    pair = advice.measure_pair(outcome(), COSTS)
    assert pair['BUY']['baseline_pct'] == Decimal('1.8')
    assert pair['SELL']['stress_pct'] == Decimal('-2.4')
    assert pair['SELL']['mae_pct'] == Decimal('3')


def advice_for(monkeypatch, *, count=10, loss=False, costs=COSTS, future=False, side=None, risk=None, close='102'):
    rows = [{'case_id': str(i), 'group': str(i)} for i in range(count)]
    index = SimpleNamespace(
        rank_for_advice=lambda query, exclude_group: rows,
        lookup={str(i): {'side': 'BUY', 'entry': '100', 'exit': '98' if loss else '101'} for i in range(count)},
        descriptions={str(i): {'end_5m': i, 'end_1h': i} for i in range(count)},
        tick_volume_store=object(),
    )
    monkeypatch.setattr(advice, 'market_features', lambda _: {'event': 'ABOVE'})
    store = SimpleNamespace(get=lambda ident, as_of: outcome(close=close, end=2001 if future else 1900))
    return advice.trade_advice(index, {'as_of': 2000}, store, costs, side=side, risk=risk)


def test_one_mature_pair_can_support_advice_but_zero_or_future_pairs_cannot(monkeypatch):
    assert advice_for(monkeypatch, count=1)['action'] == 'BUY'
    assert advice_for(monkeypatch, count=1)['simulations']['count'] == 1
    assert advice_for(monkeypatch, count=9)['action'] == 'BUY'
    assert advice_for(monkeypatch, count=0)['reason_code'] == 'INSUFFICIENT_PAIRS'
    future=advice_for(monkeypatch,count=1,future=True)
    assert future['simulations']['count'] == 0 and future['reason_code']=='INSUFFICIENT_PAIRS'


def test_one_pair_still_checks_cost_original_losses_and_risk_budget(monkeypatch):
    assert advice_for(monkeypatch,count=1,costs=None)['reason_code']=='COST_UNAVAILABLE'
    assert advice_for(monkeypatch,count=1,loss=True)['reason_code']=='ORIGINAL_CONFLICT'
    assert advice_for(monkeypatch,count=1,side='BUY',risk={'over_budget':True,'suggested_lot':'.01'})['action']=='ADJUST'


def test_waits_for_cost_and_conflicting_original(monkeypatch):
    assert advice_for(monkeypatch, costs=None)['reason_code'] == 'COST_UNAVAILABLE'
    assert advice_for(monkeypatch, close='100.30')['reason_code'] == 'STRESS_COST'
    assert advice_for(monkeypatch, loss=True)['reason_code'] == 'ORIGINAL_CONFLICT'
    assert advice_for(monkeypatch, side='SELL')['action'] == 'WAIT'


def test_adjust_preserves_direction(monkeypatch):
    assert advice_for(monkeypatch, side='BUY', risk={'over_budget': True, 'suggested_lot': '.01'})['action'] == 'ADJUST'


def test_draft_bar_with_both_levels_stays_ambiguous():
    rows = outcome(low='96', high='104')['horizons']['30']['bars']
    assert advice.scenario_result(rows, {'side': 'BUY', 'entry': '100', 'sl': '97', 'tp': '103'}) == 'ambiguous'


def test_in_range_wait_names_the_closing_price_that_would_confirm_the_side(monkeypatch):
    monkeypatch.setattr(advice, 'market_features', lambda _: {
        'event': 'IN_RANGE', 'reference_high': '3910.00', 'reference_low': '3905.00', 'reference_buffer': '0.97'})
    index = SimpleNamespace(rank_for_advice=lambda q, g: [], lookup={}, descriptions={})
    sell = advice.trade_advice(index, {'as_of': 2000}, None, COSTS, side='SELL', risk={'equity_pct': '2.1884'})
    assert sell['trigger'] == {'side': 'SELL', 'price': '3904.03', 'relation': 'BELOW'}
    assert '3904.03' in sell['reason'] and sell['draft']['equity_pct'] == '2.1884'
    assert advice.trade_advice(index, {'as_of': 2000}, None, COSTS, side='BUY')['trigger']['price'] == '3910.97'
    assert advice.trade_advice(index, {'as_of': 2000}, None, COSTS)['trigger'] is None   # no side, no price


def test_a_side_already_signalled_needs_no_trigger_price(monkeypatch):
    monkeypatch.setattr(advice, 'market_features', lambda _: {
        'event': 'BELOW', 'reference_high': '3910', 'reference_low': '3905', 'reference_buffer': '1'})
    index = SimpleNamespace(rank_for_advice=lambda q, g: [], lookup={}, descriptions={})
    assert advice.trade_advice(index, {'as_of': 2000}, None, COSTS, side='SELL')['trigger'] is None


def test_reference_sizing_travels_with_the_draft(monkeypatch):
    risk = dict(stop_loss_usd='218.40', equity_pct='2.1884', budget_usd=None, suggested_lot=None,
                reference_pct='1', reference_budget_usd='99.80', reference_lot='0.09')
    draft = advice_for(monkeypatch, count=1, side='BUY', risk=risk)['draft']
    assert (draft['reference_lot'], draft['reference_budget_usd'], draft['reference_pct']) == ('0.09', '99.80', '1')


def test_frozen_advice_adds_a_one_percent_reference_only_without_a_budget(monkeypatch):
    from backend import app
    sized = []
    def size(snapshot, draft, *, risk_usd=None, equity_pct=None, now=None):
        sized.append((risk_usd, equity_pct))
        if equity_pct == '1':
            return dict(status='AVAILABLE', lot='0.09', budget_usd='99.80')
        return dict(status='UNAVAILABLE', lot=None, budget_usd=risk_usd and '300.00')
    seen = {}
    monkeypatch.setattr(app, 'ticket_preview', lambda *a, **k: dict(status='UNAVAILABLE'))
    monkeypatch.setattr(app, 'size_for_risk', size)
    monkeypatch.setattr(app, 'trade_advice', lambda *a, risk=None, **k: seen.update(risk=risk) or dict(side='SELL', action='WAIT'))
    monkeypatch.setattr(app, 'protection_advice', lambda *a, **k: {})
    draft = dict(side='SELL', order_type='MARKET', lot='0.2', sl='3920')
    for pct, budget, expect in (('2.1884', None, '0.09'), ('0.8', None, None), ('2.1884', '300', None)):
        monkeypatch.setattr(app, 'risk_summary', lambda *a, **k: dict(stop_loss_usd='218.40', stop_equity_pct=pct))
        sized.clear()
        app._frozen_trade_advice({}, {}, 'SELL', dict(draft, risk_usd=budget), 0)
        assert seen['risk'].get('reference_lot') == expect
        assert ((None, '1') in sized) == (expect is not None)
