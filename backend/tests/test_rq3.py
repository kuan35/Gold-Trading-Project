"""RQ3: experiment log, mirrored DEMO orders and the common-footing comparison."""
import json
from decimal import Decimal as D
from types import SimpleNamespace as N

import pytest

from backend import rq3_backtest as bt
from backend.rq3_log import Rq3Log, followed


def bars(closes, start=0, spread=D('1')):
    out = []
    for i, close in enumerate(closes):
        c = D(str(close))
        prev = D(str(closes[i - 1])) if i else c
        out.append(dict(time=start + i * 300, open=prev, high=max(prev, c) + spread, low=min(prev, c) - spread, close=c))
    return out


def test_every_row_is_measured_per_oz_with_one_round_trip_cost():
    path = bars([100, 101, 102, 103, 104, 105])
    hold = bt.buy_and_hold(path, D('0.5'))
    assert len(hold) == 1 and hold[0]['pnl'] == D('4.5')          # 105 - 100 - cost
    m = bt.metrics(hold, path[0]['open'])
    assert (m['trades'], m['wins'], m['total_usd_per_001_lot'], m['return_pct']) == (1, 1, '4.50', '4.500')
    assert m['small_sample'] is True and m['win_ci_pct'][0] is not None


def test_signals_use_closed_bars_and_fill_at_the_next_open():
    path = bars([10, 10, 10, 10, 12, 14, 16, 12, 8, 6, 4, 4])
    trades = bt.ma_cross(path, D('0'), 2, 4)
    assert trades and all(t['entry_time'] % 300 == 0 for t in trades)
    first = trades[0]
    decided = next(i for i, b in enumerate(path) if b['time'] == first['entry_time']) - 1
    assert first['entry'] == path[decided + 1]['open']          # never the deciding bar's own close
    don = bt.donchian(path, D('0'), 3, 2)
    assert all(t['side'] in ('BUY', 'SELL') for t in don)


def test_drawdown_follows_the_closed_trade_equity_curve():
    trades = [bt.trade('BUY', 0, D(100), 300, D(110), D(0)), bt.trade('BUY', 300, D(110), 600, D(95), D(0)),
              bt.trade('SELL', 600, D(95), 900, D(90), D(0))]
    m = bt.metrics(trades, D(100))
    assert m['total_usd_per_001_lot'] == '0.00' and m['max_drawdown_usd_per_001_lot'] == '15.00'


def test_shadow_bracket_reads_a_bar_touching_both_levels_as_the_stop():
    path = bars([100, 100, 100], spread=D('6'))
    result = bt.bracket(path, 0, 'BUY', D('95'), D('105'), D('0'))
    assert result['note'] == '停損' and result['r'] == D('-1')
    assert bt.bracket(path, 10_000, 'BUY', D('95'), D('105'), D('0')) is None


def test_sign_test_is_exact_and_drops_ties():
    assert bt.sign_test([D(1)] * 5)['p_value'] == 0.0625
    out = bt.sign_test([D(1), D(-1), D(0)])
    assert (out['better'], out['worse'], out['ties'], out['p_value']) == (1, 1, 1, 1.0)


def test_followed_compares_the_order_with_the_program_advice():
    assert followed('SELL', dict(action='SELL')) == 'FOLLOWED'
    assert followed('BUY', dict(action='SELL')) == 'AGAINST'
    assert followed('BUY', dict(action='WAIT', side='BUY')) == 'ADVICE_WAIT'
    assert followed('BUY', None) == 'NO_ADVICE'


def test_log_records_one_opening_decision_with_prior_view_and_frozen_advice(tmp_path):
    log = Rq3Log(tmp_path / 'rq3.sqlite3', environment='live')
    draft = dict(id='d1', intent='OPEN', side='SELL', order_type='LIMIT', lot='0.01', price='3893', limit_price='3893',
                 sl='3898', tp='3886', account_key='k', risk=dict(live=dict(stop_loss_usd='5.00')))
    bundle = dict(context=dict(trade_advice=dict(action='WAIT', side='SELL', reason_code='INSUFFICIENT_PAIRS',
                  protection=dict(status='AVAILABLE', entry='3893', stop='3899', target='3880'))))
    row = log.record(draft, dict(status='ACCEPTED', order_id='9'), bundle=bundle,
                     prior=dict(side='BUY', note='想做多', set_at_utc='2026-11-16T01:00:00+00:00'))
    assert (row['followed'], row['prior_side'], row['stop_loss_usd']) == ('ADVICE_WAIT', 'BUY', '5.00')
    assert json.loads(row['advice_json'])['stop'] == '3899'
    log.record(draft, dict(status='FILLED', position_id='77'))
    assert len(log.rows()) == 1 and log.rows()[0]['position_id'] == '77' and log.rows()[0]['status'] == 'FILLED'
    assert log.record(dict(draft, id='c', intent='CLOSE'), dict(status='FILLED')) is None


def test_live_confirm_mirrors_once_to_demo_after_acceptance(tmp_path, monkeypatch):
    import importlib
    app = importlib.import_module('backend.app')
    live_draft = dict(id='L1', intent='OPEN', side='SELL', order_type='LIMIT', lot='0.01', price='3893',
                      limit_price='3893', sl='3898', tp='3886', account_key='live-k')
    created = []
    live_orders = N(drafts={'L1': live_draft}, confirm=lambda *a: dict(status='ACCEPTED', order_id='1'))
    demo_drafts = {}
    def demo_create(snapshot, **kw):
        created.append(kw)
        demo_drafts['D1'] = dict(kw, id='D1', revision=1, intent='OPEN', account_key='demo-k')
        return dict(id='D1', revision=1)
    demo_orders = N(drafts=demo_drafts, create=demo_create, confirm=lambda *a: dict(status='ACCEPTED', order_id='2'))
    monkeypatch.setattr(app, 'live_broker_orders', live_orders)
    monkeypatch.setattr(app, 'broker_orders', demo_orders)
    monkeypatch.setattr(app, 'demo_market_stream', N(snapshot=lambda: {}))
    monkeypatch.setattr(app, '_live_plan_receipt', lambda *a: None)
    monkeypatch.setattr(app, 'live_rq3', Rq3Log(tmp_path / 'live.sqlite3', environment='live'))
    monkeypatch.setattr(app, 'demo_rq3', Rq3Log(tmp_path / 'demo.sqlite3', environment='demo'))
    local = N(client=N(host='127.0.0.1'), url=N(hostname='127.0.0.1'), headers={})
    body = app.BrokerConfirmInput(revision=1, idempotency_key='k1', mirror_demo=True, prior_side='SELL')
    first = json.loads(app.broker_live_confirm(local, 'L1', body).body)
    assert first['mirror']['status'] == 'ACCEPTED' and first['mirror']['draft_id'] == 'D1'
    assert created == [dict(side='SELL', lot='0.01', order_type='LIMIT', limit_price='3893', sl='3898', tp='3886',
                            retrieval=dict(status='MIRROR', total=0, mirror_of='L1'))]
    again = json.loads(app.broker_live_confirm(local, 'L1', body).body)
    assert again['mirror']['draft_id'] == 'D1' and len(created) == 1          # a repeat never places a second DEMO order
    assert app.demo_rq3.rows()[0]['mirror_of'] == 'L1' and app.live_rq3.rows()[0]['mirror_draft_id'] == 'D1'
    live_orders.confirm = lambda *a: dict(status='REJECTED')
    live_orders.drafts['L2'] = dict(live_draft, id='L2')
    skipped = json.loads(app.broker_live_confirm(local, 'L2', app.BrokerConfirmInput(revision=1, idempotency_key='k2', mirror_demo=True)).body)
    assert skipped['mirror']['status'] == 'SKIPPED' and len(created) == 1


def test_report_builds_the_slide_table_from_local_files(tmp_path):
    from scripts import rq3_report
    start = 1_800_000_000 // 86400 * 86400
    path = bars([3900 + (i % 20) - 10 for i in range(400)], start=start - 4 * 86400 + 86400 * 4)
    chunk = dict(interval='5m', volume_basis='native_tick_count', source='ctrader_demo_native', start=start, end=start + 7 * 86400,
                 status='AVAILABLE', source_key='k', bars=[dict(time=b['time'], open=str(b['open']), high=str(b['high']),
                 low=str(b['low']), close=str(b['close']), volume=10) for b in path])
    from backend.tick_volume import BASIS
    chunk['volume_basis'] = BASIS
    folder = tmp_path / 'history_native';folder.mkdir()
    (folder / f'5m-{start}.json').write_text(json.dumps(chunk), encoding='utf-8')
    log = Rq3Log(tmp_path / 'rq3_live.sqlite3', environment='live')
    log.record(dict(id='L1', intent='OPEN', side='SELL', order_type='MARKET', lot='0.01', price='3900', sl='3905', tp='3890'),
               dict(status='ACCEPTED'), bundle=dict(context=dict(trade_advice=dict(action='SELL', protection=dict(
                   status='AVAILABLE', entry='3900', stop='3905', target='3890')))))
    import sqlite3
    from datetime import datetime, timezone
    with sqlite3.connect(tmp_path / 'rq3_live.sqlite3') as db:   # confirmed inside the report window
        db.execute('UPDATE decisions SET confirmed_at_utc=?', (datetime.fromtimestamp(start + 3600, timezone.utc).isoformat(),))
    report = rq3_report.build(start, start + 86400, D('0.7'), None, None, tmp_path)
    assert list(report['table']) == ['人機協作 (DEMO 模擬單)', '人機協作 (LIVE 小額實單)', '純規則 (系統建議回測)',
                                     'Buy and Hold', '均線交叉策略 (MA20/60)', '通道突破策略 (Donchian 20/10)']
    assert report['table']['人機協作 (LIVE 小額實單)']['decisions'] == 1      # logged, not filled without broker records
    assert report['table']['Buy and Hold']['trades'] == 1 and report['table']['純規則 (系統建議回測)'] is None
    text = rq3_report.markdown(report)
    assert '| Buy and Hold | 1 |' in text and '符號檢定' in text and '參數敏感度' in text
