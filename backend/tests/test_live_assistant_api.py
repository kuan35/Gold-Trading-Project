import importlib
from datetime import datetime,timezone
from fastapi.testclient import TestClient

module=importlib.import_module('backend.app')


def test_status_is_local_and_never_returns_credentials(monkeypatch):
    monkeypatch.setenv('GOLD_ENABLE_LLM','true')
    monkeypatch.setenv('GOLD_LLM_API_KEY','SECRET_TEST_CREDENTIAL')
    c=TestClient(module.app)
    r=c.get('/api/assistant/status')
    assert r.status_code==200 and r.headers['cache-control']=='no-store'
    assert r.json()['enabled'] and r.json()['read_only']
    assert 'SECRET_TEST' not in r.text
    assert TestClient(module.app,base_url='http://public.example').get('/api/assistant/status').status_code==403


def test_live_api_defaults_to_local_explanation_and_preserves_snapshot_source(monkeypatch):
    monkeypatch.setattr(module.demo_market_stream,'query_snapshot',lambda:dict(connection_status='CONNECTED',bars={},
        quote=dict(status='CURRENT',bid='4100.00',ask='4100.30',age_seconds=0,source_time_utc=datetime.now(timezone.utc).isoformat())))
    monkeypatch.setattr(module,'_live_retrieval',lambda *a:(_ for _ in ()).throw(AssertionError('not requested')))
    c=TestClient(module.app)
    r=c.post('/api/assistant/live-chat',json={'message':'分析目前黃金盤面','include_cases':False})
    assert r.status_code==200 and r.headers['cache-control']=='no-store'
    assert r.json()['provider']=='local_market_rules' and r.json()['draft'] is None
    assert r.json()['source']=='ctrader_demo_xauusd'
    assert '4100.00' in r.json()['message']
    assert '完整已收棒不足' in r.json()['message']


def test_live_api_filters_inputs_and_does_not_accept_order_confirmation(monkeypatch):
    monkeypatch.setattr(module.demo_market_stream,'query_snapshot',lambda:dict(connection_status='DISCONNECTED'))
    c=TestClient(module.app)
    assert c.post('/api/assistant/live-chat',json={'message':'分析','confirmed':True}).status_code==422
    assert c.post('/api/assistant/live-chat',json={'message':'分析','previous_questions':['x'*601]}).status_code==422
    assert c.post('/api/assistant/live-chat',json={'message':'分析','previous_questions':['x']*5}).status_code==422
    assert TestClient(module.app,base_url='http://public.example').post('/api/assistant/live-chat',json={'message':'分析'}).status_code==403
    assert c.post('/api/assistant/live-chat',headers={'Origin':'https://evil.example'},json={'message':'分析'}).status_code==403


def test_case_question_passes_only_deidentified_aggregate_to_responder(monkeypatch):
    s={'connection_status':'CONNECTED','quote':dict(status='CURRENT',bid='4100',ask='4100.2',age_seconds=0,source_time_utc=datetime.now(timezone.utc).isoformat())}
    monkeypatch.setattr(module.demo_market_stream,'query_snapshot',lambda:s)
    monkeypatch.setattr(module,'_live_retrieval',lambda snap,side:({'total':2,'rule_status':'MATCHED','cases':[{'account':'SECRET'}]}, {'private_query':'SECRET'}))
    def respond(context,question,**kwargs):
        assert 'SECRET' not in str(context)
        return {'draft':None,'message':'aggregate'}
    monkeypatch.setattr(module,'respond_context',respond)
    assert TestClient(module.app).post('/api/assistant/live-chat',json={'message':'相似案例有幾筆','side':'SELL'}).json()['draft'] is None


# 2026-11-12: every market question gets cases and advice; a sentence's own side
# and levels drive a read-only analysis plan (never the order ticket).
import pytest


class _Stop(Exception):
    pass


def _capture(monkeypatch, bid='3920.00', ask='3920.20'):
    seen = {}
    snapshot = dict(connection_status='CONNECTED', symbol=dict(lot_size_cents=10000, min_volume_cents=100),
                    quote=dict(status='CURRENT', bid=bid, ask=ask, age_seconds=0,
                               source_time_utc=datetime.now(timezone.utc).isoformat()))
    monkeypatch.setattr(module.demo_market_stream, 'query_snapshot', lambda: snapshot)
    monkeypatch.setattr(module, 'build_live_context', lambda s, now=None, **k: {'status': 'CURRENT'})
    monkeypatch.setattr(module, 'profile_from_live_dual_snapshot', lambda s: {})
    monkeypatch.setattr(module, 'signal_for_query', lambda q: {'side': 'SELL'})
    def retrieval(snap, side):
        seen['retrieval_side'] = side
        return {'cases': []}, {}
    monkeypatch.setattr(module, '_live_retrieval', retrieval)
    def advice(snap, query, side, draft, now):
        seen.update(advice_side=side, advice_draft=draft)
        return {'action': 'WAIT'}
    monkeypatch.setattr(module, '_frozen_trade_advice', advice)
    def prepare(snap, side, retrieval, query, **kw):
        seen.update(side=side, draft=kw['draft'], advice=kw['advice'])
        raise _Stop()
    monkeypatch.setattr(module, 'prepare_analysis', prepare)
    return seen


def _ask(body):
    with pytest.raises(_Stop):
        TestClient(module.app).post('/api/assistant/live-chat', json=body)


def test_which_side_question_without_side_compares_with_cases_and_advice(monkeypatch):
    seen = _capture(monkeypatch)
    _ask({'message': '現在該做多還是做空？'})
    assert seen['advice_side'] is None and seen['retrieval_side'] == 'SELL'
    assert seen['advice'] == {'action': 'WAIT'} and seen['draft'] is None


def test_trader_levels_become_a_labeled_analysis_plan(monkeypatch):
    seen = _capture(monkeypatch)
    _ask({'message': '3930空，停損3945', 'draft': {'side': 'BUY', 'sl': '3800', 'lot': '0.5'}})
    plan = seen['draft']
    assert seen['retrieval_side'] == 'SELL' and seen['advice_side'] == 'SELL'
    assert plan['plan_source'] == 'MESSAGE' and plan['side'] == 'SELL'
    assert (plan['order_type'], plan['limit_price'], plan['sl'], plan['lot']) == ('LIMIT', '3930', '3945', '0.01')
    assert any('最小手數' in n for n in plan['plan_notes'])


def test_crossed_entry_is_analysed_as_a_breakdown_without_touching_the_ticket(monkeypatch):
    seen = _capture(monkeypatch, bid='3940.00', ask='3940.20')
    _ask({'message': '3930空，停損3945', 'side': 'SELL'})
    assert seen['draft']['order_type'] == 'STOP' and seen['advice_draft']['order_type'] == 'LIMIT'


def test_follow_up_with_known_side_gets_side_advice_and_no_invented_plan(monkeypatch):
    seen = _capture(monkeypatch)
    _ask({'message': '那風險呢？', 'side': 'BUY', 'draft': {'side': 'BUY', 'lot': '0.1'}})
    assert seen['advice_side'] == 'BUY' and seen['retrieval_side'] == 'BUY'
    assert 'plan_source' not in seen['draft']


def test_advice_costs_fall_back_to_the_current_spread_and_say_so(monkeypatch):
    for scenario in ('BASELINE', 'STRESS'):
        for kind in ('SPREAD', 'COMMISSION', 'SLIPPAGE'):
            monkeypatch.delenv(f'GOLD_ADVICE_{scenario}_{kind}_USD_PER_OZ', raising=False)
    costs = module._advice_costs(dict(quote=dict(bid='3920.00', ask='3920.17')))
    assert costs == dict(baseline_usd_per_oz='0.17', stress_usd_per_oz='0.44', source='QUOTE_SPREAD')
    assert module._advice_costs({}) is None
    assert module._advice_costs(dict(quote=dict(bid='3920.2', ask='3920.0'))) is None


def test_configured_advice_costs_take_precedence(monkeypatch):
    for scenario, spread in (('BASELINE', '0.2'), ('STRESS', '0.5')):
        monkeypatch.setenv(f'GOLD_ADVICE_{scenario}_SPREAD_USD_PER_OZ', spread)
        monkeypatch.setenv(f'GOLD_ADVICE_{scenario}_COMMISSION_USD_PER_OZ', '0.05')
        monkeypatch.setenv(f'GOLD_ADVICE_{scenario}_SLIPPAGE_USD_PER_OZ', '0')
    costs = module._advice_costs(dict(quote=dict(bid='3920.00', ask='3920.17')))
    assert costs == dict(baseline_usd_per_oz='0.25', stress_usd_per_oz='0.55', source='CONFIGURED')
