import json

from backend import general_assistant as general


def model(sections, calls=None, status='ok'):
    def complete(*args, **kw):
        if calls is not None:
            calls.append(kw)
        return dict(status=status, provider='codex', model='fake', text=json.dumps({'sections': sections}) if status == 'ok' else None)
    return complete


def test_gold_question_gets_a_short_model_answer_with_dialogue_memory(monkeypatch):
    calls = []
    monkeypatch.setattr(general, 'explain_context', model([dict(title='差別', text='黃金ETF買的是基金份額，實體黃金是自己保管金條，前者交易方便、後者沒有管理費。')], calls))
    reply = general.answer('黃金ETF和實體黃金差在哪？', enabled=True, provider='codex',
                           conversation_id='t', conversation=[dict(thread_id='t', question='我是新手', answer='好的')])
    assert reply['llm_status'] == 'ok' and reply['analysis_mode'] == 'general_chat'
    assert reply['market_status'] == 'INFORMATION' and reply['draft'] is None and reply['case_comparison'] is None
    assert reply['sections'][0]['title'] == '差別' and reply['provider'] == 'codex_market_analysis'
    sent = calls[0]
    assert '黃金交易助手' in sent['system_prompt'] and '只討論黃金與交易相關' in sent['system_prompt']
    assert sent['catalog']['previous_dialogue'][0]['user'] == '我是新手'
    assert sent['request_opt_in'] is True and sent['provider_override'] == 'codex'


def test_guarantees_and_live_price_claims_are_rejected_then_fall_back(monkeypatch):
    for text in ['黃金明天必漲，建議買進。', '目前金價大約2650美元，可以進場。', '這個方法勝率九成。']:
        monkeypatch.setattr(general, 'explain_context', model([dict(title='看法', text=text)]))
        reply = general.answer('黃金會漲嗎？', enabled=True, provider='codex')
        assert reply['llm_status'] == 'invalid_grounding'
        assert text not in reply['message'] and '現在盤面' in reply['message']


def test_negated_claims_are_allowed(monkeypatch):
    monkeypatch.setattr(general, 'explain_context', model([dict(title='提醒', text='沒有任何方法能保證獲利，停損是控制單筆虧損的工具。')]))
    assert general.answer('停損有什麼用？', enabled=True, provider='codex')['llm_status'] == 'ok'


def test_disabled_model_explains_how_to_enable_without_calling_it(monkeypatch):
    calls = []
    monkeypatch.setattr(general, 'explain_context', model([], calls))
    reply = general.answer('你是誰？', enabled=False)
    assert not calls and reply['llm_status'] == 'disabled' and reply['sections']


def test_endpoint_is_local_only_and_returns_the_reply(monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    app = importlib.import_module('backend.app')
    monkeypatch.setattr(general, 'explain_context', model([dict(title='你好', text='我是黃金交易助手，可以聊黃金、下單與風控觀念。')]))
    monkeypatch.setattr(app, '_save_analysis_reply', lambda reply, bundle=None: reply)
    client = TestClient(app.app)
    ok = client.post('/api/assistant/general-chat', json=dict(message='你好', llm_enabled=True, provider='codex'))
    assert ok.status_code == 200 and ok.json()['sections'][0]['title'] == '你好'
    denied = client.post('/api/assistant/general-chat', json=dict(message='你好'), headers={'origin': 'https://evil.test'})
    assert denied.status_code == 403
