"""Official CLI adapter: text plus an optional chart PNG. Never reads tokens or exposes agent tools."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time

SLOT=threading.Lock()
MODELS=('sonnet','opus','haiku')
EFFORTS=('low','medium','high','xhigh','max')
_PROBE_LOCK=threading.Lock()
_probe=None


def command():
    candidate=os.getenv('GOLD_CLAUDE_EXECUTABLE','').strip() or shutil.which('claude')
    if not candidate:return None
    path=Path(candidate).resolve()
    if not path.is_file():return None
    # Do not execute npm cmd/PowerShell wrappers: their shell quoting cannot
    # safely carry arbitrary prompts. Invoke the official Node entrypoint.
    if path.suffix.lower() in ('.cmd','.ps1','.bat'):
        package=path.parent/'node_modules/@anthropic-ai/claude-code'
        native=package/'bin/claude.exe'
        path=native if native.is_file() else package/'cli.js'
        if not path.is_file():return None
    if path.suffix.lower()=='.js':
        node=shutil.which('node')
        return [node,str(path)] if node else None
    return [str(path)]


def environment():
    allowed={'PATH','PATHEXT','SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP','APPDATA',
      'LOCALAPPDATA','USERPROFILE','HOMEDRIVE','HOMEPATH','HOME','LANG','LC_ALL',
      'PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','USERDOMAIN','USERNAME',
      'CLAUDE_CONFIG_DIR','NODE_EXTRA_CA_CERTS','HTTPS_PROXY','HTTP_PROXY','NO_PROXY'}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1',CLAUDE_CODE_MAX_OUTPUT_TOKENS='2048')
    return env


def safe_flags(*,web=False):
    # safe-mode preserves official authentication while disabling project and
    # user customizations; bare mode instead requires API authentication.
    # 2026-11-12: research mode (news questions) may use web search/fetch only;
    # no shell, file, MCP or order tools exist in either mode.
    tools=['--tools','WebSearch,WebFetch','--allowedTools','WebSearch,WebFetch'] if web else ['--tools','']
    return ['--safe-mode',*tools,'--disallowedTools','mcp__*',
      '--strict-mcp-config','--mcp-config','{"mcpServers":{}}',
      '--setting-sources','','--settings','{"disableAllHooks":true}',
      '--disable-slash-commands']


def process_options(cwd):
    kw=dict(cwd=cwd,env=environment(),shell=False,stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
    if os.name=='nt':kw['creationflags']=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP
    else:kw['start_new_session']=True
    return kw


def clear_probe_cache():
    global _probe
    with _PROBE_LOCK:_probe=None


def configuration():
    global _probe
    cmd=command()
    if not cmd:return dict(installed=False,authenticated=False,reason='cli_not_installed')
    key=(tuple(cmd),os.getenv('CLAUDE_CONFIG_DIR',''))
    with _PROBE_LOCK:
        if _probe and _probe[0]==key and time.monotonic()-_probe[1]<10:return dict(_probe[2])
        result=dict(installed=True,authenticated=False,reason='cli_probe_failed')
        try:
            with tempfile.TemporaryDirectory(prefix='gold-desk-claude-probe-') as cwd:
                options=process_options(cwd);options.pop('stdin')
                p=subprocess.run(cmd+safe_flags()+['auth','status'],timeout=6,**options)
            body=json.loads(p.stdout)
            if type(body.get('loggedIn')) is bool:
                ready=p.returncode==0 and body['loggedIn']
                result.update(authenticated=ready,reason='ready' if ready else 'authentication_required')
        except (OSError,subprocess.TimeoutExpired,ValueError,TypeError,AttributeError):pass
        _probe=(key,time.monotonic(),dict(result))
        return result


def terminate(process):
    """Only terminate the subprocess tree created by this invocation."""
    try:
        if os.name=='nt':
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],
              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,
              creationflags=subprocess.CREATE_NO_WINDOW,check=False)
        else:os.killpg(process.pid,signal.SIGKILL)
    except (OSError,subprocess.TimeoutExpired):pass
    try:
        if process.poll() is None:process.kill()
        process.communicate(timeout=3)
    except (OSError,subprocess.TimeoutExpired):pass


def failure_status(text):
    value=text.lower()
    if any(s in value for s in ('not logged in','/login','login required','authentication','invalid api key','oauth token expired')):return 'authentication_failed'
    if any(s in value for s in ('rate limit','usage limit','hit your limit','429','overloaded')):return 'rate_limited'
    return 'provider_error'


def acquire_slot(slot):
    """Queue behind the running analysis (default 60 s) rather than failing at once."""
    try:wait=float(os.getenv('GOLD_LLM_QUEUE_SECONDS','60'))
    except ValueError:wait=60.0
    wait=min(max(wait,0.0),120.0)
    return slot.acquire(blocking=False) if wait<=0 else slot.acquire(timeout=wait)


def json_object_text(text):
    """Return the one JSON object in a reply, tolerating a fence or brief prose.

    Models sometimes add a sentence or a Markdown fence around the object. One
    object is read; two objects, arrays or a broken object stay invalid. All
    downstream fact, number and citation checks still run on the result.
    """
    fence=re.fullmatch(r'\s*```(?:json)?\s*\n([\s\S]*?)\n```\s*',text,flags=re.I)
    if fence:text=fence.group(1)
    try:
        if isinstance(json.loads(text),dict):return text
    except ValueError:pass
    start=text.find('{')
    if start<0:raise ValueError('no JSON object')
    parsed,end=json.JSONDecoder().raw_decode(text,start)
    if not isinstance(parsed,dict) or '{' in text[end:]:raise ValueError('expected one JSON object')
    return text[start:end]


def image_message(prompt,image):
    """One stream-json user turn carrying the prompt and a PNG chart."""
    import base64
    return json.dumps(dict(type='user',message=dict(role='user',content=[dict(type='text',text=prompt),
        dict(type='image',source=dict(type='base64',media_type='image/png',data=base64.b64encode(image).decode('ascii')))])))+'\n'


def stream_result(stdout):
    """The final result row of a stream-json run, or None."""
    found=None
    for line in stdout.splitlines():
        try:row=json.loads(line)
        except ValueError:continue
        if isinstance(row,dict) and row.get('type')=='result':found=row
    return found


def stream_text(stdout):
    """Every text block of the last assistant message, joined in order.

    The CLI can split one answer into several text blocks (2026-11-23: around a
    rate_limit_event) while its result row keeps only the last block.
    """
    messages=[]
    for line in stdout.splitlines():
        try:row=json.loads(line)
        except ValueError:continue
        if isinstance(row,dict) and row.get('type')=='assistant' and isinstance(row.get('message'),dict):messages.append(row['message'])
    if not messages:return ''
    last=messages[-1].get('id')
    return ''.join(item['text'] for message in messages if last is None or message.get('id')==last
                   for item in message.get('content') or [] if isinstance(item,dict) and item.get('type')=='text' and isinstance(item.get('text'),str))


def complete(system,prompt,*,json_output=False,model=None,effort=None,web=False,image=None):
    model=(model or os.getenv('GOLD_CLAUDE_MODEL','sonnet')).strip()
    effort=(effort or os.getenv('GOLD_CLAUDE_EFFORT','medium')).strip()
    result=dict(status='provider_error',text=None,model=model,requested_effort=effort,provider='claude_code')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9._:-]{0,100}',model):return dict(result,status='invalid_configuration')
    if effort not in EFFORTS:return dict(result,status='invalid_configuration')
    try:timeout=float(os.getenv('GOLD_CLAUDE_TIMEOUT_SECONDS','120'))
    except ValueError:return dict(result,status='invalid_configuration')
    if not 1<=timeout<=150 or len(prompt)>180_000 or len(system)>30_000:return dict(result,status='invalid_configuration')
    if image is not None and (not isinstance(image,bytes) or not image.startswith(b'\x89PNG') or len(image)>1_500_000):return dict(result,status='invalid_image')
    cmd=command()
    if not cmd:return dict(result,status='cli_not_installed')
    if not acquire_slot(SLOT):return dict(result,status='busy')
    try:
        with tempfile.TemporaryDirectory(prefix='gold-desk-claude-') as cwd:
            # A chart travels as an image block in one stream-json turn; tools stay off.
            formats=['--input-format','stream-json','--output-format','stream-json','--verbose'] if image is not None else ['--output-format','json']
            argv=cmd+safe_flags(web=web)+['-p',*formats,'--no-session-persistence',
                '--max-turns','12' if web else '1','--model',model,'--effort',effort,'--system-prompt',system+('\n只回覆 JSON 物件，不要 Markdown。' if json_output else '')]
            process=subprocess.Popen(argv,**process_options(cwd))
            try:stdout,stderr=process.communicate(input=image_message(prompt,image) if image is not None else prompt,timeout=timeout)
            except subprocess.TimeoutExpired:
                terminate(process)
                return dict(result,status='timeout')
        if len(stdout)>3_000_000 or len(stderr)>1_000_000:return dict(result,status='invalid_response')
        if image is not None:
            body=stream_result(stdout)
            if body is None:return dict(result,status=failure_status(stdout+'\n'+stderr) if process.returncode else 'invalid_response')
        else:
            try:body=json.loads(stdout)
            except ValueError:return dict(result,status=failure_status(stdout+'\n'+stderr) if process.returncode else 'invalid_response')
        if not isinstance(body,dict):return dict(result,status='invalid_response')
        if body.get('subtype') in ('error_max_turns','error_max_budget_usd','error_max_structured_output_retries'):
            return dict(result,status='truncated')
        if process.returncode!=0:return dict(result,status=failure_status(stdout+'\n'+stderr))
        if body.get('type')!='result' or body.get('subtype')!='success' or body.get('is_error') is not False:
            return dict(result,status=failure_status(stdout))
        text=body.get('result')
        if not isinstance(text,str) or not text.strip():return dict(result,status='invalid_response')
        if json_output:
            try:text=json_object_text(text)
            except ValueError:
                # A result holding only the last of several text blocks is read whole from the stream.
                try:text=json_object_text(stream_text(stdout) if image is not None else '')
                except ValueError:return dict(result,status='invalid_response')
        return dict(result,status='ok',text=text.strip(),image_attached=image is not None)
    except OSError:return dict(result,status='cli_unavailable')
    finally:SLOT.release()
