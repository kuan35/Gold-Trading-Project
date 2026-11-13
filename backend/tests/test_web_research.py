"""Web research answers keep only paragraphs whose numbers appear in their cited pages."""
import json

from backend import web_research

PAGES = {
    'https://www.bls.gov/news.release/cpi.nr0.htm': '<html><p>The CPI rose 0.3 percent in September; over 12 months it increased 2.9 percent.</p></html>',
    'https://www.federalreserve.gov/newsevents/pressreleases/monetary20261029a.htm': '<p>The Committee decided to lower the target range to 3-3/4 to 4 percent.</p>',
}


def fetch(url):
    if url not in PAGES:
        raise OSError('unreachable')
    return PAGES[url]


def section(text, *sources, title='重點'):
    return dict(title=title, text=text, sources=list(sources))


def test_numbers_must_appear_in_a_cited_source():
    raw = [section('九月CPI月增0.3%，年增2.9%，通膨仍黏。', 'https://www.bls.gov/news.release/cpi.nr0.htm'),
           section('CPI年增3.5%。', 'https://www.bls.gov/news.release/cpi.nr0.htm'),
           section('聯準會降息後利率區間上限為4%。', 'https://www.federalreserve.gov/newsevents/pressreleases/monetary20261029a.htm')]
    kept, dropped = web_research.verify(raw, fetch)
    assert [s['text'] for s in kept] == [raw[0]['text'], raw[2]['text']]
    assert dropped == ['number not in sources']
    assert kept[0]['sources'] == ['https://www.bls.gov/news.release/cpi.nr0.htm']


def test_unsafe_or_unreachable_sources_and_claims_are_dropped():
    raw = [section('沒有來源也沒數字。'),
           section('CPI 0.3%。', 'http://www.bls.gov/x'),
           section('CPI 0.3%。', 'https://127.0.0.1/admin'),
           section('CPI 0.3%。', 'https://example.com/missing'),
           section('黃金保證會漲，CPI 0.3%。', 'https://www.bls.gov/news.release/cpi.nr0.htm')]
    kept, dropped = web_research.verify(raw, fetch)
    assert kept == []
    assert dropped == ['no source', 'no usable source', 'no usable source', 'no usable source', 'unverified claim']


def test_research_returns_cited_sections_or_a_reason(monkeypatch):
    calls = []
    def explain(context, question, **kw):
        calls.append(kw)
        return dict(status='ok', model='m', provider='claude_code', text=json.dumps(dict(sections=[
            section('九月CPI月增0.3%。', 'https://www.bls.gov/news.release/cpi.nr0.htm')])))
    monkeypatch.setattr(web_research, 'explain_context', explain)
    result = web_research.research('最近CPI怎樣', provider='claude_code', fetch=fetch)
    assert result['status'] == 'ok' and result['sections'][0]['sources']
    assert calls[0]['web'] is True and calls[0]['request_opt_in'] is True
    monkeypatch.setattr(web_research, 'explain_context', lambda *a, **k: dict(status='timeout', model='m'))
    assert web_research.research('最近CPI怎樣', provider='codex', fetch=fetch)['status'] == 'timeout'


def test_gold_news_uses_verified_web_research_and_falls_back_on_failure(monkeypatch):
    from backend import macro_assistant
    from backend.tests.test_macro_assistant import feed
    monkeypatch.setenv('GOLD_ENABLE_LLM', 'true')
    monkeypatch.setattr(macro_assistant, 'research', lambda q, **k: dict(status='ok', model='m', dropped=[], sections=[
        dict(title='CPI', text='九月CPI月增0.3%。', sources=['https://www.bls.gov/news.release/cpi.nr0.htm'])]))
    reply = macro_assistant.answer('最近聯準會有什麼消息', 'news', feed(), enabled=True, provider='claude_code')
    assert reply['analysis_mode'] == 'web_research' and reply['provider'] == 'claude_market_analysis'
    assert reply['web_sources'] == ['https://www.bls.gov/news.release/cpi.nr0.htm'] and '來源：' in reply['message']
    monkeypatch.setattr(macro_assistant, 'research', lambda q, **k: dict(status='invalid_grounding', sections=[], dropped=['number not in sources']))
    monkeypatch.setattr(macro_assistant, 'explain_context', lambda *a, **k: dict(status='timeout', model='m'))
    fallback = macro_assistant.answer('最近聯準會有什麼消息', 'news', feed(), enabled=True, provider='codex')
    assert fallback['analysis_mode'] == 'macro_events' and fallback['web_research_status'] == 'invalid_grounding'
    knowledge = macro_assistant.answer('CPI是什麼', 'knowledge', None, enabled=False, provider='codex')
    assert 'web_research_status' not in knowledge


def test_a_model_admitting_search_did_not_run_is_not_presented_as_research(monkeypatch):
    def explain(context, question, **kw):
        return dict(status='ok', model='m', text=json.dumps(dict(sections=[
            section('本次網路搜尋工具無法執行，因此無法查證最新消息。', 'https://www.bls.gov/news.release/cpi.nr0.htm')])))
    monkeypatch.setattr(web_research, 'explain_context', explain)
    result = web_research.research('最近消息', provider='codex', fetch=fetch)
    assert result['status'] == 'search_unavailable' and result['sections'] == []
