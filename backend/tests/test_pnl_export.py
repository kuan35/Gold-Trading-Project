from datetime import datetime, timezone

from backend.pnl_export import closed_trades, to_csv

DEALS = [
    dict(id='1', role='OPEN', side='BUY', lot='0.01', execution_price='3616.46', executed_at_utc='2026-11-23T05:32:41Z'),
    dict(id='0', role='CLOSE', original_side='BUY', lot='0.01', position_entry_price='3600', execution_price='3590',
         realized_gross_pnl='-10.00', commission='0', swap='0', executed_at_utc='2026-11-23T02:00:00Z', position_id='p0'),
    dict(id='2', role='CLOSE', original_side='BUY', lot='0.01', position_entry_price='3616.46', execution_price='3614.44',
         realized_gross_pnl='-2.02', commission='0.00', swap='0.00', executed_at_utc='2026-11-23T05:34:32Z', position_id='p1'),
    dict(id='3', role='CLOSE', original_side='SELL', lot='0.02', position_entry_price='3620.57', execution_price='3612.0',
         realized_gross_pnl='17.14', commission='-0.10', swap=None, executed_at_utc='2026-11-23T08:04:00Z', position_id='p2'),
    dict(id='4', role='CLOSE', original_side='SELL', lot='0.02', position_entry_price='3610', execution_price='3601',
         realized_gross_pnl=None, commission=None, executed_at_utc='2026-11-23T08:10:00Z', position_id='p3'),
]
RESET = datetime(2026, 11, 23, 3, 30, tzinfo=timezone.utc)


def test_only_close_deals_after_the_reset_count_with_a_running_decimal_total():
    rows, summary = closed_trades(DEALS, source='ctrader_live_xauusd', since=RESET)
    assert [r['position_id'] for r in rows] == ['p1', 'p2', 'p3']
    assert [r['net_pnl'] for r in rows] == ['-2.02', '17.04', '']
    assert [r['cumulative_net'] for r in rows] == ['-2.02', '15.02', '']
    assert rows[0]['closed_at_taipei'] == '2026-11-23 13:34:32' and rows[0]['source'] == 'ctrader_live_xauusd'
    assert {k: summary[k] for k in ('trades', 'counted', 'wins', 'losses', 'net_total', 'since_utc', 'source')} == dict(
        trades=3, counted=2, wins=1, losses=1, net_total='15.02', since_utc='2026-11-23T03:30:00+00:00', source='ctrader_live_xauusd')
    everything, total = closed_trades(DEALS, source='ctrader_live_xauusd')
    assert len(everything) == 4 and total['net_total'] == '5.02' and total['since_utc'] is None


def test_csv_opens_in_excel_with_chinese_headers_and_a_total_line():
    rows, summary = closed_trades(DEALS, source='ctrader_live_xauusd', since=RESET)
    text = to_csv(rows, summary)
    assert text.startswith('﻿平倉時間(台灣),平倉時間(UTC),原持倉方向,手數,進場價,出場價,毛損益,佣金,隔夜費,淨損益,累計淨損益')
    lines = text.lstrip('﻿').split('\r\n')
    assert lines[1].startswith('2026-11-23 13:34:32,2026-11-23T05:34:32+00:00,BUY,0.01,3616.46,3614.44,-2.02')
    assert lines[-2].startswith('合計,2 筆計入（1 勝 1 敗）') and ',15.02,' in lines[-2]


def test_export_endpoints_are_loopback_only_and_send_a_csv_download(monkeypatch):
    import importlib
    import json
    from types import SimpleNamespace
    app = importlib.import_module('backend.app')
    snapshot = dict(connection_status='CONNECTED', history={'broker_deals': {'status': 'CURRENT', 'has_more': False, 'items': DEALS}})
    monkeypatch.setattr(app, 'demo_market_stream', SimpleNamespace(activity_snapshot=lambda: snapshot))
    monkeypatch.setattr(app, 'live_trade_stream', SimpleNamespace(activity_snapshot=lambda: snapshot))
    monkeypatch.setenv('GOLD_ACTIVITY_SINCE_UTC', '2026-11-23T03:30:00+00:00')
    req = SimpleNamespace(client=SimpleNamespace(host='127.0.0.1'), url=SimpleNamespace(hostname='127.0.0.1'), headers={})
    response = app.live_pnl_export(req, format='csv')
    assert response.status_code == 200 and response.media_type.startswith('text/csv')
    assert 'attachment; filename="gold-desk-live-pnl-' in response.headers['content-disposition']
    assert response.body.startswith('﻿平倉時間(台灣)'.encode('utf-8')) and b',ctrader_live_xauusd' in response.body
    data = json.loads(app.broker_pnl_export(req, format='json').body)
    assert data['summary']['net_total'] == '15.02' and data['summary']['source'] == 'ctrader_demo_xauusd'
    assert data['summary']['history_status'] == 'CURRENT' and len(data['rows']) == 3
    floored = json.loads(app.broker_pnl_export(req, format='json', since='2026-11-23T00:00:00Z').body)
    assert len(floored['rows']) == 3 and floored['summary']['reset_floor_utc'] == '2026-11-23T03:30:00+00:00'
    # Owner 2026-11-23: nothing before the 100 USD start can be exported, whatever dates are asked for.
    early = json.loads(app.broker_pnl_export(req, format='json', date_from='2026-11-01', date_to='2026-11-23').body)
    assert len(early['rows']) == 3 and early['summary']['since_utc'] == '2026-11-23T03:30:00+00:00'
    assert json.loads(app.broker_pnl_export(req, format='json', until='2026-11-23T03:00:00Z').body)['rows'] == []
    monkeypatch.delenv('GOLD_ACTIVITY_SINCE_UTC')
    assert len(json.loads(app.broker_pnl_export(req, format='json').body)['rows']) == 4
    monkeypatch.setenv('GOLD_ACTIVITY_SINCE_UTC', '2026-11-23T03:30:00+00:00')
    sells = json.loads(app.broker_pnl_export(req, format='json', date_from='2026-11-23', date_to='2026-11-23', side='SELL').body)
    assert [r['position_id'] for r in sells['rows']] == ['p2', 'p3'] and sells['summary']['filters']['side'] == 'SELL'
    named = app.live_pnl_export(req, format='csv', date_from='2026-11-23', date_to='2026-11-23')
    assert 'gold-desk-live-pnl-20261123-20261123.csv' in named.headers['content-disposition']
    excel = app.live_pnl_export(req, format='xlsx', date_from='2026-11-23', date_to='2026-11-23')
    assert excel.media_type == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' and excel.body[:2] == b'PK'
    assert 'gold-desk-live-pnl-20261123-20261123.xlsx' in excel.headers['content-disposition']
    assert app.broker_pnl_export(req, format='json', date_from='2026-13-01').status_code == 422
    assert app.broker_pnl_export(req, format='json', date_from='2026-11-24', date_to='2026-11-23').status_code == 422
    assert app.broker_pnl_export(req, format='json', since='not-a-time').status_code == 422
    req.client.host = '10.0.0.2'
    assert app.broker_pnl_export(req, format='csv').status_code == 403


WITH_BALANCE = [
    dict(id='a', role='CLOSE', original_side='BUY', lot='0.01', position_entry_price='3616.46', execution_price='3614.44',
         realized_gross_pnl='-2.02', commission='0', swap='0', balance_after='97.98', executed_at_utc='2026-11-23T05:34:32Z', position_id='p1'),
    dict(id='b', role='CLOSE', original_side='SELL', lot='0.02', position_entry_price='3620.57', execution_price='3612.0',
         realized_gross_pnl='17.14', commission='0', swap='0', balance_after='115.12', executed_at_utc='2026-11-23T08:04:11Z', position_id='p2'),
]


def test_each_trade_shows_balances_and_return_percent_and_the_summary_the_total():
    rows, summary = closed_trades(WITH_BALANCE, source='ctrader_live_xauusd', since=RESET,
                                  account=dict(balance='115.12', equity='116.00'))
    assert [(r['balance_before'], r['balance_after'], r['return_pct'], r['cumulative_return_pct']) for r in rows] == [
        ('100.00', '97.98', '-2.02', '-2.02'), ('97.98', '115.12', '17.49', '15.12')]
    assert summary['start_balance'] == '100.00' and summary['end_balance'] == '115.12'
    assert summary['total_return_pct'] == '15.12' and summary['balance_source'] == 'BROKER_DEAL'
    assert summary['account_balance_now'] == '115.12' and summary['account_equity_now'] == '116.00'
    text = to_csv(rows, summary)
    assert '平倉前餘額,平倉後餘額,單筆報酬%,累計報酬%' in text and '起始餘額 100.00' in text and '總報酬 15.12%' in text
    assert '目前淨值 116.00' in text


def test_without_broker_balances_the_start_is_derived_from_the_current_balance_and_said_so():
    bare = [{k: v for k, v in d.items() if k != 'balance_after'} for d in WITH_BALANCE]
    rows, summary = closed_trades(bare, source='ctrader_live_xauusd', since=RESET, account=dict(balance='115.12', equity='115.12'))
    assert summary['balance_source'] == 'DERIVED_FROM_CURRENT_BALANCE' and summary['start_balance'] == '100.00'
    assert rows[1]['balance_before'] == '97.98' and rows[1]['return_pct'] == '17.49'
    none, nothing = closed_trades(bare, source='ctrader_live_xauusd', since=RESET)
    assert nothing['start_balance'] is None and none[0]['return_pct'] == ''


DAYS = [
    dict(id='d1', role='CLOSE', original_side='BUY', lot='0.01', position_entry_price='1', execution_price='1',
         realized_gross_pnl='-2.00', commission='0', swap='0', balance_after='98.00', executed_at_utc='2026-11-23T05:00:00Z', position_id='a'),
    dict(id='d2', role='CLOSE', original_side='SELL', lot='0.02', position_entry_price='1', execution_price='1',
         realized_gross_pnl='10.00', commission='0', swap='0', balance_after='108.00', executed_at_utc='2026-11-23T16:30:00Z', position_id='b'),
    dict(id='d3', role='CLOSE', original_side='SELL', lot='0.02', position_entry_price='1', execution_price='1',
         realized_gross_pnl='-4.00', commission='0', swap='0', balance_after='104.00', executed_at_utc='2026-11-24T02:00:00Z', position_id='c'),
]


def test_filters_by_time_side_and_result_keep_each_trades_own_balance():
    from backend.pnl_export import taipei_day_range
    start, end = taipei_day_range('2026-11-24', '2026-11-24')
    assert (start.isoformat(), end.isoformat()) == ('2026-11-23T16:00:00+00:00', '2026-11-24T16:00:00+00:00')
    rows, summary = closed_trades(DAYS, source='s', since=start, until=end)
    assert [r['position_id'] for r in rows] == ['b', 'c']          # 00:30 and 10:00 Taipei on the 24th
    assert rows[0]['balance_before'] == '98.00' and rows[0]['return_pct'] == '10.20'
    assert summary['start_balance'] == '98.00' and summary['net_total'] == '6.00' and summary['total_return_pct'] == '6.12'
    sells, s = closed_trades(DAYS, source='s', side='SELL')
    assert [r['position_id'] for r in sells] == ['b', 'c'] and s['filters']['side'] == 'SELL'
    wins, w = closed_trades(DAYS, source='s', result='WIN')
    assert [r['position_id'] for r in wins] == ['b'] and (w['wins'], w['losses']) == (1, 0)
    losses, _ = closed_trades(DAYS, source='s', result='LOSS')
    assert [r['position_id'] for r in losses] == ['a', 'c']


def test_daily_summary_uses_taipei_days_and_each_days_opening_balance():
    rows, summary = closed_trades(DAYS, source='s')
    assert summary['daily'] == [
        dict(date='2026-11-23', trades=1, wins=0, losses=1, net='-2.00', start_balance='100.00', return_pct='-2.00'),
        dict(date='2026-11-24', trades=2, wins=1, losses=1, net='6.00', start_balance='98.00', return_pct='6.12')]
    text = to_csv(rows, summary)
    assert '每日損益' in text and '2026-11-24,2,1,1,6.00,98.00,6.12' in text
    assert text.lstrip('﻿').split('\r\n')[-2].startswith('合計')


def test_excel_export_colours_gains_green_and_losses_red_in_three_sheets():
    import io, re, zipfile
    from backend.pnl_export import to_xlsx
    rows, summary = closed_trades(WITH_BALANCE, source='ctrader_live_xauusd', since=RESET, account=dict(balance='115.12', equity='116.00'))
    book = zipfile.ZipFile(io.BytesIO(to_xlsx(rows, summary)))
    names = book.namelist()
    assert {'[Content_Types].xml', 'xl/workbook.xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml',
            'xl/worksheets/sheet2.xml', 'xl/worksheets/sheet3.xml'} <= set(names)
    assert re.findall(r'<sheet name="([^"]+)"', book.read('xl/workbook.xml').decode()) == ['交易明細', '每日損益', '摘要']
    styles = book.read('xl/styles.xml').decode()
    assert 'FF1A9E5A' in styles and 'FFD23F3F' in styles
    trades = book.read('xl/worksheets/sheet1.xml').decode()
    assert '<c r="J2" s="3"><v>-2.02</v></c>' in trades      # 淨損益 loss -> red
    assert '<c r="J3" s="2"><v>17.14</v></c>' in trades      # 淨損益 gain -> green
    assert '<c r="N3" s="2"><v>17.49</v></c>' in trades      # 單筆報酬% gain -> green
    assert '平倉時間(台灣)' in trades and 'ctrader_live_xauusd' in trades
    overview = book.read('xl/worksheets/sheet3.xml').decode()
    assert '總報酬%' in overview and '<v>15.12</v>' in overview and '目前淨值' in overview


def test_performance_statistics_state_their_sample_and_use_real_balances():
    rows, summary = closed_trades(WITH_BALANCE, source='ctrader_live_xauusd', since=RESET, account=dict(balance='115.12'))
    assert summary['stats'] == dict(
        win_rate_pct='50.00', win_rate_text='2 筆中 1 筆獲利（樣本少於 10 筆，僅供參考）',
        avg_win='17.14', avg_loss='-2.02', payoff_ratio='8.49', profit_factor='8.49', expectancy='7.56',
        largest_win='17.14', largest_loss='-2.02', max_consecutive_wins=1, max_consecutive_losses=1,
        max_drawdown_usd='2.02', max_drawdown_pct='2.02', sharpe_per_trade='0.56')
    text = to_csv(rows, summary)
    assert '績效指標' in text and '勝率 50.00%（2 筆中 1 筆獲利' in text and '賺賠比 8.49' in text and '夏普比率（每筆、未年化）0.56' in text
    assert text.lstrip('﻿').split('\r\n')[-2].startswith('合計')


def test_statistics_without_losses_or_with_one_trade_do_not_divide_by_zero():
    one, s = closed_trades(WITH_BALANCE[1:], source='s')
    assert s['stats']['payoff_ratio'] is None and s['stats']['profit_factor'] is None and s['stats']['sharpe_per_trade'] is None
    assert s['stats']['win_rate_pct'] == '100.00' and s['stats']['avg_loss'] is None
    none, empty = closed_trades([], source='s')
    assert empty['stats']['win_rate_pct'] is None and empty['stats']['win_rate_text'] == '沒有已平倉交易'
