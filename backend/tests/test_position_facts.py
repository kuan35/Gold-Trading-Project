"""Position facts for the chat: synthetic accounts only, no identifiers leak."""
import json

from backend.position_facts import position_facts, asks_about_positions


def snapshot(**account):
    base = dict(status='CURRENT', currency='USD', balance='1000', account_key='SECRET_KEY',
                account_last4='9876', all_positions_count=3, all_pending_orders_count=1,
                pnl_status='CURRENT', net_unrealized_pnl='-12.50',
                positions=[dict(id='P1', side='SELL', lot='0.02', volume_units='2.00', entry='3930.00',
                                sl='3945.00', tp='3900.00', opened_at_utc='2026-11-12T12:00:00+00:00',
                                net_pnl='-1.20', gross_pnl='-1.00')],
                pending_orders=[dict(id='O1', side='BUY', lot='0.01', order_type='LIMIT', status='ACCEPTED',
                                     limit_price='3890.00', stop_price=None, sl='3880.00', tp=None,
                                     intent='OPEN')])
    base.update(account)
    return dict(environment='live', quote=dict(status='CURRENT', bid='3930.40', ask='3930.60'), account=base)


NOW = 1794492000.0  # 2026-11-12T14:00:00Z


def by_id(facts):
    return {f['id']: f for f in facts}


def test_each_gold_position_becomes_a_tokenised_fact_without_account_identifiers():
    facts = by_id(position_facts(snapshot(), now=NOW))
    p = facts['position.1']['values']
    assert p['pos1_side_state'] == '空單' and p['pos1_lot'] == '0.02' and p['pos1_entry'] == '3930.00'
    assert p['pos1_mark'] == '3930.60'           # a short closes at the ask
    assert p['pos1_pnl'] == '-1.20'
    assert p['pos1_stop_pnl'] == '-30.00'        # (3930-3945) x 2 oz
    assert p['pos1_stop_distance'] == '14.40'    # 3945 - 3930.60
    assert p['pos1_held'] == '2小時0分'
    summary = facts['position.summary']['values']
    assert summary['pos_env_state'] == 'LIVE（真實資金）' and summary['pos_count'] == '1'
    assert summary['pos_other_count'] == '2' and summary['pos_pending_count'] == '1'
    assert facts['position.pending1']['values']['pend1_price'] == '3890.00'
    text = json.dumps(position_facts(snapshot(), now=NOW), ensure_ascii=False)
    assert 'SECRET_KEY' not in text and '9876' not in text and 'P1' not in text


def test_missing_stop_and_unready_account_are_stated_not_guessed():
    s = snapshot(positions=[dict(id='P2', side='BUY', lot='0.01', volume_units='1.00', entry='3920.00',
                                 sl=None, tp=None, opened_at_utc=None, net_pnl=None)])
    p = by_id(position_facts(s, now=NOW))['position.1']['values']
    assert p['pos1_sl'] == '未設定' and p['pos1_stop_pnl'] == '未設停損，損失沒有上限'
    assert p['pos1_pnl'] == '資料不足' and p['pos1_held'] == '資料不足'
    unready = position_facts(dict(environment='demo', account=dict(status='STALE')), now=NOW)
    assert [f['id'] for f in unready] == ['position.summary']
    assert '未就緒' in unready[0]['values']['pos_status_state']


def test_flat_account_says_no_position():
    facts = position_facts(snapshot(positions=[], pending_orders=[], all_positions_count=0,
                                    all_pending_orders_count=0), now=NOW)
    assert [f['id'] for f in facts] == ['position.summary']
    assert facts[0]['values']['pos_count'] == '0'


def test_position_questions_are_recognised():
    for q in ('空單要不要先出場', '我的單子現在怎樣', '要不要減碼', '浮虧了怎麼辦', '持倉風險多大'):
        assert asks_about_positions(q)
    assert not asks_about_positions('CPI是什麼')


def test_the_model_sees_position_detail_only_when_asked():
    from backend.live_assistant import relevant_ids
    facts = [dict(id='quote', text='q', values={})] + position_facts(snapshot(), now=NOW)
    context = dict(facts=facts)
    assert {'position.summary', 'position.1', 'position.pending1'} <= set(relevant_ids(context, '空單要不要先出場'))
    ids = relevant_ids(context, '黃金會漲嗎')
    assert 'position.summary' in ids and 'position.1' not in ids


def test_chat_attaches_this_environment_positions(monkeypatch):
    import importlib
    from fastapi.testclient import TestClient
    import pytest
    module = importlib.import_module('backend.app')
    seen = {}
    class Stop(Exception):
        pass
    monkeypatch.setattr(module.demo_market_stream, 'query_snapshot', lambda: dict(snapshot(), environment='demo'))
    monkeypatch.setattr(module, 'build_live_context', lambda s, now=None, **k: {'status': 'STALE'})
    monkeypatch.setattr(module, 'prepare_analysis', lambda *a, **k: dict(context=dict(status='CURRENT', facts=[])))
    monkeypatch.setattr(module.analysis_snapshots, 'put', lambda bundle: bundle)
    def respond(context, question, **kw):
        seen['facts'] = context['facts']
        raise Stop()
    monkeypatch.setattr(module, 'respond_context', respond)
    with pytest.raises(Stop):
        TestClient(module.app).post('/api/assistant/live-chat', json={'message': '我的空單怎麼辦', 'include_cases': False})
    summary = next(f for f in seen['facts'] if f['id'] == 'position.summary')
    assert summary['values']['pos_env_state'] == 'DEMO（模擬）'
