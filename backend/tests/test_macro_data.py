"""Official released values (BLS) as tokenised facts; synthetic responses only."""
import json

from backend.macro_data import MacroData, SERIES


def series(sid, values):
    return dict(seriesID=sid, data=[dict(year=y, period=p, periodName=n, value=v) for y, p, n, v in values])


def response():
    months = [('2026', 'M09', 'September'), ('2026', 'M08', 'August'), ('2025', 'M09', 'September')]
    return dict(status='REQUEST_SUCCEEDED', Results=dict(series=[
        series('CUSR0000SA0', [(y, p, n, v) for (y, p, n), v in zip(months, ('325.000', '324.000', '316.000'))]),
        series('CUSR0000SA0L1E', [(y, p, n, v) for (y, p, n), v in zip(months, ('330.000', '329.340', '320.000'))]),
        series('CES0000000001', [('2026', 'M09', 'September', '159500'), ('2026', 'M08', 'August', '159380')]),
        series('LNS14000000', [('2026', 'M09', 'September', '4.3')]),
    ]))


def test_released_values_become_tokens_and_requests_are_cached(tmp_path):
    calls = []
    def fetch(url, body):
        calls.append((url, json.loads(body)))
        return response()
    now = [1_800_000_000.0]
    data = MacroData(tmp_path, fetch=fetch, clock=lambda: now[0])
    fact = data.fact()
    v = fact['values']
    assert fact['id'] == 'macro.data'
    assert (v['data_period_state'], v['cpi_mom'], v['cpi_yoy']) == ('2026年9月', '0.3%', '2.8%')
    assert (v['core_cpi_mom'], v['nfp_change'], v['unemployment']) == ('0.2%', '120千人', '4.3%')
    assert '資料不足%' not in fact['text']
    assert '不是市場預期' in fact['text'] and 'BLS' in fact['text']
    assert sorted(calls[0][1]['seriesid']) == sorted(SERIES) and 'v1' in calls[0][0]
    data.fact(); assert len(calls) == 1                    # cached for 6 hours
    now[0] += 6 * 3600 + 1; MacroData(tmp_path, fetch=fetch, clock=lambda: now[0]).fact()
    assert len(calls) == 2


def test_failure_or_missing_series_is_stated_not_guessed(tmp_path):
    def broken(url, body):
        raise OSError('offline')
    fact = MacroData(tmp_path, fetch=broken, clock=lambda: 1.0).fact()
    assert fact['values']['data_status_state'].startswith('官方數據暫時讀不到')
    bad = dict(status='REQUEST_SUCCEEDED', Results=dict(series=[series('LNS14000000', [('2026', 'M09', 'September', '4.3')])]))
    partial = MacroData(tmp_path / 'p', fetch=lambda u, b: bad, clock=lambda: 1.0).fact()['values']
    assert partial['cpi_mom'] == '資料不足' and partial['unemployment'] == '4.3%'


def test_key_switches_to_v2(tmp_path, monkeypatch):
    monkeypatch.setenv('BLS_API_KEY', 'SYNTHETIC_KEY')
    calls = []
    MacroData(tmp_path, fetch=lambda u, b: calls.append((u, json.loads(b))) or response(), clock=lambda: 1.0).fact()
    assert 'v2' in calls[0][0] and calls[0][1]['registrationkey'] == 'SYNTHETIC_KEY'


def test_gold_chat_answers_with_released_values_as_tokens():
    from backend.macro_assistant import answer
    from backend.tests.test_macro_assistant import feed
    from backend.macro_data import summarize
    data = dict(id='macro.data', text='CPI月增{{cpi_mom}}。', values=summarize(response()))
    reply = answer('最近CPI數據怎樣', 'news', feed(), enabled=False, data_fact=data)
    assert any(s['title'] == '最新官方數據' and '0.3%' in s['text'] for s in reply['sections'])
