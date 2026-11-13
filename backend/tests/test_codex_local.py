import json,os
from pathlib import Path
from backend import codex_local as c

def test_env_and_safe_arguments_have_no_broker_tokens_or_user_customizations(monkeypatch):
 monkeypatch.setenv('CTRADER_ACCESS_TOKEN','PRIVATE');monkeypatch.setenv('GOLD_LLM_API_KEY','PRIVATE')
 assert 'CTRADER_ACCESS_TOKEN' not in c.environment() and 'GOLD_LLM_API_KEY' not in c.environment()
 flags=c.exec_flags('指示')
 assert '--ignore-user-config' in flags and '--ephemeral' in flags and 'read-only' in flags
 assert 'features.shell_tool=false' in flags and 'features.hooks=false' in flags and 'features.plugins=false' in flags
 assert not any('dangerously' in s for s in flags)

def test_model_capabilities_are_sanitized_and_account_identity_not_returned():
 info=c.capabilities({'account':{'type':'chatgpt','email':'private@example.com'}}, {'data':[{'id':'a','model':'model-a','displayName':'Model A','isDefault':True,'defaultReasoningEffort':'medium','supportedReasoningEfforts':[{'reasoningEffort':'low'},{'reasoningEffort':'medium'}]}]})
 assert info['authenticated'] and info['model_options']==['model-a'] and 'email' not in str(info)
 assert info['models'][0]['efforts']==['low','medium']
 assert not c.capabilities({'account':None},{'data':[]})['authenticated']

def test_result_parser_rejects_tools_errors_and_multiple_answers():
 ok=json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'{"sections":[]}'}})+'\n'+json.dumps({'type':'turn.completed'})
 assert c.parse_output(ok,True)==('ok','{"sections":[]}')
 assert c.parse_output(ok+'\n'+json.dumps({'type':'item.started','item':{'type':'command_execution'}}),True)[0]=='tool_use_rejected'
 assert c.parse_output('{"type":"turn.failed"}',False)[0]!='ok'

def test_completion_requires_valid_capability_and_argv_is_not_shell(monkeypatch):
 monkeypatch.setattr(c,'configuration',lambda:dict(authenticated=True,models=[dict(id='model-a',efforts=['low'])],model='model-a',default_effort='low'))
 monkeypatch.setattr(c,'command',lambda:['official-codex']);calls=[]
 class Process:
  returncode=0
  def __init__(self,argv,**kwargs):calls.append((argv,kwargs))
  def communicate(self,input=None,timeout=None):return json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'{}'}})+'\n'+json.dumps({'type':'turn.completed'}),''
 monkeypatch.setattr(c.subprocess,'Popen',Process)
 r=c.complete('system','payload',json_output=True,model='model-a',effort='low');assert r['status']=='ok'
 assert calls[0][1]['shell'] is False and calls[0][0][-1]=='-' and calls[0][0][calls[0][0].index('--model')+1]=='model-a'
 assert c.complete('system','payload',model='model-a;attack',effort='low')['status']=='invalid_configuration'

def test_old_cli_without_isolation_flags_is_not_probed_or_reported_ready(monkeypatch):
 monkeypatch.setattr(c,'command',lambda:['old-codex']);monkeypatch.setattr(c,'_cache',None)
 monkeypatch.setattr(c.subprocess,'run',lambda *a,**k:type('Help',(),{'returncode':0,'stdout':'old flags only'})())
 monkeypatch.setattr(c,'RPC',lambda *a:(_ for _ in ()).throw(AssertionError('must stop before auth probe')))
 assert c.configuration()['reason']=='cli_upgrade_required'


def test_cli_notice_items_are_ignored_but_real_tools_and_failures_are_not():
 notice=json.dumps({'type':'item.completed','item':{'type':'error','message':'Code Mode is unavailable because code-mode host is disabled.'}})
 answer=json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'說明如下 {"sections":[]} 以上'}})
 done=json.dumps({'type':'turn.completed'})
 assert c.parse_output('\n'.join([notice,answer,done]),True)==('ok','{"sections":[]}')
 for tool in ('command_execution','file_change','mcp_tool_call','web_search'):
  started=json.dumps({'type':'item.started','item':{'type':tool}})
  assert c.parse_output('\n'.join([notice,started,answer,done]),True)[0]=='tool_use_rejected'
 assert c.parse_output('\n'.join([notice,answer,'{"type":"turn.failed"}']),True)[0]=='provider_error'
 two=json.dumps({'type':'item.completed','item':{'type':'agent_message','text':'{"a":1} {"b":2}'}})
 assert c.parse_output('\n'.join([two,done]),True)[0]=='invalid_response'


def test_research_mode_only_turns_on_web_search():
    from backend import codex_local
    assert 'web_search="disabled"' in codex_local.restrictions()
    web = codex_local.restrictions(web=True)
    assert 'web_search="live"' in web and 'web_search="disabled"' not in web
    assert 'features.shell_tool=false' in web


def test_web_search_items_are_allowed_only_in_research_mode():
    import json
    from backend.codex_local import parse_output
    rows = [dict(type='item.completed', item=dict(type='web_search', query='gold')),
            dict(type='item.completed', item=dict(type='agent_message', text='{"sections":[]}')),
            dict(type='turn.completed')]
    out = '\n'.join(json.dumps(r) for r in rows)
    assert parse_output(out, True)[0] == 'tool_use_rejected'
    assert parse_output(out, True, web=True) == ('ok', '{"sections":[]}')


def test_research_mode_passes_the_top_level_search_flag_before_exec():
    from backend.codex_local import exec_flags
    assert exec_flags('s')[0] == 'exec' and '--search' not in exec_flags('s')
    web = exec_flags('s', web=True)
    assert web[:2] == ['--search', 'exec']


def test_research_mode_keeps_only_the_search_host_and_reads_the_final_message():
    import json
    from backend import codex_local
    web = codex_local.restrictions(web=True)
    assert 'features.code_mode_host=false' not in web and 'features.code_mode=false' in web
    assert 'features.code_mode_host=false' in codex_local.restrictions()
    rows = [dict(type='item.completed', item=dict(type='agent_message', text='我去查一下。')),
            dict(type='item.completed', item=dict(type='web_search', query='fed')),
            dict(type='item.completed', item=dict(type='agent_message', text='{"sections":[]}')),
            dict(type='turn.completed')]
    out = '\n'.join(json.dumps(r) for r in rows)
    assert codex_local.parse_output(out, True, web=True) == ('ok', '{"sections":[]}')
    assert codex_local.parse_output(out, True)[0] == 'tool_use_rejected'
