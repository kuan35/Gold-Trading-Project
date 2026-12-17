"""Model chart reading (2026-11-17): same-snapshot candle image plus raw bars.

A model may write a price only when it is one bar's exact open/high/low/close,
and only inside a paragraph that cites the chart fact.
"""
import json
import subprocess

from fastapi.testclient import TestClient

from backend import app as module
from backend import chart_image, claude_code, codex_local
from backend import live_assistant as live
from backend.analysis_snapshots import SnapshotStore
from backend.analysis_visuals import build_analysis_visuals
from backend.tests.test_live_assistant import NOW, snapshot


def analysis():
    snap = snapshot()
    context = live.build_live_context(snap, now=NOW)
    return context, build_analysis_visuals(snap, context, NOW)


def test_chart_inputs_are_closed_bars_only_and_render_deterministically():
    context, chart = analysis()
    inputs = chart_image.chart_input(chart, context)
    payload = chart_image.bars_payload(inputs)
    assert len(payload['5m']) == 60 and len(payload['1h']) == 20
    assert payload['5m'][-1] == ['08:55', '4119.00', '4121.00', '4118.00', '4120.00', 219]
    assert 'SECRET' not in json.dumps(payload) and payload['snapshot_bid'] == '4120.12'
    first, second = chart_image.render_png(inputs), chart_image.render_png(inputs)
    assert first.startswith(b'\x89PNG') and first == second
    numbers = chart_image.chart_numbers(inputs)
    assert '4121.00' in numbers and '08:55' in numbers and '9999.99' not in numbers


def test_missing_five_minute_frame_sends_no_chart():
    context, chart = analysis()
    chart['frames']['5m'] = dict(bars=[], layers=[], quality=dict(status='unavailable'))
    assert chart_image.chart_input(chart, context) is None


def chart_answer(monkeypatch, sections, *, image=True):
    calls = []

    def provider(*args, **kwargs):
        calls.append(kwargs)
        return dict(status='ok', model='test', provider='claude_code' if image else None,
                    image_attached='image_png' in kwargs, text=json.dumps({'sections': sections}))
    monkeypatch.setattr(live, 'explain_context', provider)
    monkeypatch.setattr(live, 'reads_images', lambda provider=None: image)
    context, chart = analysis()
    return live.respond_context(context, '現在該做多還是做空？', enabled=True, chart=chart), calls


def test_model_gets_image_and_bars_and_may_quote_an_exact_bar_price(monkeypatch):
    answer, calls = chart_answer(monkeypatch, [
        {'title': '看圖判讀', 'text': '5分K UTC 08:55那根最高4121.00，高點持續墊高，短線仍偏多。', 'fact_ids': ['chart']},
        {'title': '程式背景', 'text': '{{f5_structure}}；{{f5_bias}}。', 'fact_ids': ['f5.trend']}])
    sent = calls[0]
    assert sent['image_png'].startswith(b'\x89PNG')
    assert len(sent['catalog']['chart_bars']['5m']) == 60 and '讀圖' in sent['system_prompt']
    assert answer['llm_status'] == 'ok' and '4121.00' in answer['message']
    reading = answer['sections'][0]
    assert reading['chart_reading'] is True
    assert reading['chart_refs'][0]['price'] == '4121.00'
    assert reading['chart_refs'][0]['bars'][0] == dict(interval='5m', time_utc='08:55', field='最高')
    assert answer['chart_reading'] == dict(status='IMAGE_AND_BARS', intervals=['5m', '1h'], image=True, summary_uses_chart=True)


def test_price_not_on_any_bar_or_outside_a_chart_paragraph_is_rejected(monkeypatch):
    answer, _ = chart_answer(monkeypatch, [
        {'title': '看圖判讀', 'text': '目標價4125.50，可以先做多。', 'fact_ids': ['chart']},
        {'title': '程式背景', 'text': '最高4121.00；{{f5_bias}}。', 'fact_ids': ['f5.trend']}])
    assert answer['llm_status'] != 'ok' and '4125.50' not in answer['message']
    assert '最高4121.00' not in answer['message']


def test_text_model_gets_bars_without_an_image(monkeypatch):
    answer, calls = chart_answer(monkeypatch, [
        {'title': '看圖判讀', 'text': '1小時K UTC 08:00那根收4120.00，仍在高檔。', 'fact_ids': ['chart']}], image=False)
    assert 'image_png' not in calls[0] and calls[0]['catalog']['chart_bars']['1h']
    assert '沒有圖片' in calls[0]['system_prompt']
    assert answer['chart_reading']['status'] == 'BARS_ONLY' and answer['chart_reading']['image'] is False


def test_without_chart_the_existing_contract_is_unchanged(monkeypatch):
    def provider(*args, **kwargs):
        assert 'image_png' not in kwargs and 'chart_bars' not in kwargs['catalog']
        return dict(status='ok', model='test', text=json.dumps({'sections': [
            {'title': '盤面', 'text': '{{f5_bias}}。', 'fact_ids': ['f5.trend']}]}))
    monkeypatch.setattr(live, 'explain_context', provider)
    context, _ = analysis()
    answer = live.respond_context(context, '現在如何', enabled=True)
    assert 'chart_reading' not in answer


def test_claude_sends_the_chart_as_one_stream_json_image_turn(monkeypatch):
    seen = {}

    class Process:
        returncode = 0

        def communicate(self, input=None, timeout=None):
            seen['input'] = input
            return ('{"type":"system"}\n' + json.dumps(dict(type='result', subtype='success', is_error=False, result='ok')) + '\n', '')

    monkeypatch.setattr(claude_code, 'command', lambda: ['claude'])
    monkeypatch.setattr(claude_code.subprocess, 'Popen', lambda argv, **kw: seen.update(argv=argv) or Process())
    png = b'\x89PNG\r\n\x1a\nfake'
    result = claude_code.complete('system', 'prompt', image=png)
    assert result['status'] == 'ok' and result['image_attached'] is True
    assert seen['argv'][seen['argv'].index('--input-format')+1] == 'stream-json' and '--tools' in seen['argv']
    turn = json.loads(seen['input'])
    assert turn['message']['content'][0] == dict(type='text', text='prompt')
    assert turn['message']['content'][1]['source']['media_type'] == 'image/png'
    assert claude_code.complete('system', 'prompt', image=b'GIF89a')['status'] == 'invalid_image'


def stream_run(monkeypatch, rows):
    out = '\n'.join(json.dumps(row, ensure_ascii=False) for row in rows) + '\n'

    class Process:
        returncode = 0

        def communicate(self, input=None, timeout=None):
            return (out, '')

    monkeypatch.setattr(claude_code, 'command', lambda: ['claude'])
    monkeypatch.setattr(claude_code.subprocess, 'Popen', lambda argv, **kw: Process())
    return claude_code.complete('system', 'prompt', json_output=True, image=b'\x89PNG\r\n\x1a\nfake')


def block(kind, value, message_id='msg_1'):
    content = dict(type='text', text=value) if kind == 'text' else dict(type='thinking', thinking=value)
    return dict(type='assistant', message=dict(id=message_id, content=[content]))


def test_a_json_answer_split_across_text_blocks_is_read_whole(monkeypatch):
    # 2026-11-23: the CLI split one answer around a rate_limit_event and its result held only the tail.
    head = '{"sections":[{"title":"綜合建議","text":"偏多，五分鐘支撐{{f5_support}'
    tail = '}，一小時轉折參考{{f1_resistance}}。","fact_ids":["f5.levels"]}]}'
    result = stream_run(monkeypatch, [dict(type='system', subtype='init'), block('thinking', '想一下'), block('text', head),
                                      dict(type='rate_limit_event'), block('text', tail),
                                      dict(type='result', subtype='success', is_error=False, result=tail)])
    assert result['status'] == 'ok'
    assert json.loads(result['text'])['sections'][0]['text'] == '偏多，五分鐘支撐{{f5_support}}，一小時轉折參考{{f1_resistance}}。'


def test_a_complete_result_is_kept_even_when_an_earlier_block_said_something_else(monkeypatch):
    first = '{"sections":[{"title":"草稿","text":"舊","fact_ids":[]}]}'
    final = '{"sections":[{"title":"綜合建議","text":"新","fact_ids":["f5.trend"]}]}'
    result = stream_run(monkeypatch, [block('text', first), block('thinking', '再想'), block('text', final),
                                      dict(type='result', subtype='success', is_error=False, result=final)])
    assert result['status'] == 'ok' and json.loads(result['text'])['sections'][0]['text'] == '新'
    broken = stream_run(monkeypatch, [block('text', '{"sections":[{"ti'), block('text', 'not json'),
                                      dict(type='result', subtype='success', is_error=False, result='not json')])
    assert broken['status'] == 'invalid_response'


def test_codex_attaches_the_chart_file_and_keeps_tools_off(monkeypatch):
    seen = {}

    class Process:
        returncode = 0

        def communicate(self, input=None, timeout=None):
            seen['file'] = open(seen['argv'][seen['argv'].index('-i')+1], 'rb').read()
            rows = [dict(type='item.completed', item=dict(type='agent_message', text='ok')), dict(type='turn.completed')]
            return ('\n'.join(json.dumps(r) for r in rows), '')

    monkeypatch.setattr(codex_local, 'configuration', lambda: dict(authenticated=True, model='m', default_effort='low',
                                                                  models=[dict(id='m', efforts=['low'])]))
    monkeypatch.setattr(codex_local, 'command', lambda: ['codex'])
    monkeypatch.setattr(codex_local.subprocess, 'Popen', lambda argv, **kw: seen.update(argv=argv) or Process())
    png = b'\x89PNG\r\n\x1a\nfake'
    result = codex_local.complete('system', 'prompt', image=png)
    assert result['status'] == 'ok' and result['image_attached'] is True and seen['file'] == png
    assert 'features.view_image=false' in seen['argv'] and 'features.shell_tool=false' in seen['argv']


def test_chart_image_endpoint_rerenders_the_saved_snapshot(monkeypatch):
    context, chart = analysis()
    sid = 'b'*64
    store = SnapshotStore()
    store.put(dict(snapshot_id=sid, context=dict(context, snapshot_id=sid), charts=dict(snapshot_id=sid, analysis=chart)))
    monkeypatch.setattr(module, 'analysis_snapshots', store)
    client = TestClient(module.app)
    response = client.get('/api/assistant/snapshots/'+sid+'/chart.png')
    assert response.status_code == 200 and response.headers['content-type'] == 'image/png'
    assert response.content == chart_image.render_png(chart_image.chart_input(chart, context))
    assert client.get('/api/assistant/snapshots/not-a-snapshot/chart.png').status_code == 404


def test_saved_and_restored_replies_keep_the_chart_reading_flags(tmp_path):
    from backend.analysis_history import AnalysisHistory
    from backend.tests.test_analysis_history import capture
    reply, bundle = capture()
    reply['chart_reading'] = dict(status='IMAGE_AND_BARS', intervals=['5m', '1h'], image=True)
    reply['sections'] = [dict(title='看圖', text='讀圖', fact_ids=['chart'], source='model', chart_reading=True,
                              chart_refs=[dict(price='4121.00', bars=[dict(interval='5m', time_utc='08:55', field='最高')])])]
    saved = AnalysisHistory(tmp_path).save(reply, bundle)
    restored = AnalysisHistory(tmp_path).reply(saved['analysis_ref'])
    assert saved['chart_reading'] == restored['chart_reading'] == reply['chart_reading']
    assert restored['sections'][0]['chart_refs'][0]['price'] == '4121.00'


def test_chart_carries_known_tick_volume_and_draws_without_it():
    context, chart = analysis()
    assert chart['frames']['5m']['bars'][-1]['volume'] == 219
    for frame in chart['frames'].values():
        for bar in frame['bars']:
            bar.pop('volume', None)
    inputs = chart_image.chart_input(chart, context)
    assert inputs['frames']['5m']['bars'][-1]['volume'] is None
    assert chart_image.bars_payload(inputs)['5m'][-1][-1] is None
    assert chart_image.render_png(inputs).startswith(b'\x89PNG')


ADVICE = dict(action='WAIT', headline='建議先等待', reason_code='INSUFFICIENT_PAIRS', reason='樣本不足。',
              signal='跌破後收回', signal_code='RECLAIM_LOW', direction={'side': 'BUY', 'reason': '五分鐘末根高於均線。'})
PLAIN = {'title': '綜合建議', 'text': '優先找回踩後做多的機會，若支撐失效就取消這個計畫。', 'fact_ids': ['f5.levels']}
READ = {'title': '看圖', 'text': '5分K UTC 08:55那根最高4121.00，高點墊高。', 'fact_ids': ['chart']}
LEAD = {'title': '綜合建議', 'text': '偏多，5分K UTC 08:55那根最高4121.00是眼前壓力，守住支撐再做多。', 'fact_ids': ['chart', 'f5.levels']}


def plan_answer(monkeypatch, replies, advice=True):
    calls = []

    def provider(*args, **kwargs):
        calls.append(kwargs['system_prompt'])
        reply = replies[min(len(calls), len(replies))-1]
        if reply is None:
            return dict(status='timeout', model='test', text=None)
        return dict(status='ok', model='test', provider='codex', image_attached=True, text=json.dumps({'sections': reply}))
    monkeypatch.setattr(live, 'explain_context', provider)
    monkeypatch.setattr(live, 'reads_images', lambda provider=None: True)
    context, chart = analysis()
    if advice:
        context['trade_advice'] = dict(ADVICE)
    return live.respond_context(context, '現在該做多還是做空？', enabled=True, chart=chart), calls


def test_trade_summary_that_ignores_the_chart_is_shown_at_once_with_a_note(monkeypatch):
    # 2026-12-17 user decision: no second model call just because the summary skipped the chart.
    answer, calls = plan_answer(monkeypatch, [[PLAIN, READ], [LEAD, READ]])
    assert len(calls) == 1 and '第一段（綜合建議' in calls[0]
    assert answer['attempts'] == 1 and answer['chart_reading']['summary_uses_chart'] is False
    assert answer['message'].startswith('綜合建議未使用讀圖')


def test_trade_summary_that_reads_the_chart_keeps_its_bar_reference(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[LEAD, READ]])
    assert len(calls) == 1 and answer['chart_reading']['summary_uses_chart'] is True
    first = answer['sections'][0]
    assert first['title'] == '綜合建議' and first['chart_reading'] is True
    assert first['chart_refs'][0]['price'] == '4121.00'
    assert not answer['message'].startswith('綜合建議未使用讀圖')


def test_summary_still_without_chart_is_shown_with_a_plain_note(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[PLAIN, READ], [PLAIN, READ]])
    assert len(calls) == 1 and answer['chart_reading']['summary_uses_chart'] is False
    assert answer['message'].startswith('綜合建議未使用讀圖')
    retried, _ = plan_answer(monkeypatch, [[PLAIN, READ], None])
    assert retried['provider'] == 'codex_market_analysis' and retried['attempts'] == 1
    assert retried['message'].startswith('綜合建議未使用讀圖')


def test_plain_market_questions_are_not_forced_to_lead_with_the_chart(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[PLAIN, READ]], advice=False)
    assert len(calls) == 1 and answer['chart_reading']['summary_uses_chart'] is False
    assert not answer['message'].startswith('綜合建議未使用讀圖')


ROUGH = {'title': '綜合建議', 'text': '偏多，價格在4110附近整理，守住支撐再做多。', 'fact_ids': ['chart', 'f5.levels']}


def test_retry_quotes_the_rejected_rough_price_back_to_the_model(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[ROUGH, READ], [LEAD, READ]])
    assert len(calls) == 2 and '上一次這句被退回' in calls[1] and '4110附近' in calls[1]
    assert '「3868附近」' in calls[0] and answer['chart_reading']['summary_uses_chart'] is True


def test_a_worse_retry_keeps_the_first_grounded_answer(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[BROKEN, READ], [BROKEN, ROUGH]], advice=False)
    assert len(calls) == 2 and answer['attempts'] == 1
    assert answer['message'].startswith('第一段結論未通過資料檢查')
    answer, calls = plan_answer(monkeypatch, [[PLAIN, READ], [ROUGH, PLAIN]])
    assert len(calls) == 1 and answer['attempts'] == 1
    assert answer['sections'][0]['title'] == '綜合建議' and answer['message'].startswith('綜合建議未使用讀圖')


BROKEN = {'title': '綜合建議', 'text': '偏空，{{f5_unknown 先觀望，跌破支撐再做空。', 'fact_ids': ['f5.levels']}


def test_a_dropped_first_paragraph_is_retried_even_for_a_plain_question(monkeypatch):
    # 2026-11-23 16:21 LIVE: 「現在做空可嗎」 lost its lead to an unclosed token and was not retried,
    # so the answer opened with the history paragraph and no conclusion.
    answer, calls = plan_answer(monkeypatch, [[BROKEN, READ], [PLAIN, READ]], advice=False)
    assert len(calls) == 2 and '第一段（直接回答問題的結論）' in calls[1]
    assert answer['attempts'] == 2 and answer['sections'][0]['title'] == '綜合建議'
    assert answer['sections'][0]['source'] == 'model'


def test_a_lead_still_dropped_after_the_retry_says_so_plainly(monkeypatch):
    answer, calls = plan_answer(monkeypatch, [[BROKEN, READ], [BROKEN, READ]], advice=False)
    assert len(calls) == 2 and answer['message'].startswith('第一段結論未通過資料檢查')
    passed, calls = plan_answer(monkeypatch, [[PLAIN, READ]], advice=False)
    assert len(calls) == 1 and not passed['message'].startswith('第一段結論未通過資料檢查')
