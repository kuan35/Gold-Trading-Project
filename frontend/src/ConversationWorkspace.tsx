import {AgentOrb,AgentTopbar,RAIL_EVENT} from './experience/AgentDesk';
import Rq3Prior,{emptyPrior,priorFields,type Rq3PriorValue} from './Rq3Prior';
import AgentDrawer,{type DrawerTab} from './experience/AgentDrawer';
import AgentAnswer from './experience/AgentAnswer';
import {DraftAgentSession} from './draftAgent';
import {requestModelOptions} from './modelSettings';
import {useTicketPreview} from './TicketPreview';
import TradingToolsPanel from './TradingToolsPanel';
import {fallbackNotice,isModelAnalysis} from './assistantProvider';
import AssistantSettings from './experience/AssistantSettings';
import ConversationHistoryActions from './ConversationHistoryActions';
import type {ComparisonSelection} from './caseComparisonData';
import {memo,useEffect,useRef,useState,type FormEvent,type RefObject} from 'react';
import {api,readAPIResponse} from './api';import type {Side} from './types';import type {DemoMarket} from './demoMarket';import type {MarketReply} from './LiveAssistant';
import type {DraftAssessment} from './agentSummary';
import ConversationResize from './ConversationResize';import {CHAT_HEIGHT_KEY,savedChatHeight} from './chatSize';
import ConversationHelp from './ConversationHelp';import {nearChatBottom,turnScrollTarget} from './conversationScroll';
import TicketCheckAction from './TicketCheckAction';
import SharedTicket from './SharedTicket';import ConversationReply from './ConversationReply';import ConversationCharts from './ConversationCharts';import ConversationOrderReview,{type CheckedOrder} from './ConversationOrderReview';
import {emptyInput,patchInput,missingInput,acceptRevision,discussionSide,type InputPatch} from './conversationState';
import {DESK_HISTORY_KEY,LIVE_HISTORY_KEY,decodeArchive,saveConversationArchive,makeArchiveEntry,mergeArchive,renameConversation,deleteConversation,needsAnalysis,changedFields,type ArchiveTurn,type ArchiveEntry,type ArchiveLoad} from './deskConversations';
import {archiveTurn} from './conversationArchive';
import ArchivedConversationReply from './ArchivedConversationReply';
import {ConversationSessions,normalizeArchivedChart,type ArchivedChart} from './analysisHistory';
import {persistConversationDeletion} from './deskConversations';
import {goldQuestionKind,requestsMacroContext} from './macroEventModel';import {generalQuestion,curatedGoldKnowledge} from './generalChat';
import {DeskRail,DeskMarketHeader,DeskIcon} from './DeskChrome';
import DeskAccountTray from './DeskAccountTray';
import AssistantControl,{useAssistantSettings} from './AssistantControl';
import {buildDialogueMemory} from './dialogueMemory';
import {adviceMode,adviceSide,riskBudgetFields,type AdviceMode,type RiskBudget} from './tradeAdvice';
import ChatActionCard from './ChatActionCard';
import type {AccountAction} from './accountActions';
type TicketOrigin='inline'|'side';
const cancelledDraftAnalysis={agentPending:false,noteImportant:true,note:'這次助手分析已取消。請用目前欄位重新檢查委託。'};
type Interpretation={intent:string;analysis_side:Side|null;patch:InputPatch;proposal:InputPatch;message:string;missing_fields:string[];input_revision:number;focus?:'COMPARE'|null;action?:AccountAction|null};
type Turn={id:number;question:string;at?:string;action?:AccountAction;note?:string;noteImportant?:boolean;agentPending?:boolean;reply?:MarketReply;proposal?:InputPatch;proposalRevision?:number;error?:string;record?:ArchiveTurn};
type TurnActions={chart:(reply:MarketReply,mode:'analysis'|'cases',period?:'5m'|'15m'|'1h',selection?:ComparisonSelection)=>void;apply:(turn:Turn)=>void};
const TurnContent=memo(function TurnContent({turn:t,light,revision,locked,actions,market,environment}:{turn:Turn;light:boolean;revision:number;locked:boolean;actions:RefObject<TurnActions>;market:DemoMarket|null;environment:'demo'|'live'}){
 const answer=t.reply&&<AgentAnswer reply={t.reply} question={t.question} light={light} currentRevision={revision} onChart={(...args)=>actions.current.chart(t.reply!,...args)}/>;
 return <><div className="ag-user"><p>{t.question}</p></div>
  {t.record&&<ArchivedConversationReply record={t.record} light={light} onChart={(...args)=>actions.current.chart(...args)}/>}
  {t.reply?.trade_advice&&answer}
  {t.note&&(t.noteImportant||!t.reply)&&<p className="ag-note">{t.note}</p>}
  {t.action&&<ChatActionCard action={t.action} market={market} environment={environment}/>}
  {t.agentPending&&<p className="ag-note" role="status">助手正在解讀這份固定草稿快照…</p>}
  {t.proposal&&<button type="button" className="ag-apply" disabled={locked||revision!==t.proposalRevision} onClick={()=>actions.current.apply(t)}>套用到草稿{revision!==t.proposalRevision?'（欄位已更新，請重新討論）':''}</button>}
  {!t.reply?.trade_advice&&answer}
  {t.error&&<p className="ag-error" role="alert">{t.error}</p>}
 </>;
});
const newThreadId=()=>`chat-${globalThis.crypto?.randomUUID?.()??Date.now()+'-'+Math.random().toString(36).slice(2)}`;
export default function ConversationWorkspace({market,light,visible,onHistory,onNavigate,onToggleTheme,onBusyChange,environment='demo',onEnvironment}:{market:DemoMarket|null;light:boolean;visible:boolean;onHistory:()=>void;onNavigate?:(view:'replay'|'live')=>void;onToggleTheme?:()=>void;onBusyChange?:(busy:boolean)=>void;environment?:'demo'|'live';onEnvironment?:(value:'demo'|'live')=>void}){
 const historyKey=environment==='live'?LIVE_HISTORY_KEY:DESK_HISTORY_KEY;
 const brokerPath=environment==='live'?'/live':'/broker';
 const assistantSettings=useAssistantSettings();
 const draftAgent=useRef(new DraftAgentSession()),pendingAgent=useRef<number|null>(null);
 const [drawer,setDrawer]=useState(true),[drawerTab,setDrawerTab]=useState<DrawerTab>('order'),[settingsOpen,setSettingsOpen]=useState(false),[chooseCaseSide,setChooseCaseSide]=useState(false);
 const [toolsTab,setToolsTab]=useState<'plans'|'alerts'|'broker'>('plans'),[planNote,setPlanNote]=useState('');
 const [prior,setPrior]=useState<Rq3PriorValue>(emptyPrior);
 const planNotes=useRef(new Map<string,string>());
 const historyDialog=useRef<HTMLDialogElement>(null),railRef=useRef<(command:string)=>void>(()=>{});
 useEffect(()=>{const rail=(event:Event)=>railRef.current((event as CustomEvent).detail);const settings=()=>setSettingsOpen(true);window.addEventListener(RAIL_EVENT,rail);window.addEventListener('gd:settings',settings);return()=>{window.removeEventListener(RAIL_EVENT,rail);window.removeEventListener('gd:settings',settings);};},[]);

 const [archive,setArchive]=useState<ArchiveLoad>(()=>{try{return decodeArchive(typeof localStorage==='undefined'?null:localStorage.getItem(historyKey));}catch{return {items:[],writable:false,error:'此瀏覽器無法保存對話。'};}});
 const [threadId,setThreadId]=useState(()=>archive.activeId??archive.items[0]?.id??newThreadId()),[historyError,setHistoryError]=useState(''),[mobileTicket,setMobileTicket]=useState(false);
 const [chatShare,setChatShare]=useState<number|null>(null);const grid=useRef<HTMLDivElement>(null);
 const [chatHeight,setChatHeight]=useState<number|null>(()=>{try{return typeof localStorage==='undefined'?null:savedChatHeight(localStorage.getItem(CHAT_HEIGHT_KEY));}catch{return null;}});
 useEffect(()=>{const save=()=>{try{if(chatHeight===null)localStorage.removeItem(CHAT_HEIGHT_KEY);else localStorage.setItem(CHAT_HEIGHT_KEY,String(chatHeight));}catch{}};const timer=window.setTimeout(save,200);window.addEventListener('pagehide',save);return()=>{window.clearTimeout(timer);window.removeEventListener('pagehide',save);};},[chatHeight]);
 const [showLatest,setShowLatest]=useState(false);
 const log=useRef<HTMLDivElement>(null),follow=useRef(true),lastSeen=useRef(0);
 const [input,setInput]=useState(emptyInput),[revision,setRevision]=useState(0),[turns,setTurns]=useState<Turn[]>(()=>archive.items.find(e=>e.id===threadId)?.turns.map((record,i)=>({id:-(i+1),question:record.question,at:record.at,record}))??[]),[text,setText]=useState('');
 const [riskBudget,setRiskBudget]=useState<RiskBudget>({mode:'usd',value:''});
 const budgetRef=useRef(riskBudget);
 const ticketPreview=useTicketPreview(input,market);
 const [busy,setBusy]=useState(false),[checking,setChecking]=useState(false),[clearing,setClearing]=useState(false),[locked,setLocked]=useState(false),[switchLocked,setSwitchLocked]=useState(false),[error,setError]=useState('');
 // Read-only model inference must not lock the application's navigation.
 // The ticket stays locked after a submission, but DEMO/LIVE switching only waits for work in flight.
 useEffect(()=>{onBusyChange?.(checking||clearing||switchLocked);},[checking,clearing,switchLocked,onBusyChange]);
 const [reviewOrigin,setReviewOrigin]=useState<TicketOrigin>('side'),[errorOrigin,setErrorOrigin]=useState<TicketOrigin>('side');
 const [checked,setChecked]=useState<{draft:CheckedOrder;revision:number;previousDraft?:CheckedOrder;assessment?:DraftAssessment}|null>(null),[inline,setInline]=useState(false),[chart,setChart]=useState<ArchivedChart|null>(()=>archive.items.find(e=>e.id===threadId)?.chart??null);
 const sessions=useRef(new ConversationSessions<Turn>()),currentChart=useRef(chart);
 const inputRef=useRef(input),revisionRef=useRef(0),sideRef=useRef<Side|null>(null),lockedRef=useRef(false),working=useRef(false),checkWorking=useRef(false),checkedRef=useRef(checked),sequence=useRef(0),lastTurn=useRef<HTMLDivElement>(null),chartTrigger=useRef<HTMLElement|null>(null);
 const activeThread=useRef(threadId),requests=useRef(new Map<string,AbortController>());
 useEffect(()=>{
  if(!turns.length||turns.every(t=>t.record))return;
  const records=turns.map(archiveTurn);
  if(!records.length)return;
  const chart=normalizeArchivedChart(currentChart.current,records.flatMap(r=>r.analysis_ref?[r.analysis_ref]:[]));
  setArchive(previous=>({...previous,items:mergeArchive(previous.items,{...makeArchiveEntry(threadId,records,Date.now()),...(chart?{chart}:{})})}));
 },[turns,threadId]);
 useEffect(()=>{if(!archive.writable)return;try{setHistoryError(saveConversationArchive(localStorage,archive.items,threadId,historyKey).error);}catch{setHistoryError('此瀏覽器無法保存對話；這次變更未儲存。');}},[archive,threadId,historyKey]);
 const openThread=(entry?:ArchiveEntry)=>{
  if(checkWorking.current||lockedRef.current)return;
  if(entry?.id===threadId)return;
  planNotes.current.set(threadId,planNote);setPlanNote(entry?planNotes.current.get(entry.id)??'':'');
  cancelDraftAgent();sessions.current.save(threadId,turns.map(t=>t.agentPending?{...t,...cancelledDraftAnalysis}:t),currentChart.current);
  const cached=entry?sessions.current.get(entry.id):undefined,nextChart=cached?.chart??entry?.chart??null;
  setTurns(cached?.turns??(entry?entry.turns.map(record=>({id:++sequence.current,question:record.question,at:record.at,record})):[]));
  const nextId=entry?.id??newThreadId();activeThread.current=nextId;working.current=requests.current.has(nextId);setBusy(working.current);
  setThreadId(nextId);setText('');setChart(nextChart);currentChart.current=nextChart;sideRef.current=null;follow.current=true;setShowLatest(false);setChooseCaseSide(false);if(log.current)log.current.scrollTop=0;
 };
 const rememberChart=(next:ArchivedChart|null,display=true)=>{
  currentChart.current=next;if(display)setChart(next);
  setArchive(previous=>{
   let item=previous.items.find(e=>e.id===threadId);
   if(!item){if(!turns.length)return previous;item=makeArchiveEntry(threadId,turns.map(archiveTurn),Date.now());}
   const {chart:old,...base}=item,normalized=normalizeArchivedChart(next,item.turns.flatMap(t=>t.analysis_ref?[t.analysis_ref]:[]));
   const updated={...base,...(normalized?{chart:normalized}:{})};
   if(JSON.stringify(updated)===JSON.stringify(item)&&previous.items.some(e=>e.id===threadId))return previous;
   return {...previous,items:[...previous.items.filter(e=>e.id!==threadId),updated].sort((a,b)=>b.updatedAt-a.updatedAt)};
  });
 };
 const showChart=(reply:MarketReply,mode:'analysis'|'cases',period?:'5m'|'15m'|'1h',selection?:ComparisonSelection)=>{
  if(!reply.snapshot_id)return;chartTrigger.current=document.activeElement instanceof HTMLElement?document.activeElement:null;
  rememberChart({id:reply.snapshot_id,analysis_ref:reply.analysis_ref,mode,period,selection});
 };
 const removeThread=(id:string)=>{
  if(checkWorking.current||lockedRef.current)return;
  const activeId=id===threadId?newThreadId():threadId;
  let cleanupRefs:string[]=[];
  try{if(archive.writable){const saved=persistConversationDeletion(localStorage,archive.items,id,activeId,historyKey);cleanupRefs=saved.cleanupRefs;if(!saved.ok)setHistoryError(saved.error);}}
  catch{setHistoryError('刪除尚未儲存，原本機分析仍保留。');}
  const pending=requests.current.get(id);requests.current.delete(id);pending?.abort('deleted');
  sessions.current.delete(id);
  planNotes.current.delete(id);
  if(id===threadId){cancelDraftAgent();activeThread.current=activeId;working.current=false;setBusy(false);setTurns([]);setThreadId(activeId);setText('');setPlanNote('');setChart(null);currentChart.current=null;sideRef.current=null;}
  setArchive(v=>({...v,items:deleteConversation(v.items,id)}));
  for(const ref of cleanupRefs)void fetch('/api/assistant/analyses/'+ref,{method:'DELETE'}).then(r=>{if(!r.ok)throw Error();}).catch(()=>setError('聊天已移除，但本機分析副本未能刪除；請確認本機服務。'));
 };
 inputRef.current=input;checkedRef.current=checked;
 useEffect(()=>()=>{const pending=[...requests.current.values()];requests.current.clear();pending.forEach(controller=>controller.abort());draftAgent.current.cancel();},[]);
 const setLock=(v:boolean)=>{lockedRef.current=v;setLocked(v);};
 const invalidateCheck=()=>{
  cancelDraftAgent();revisionRef.current+=1;setRevision(revisionRef.current);setError('');
  const previous=checkedRef.current;
  if(previous){setChecked(null);checkedRef.current=null;void api(`${brokerPath}/drafts/${previous.draft.id}/cancel`,{}).catch(()=>{});}
 };
 const patch=(p:InputPatch)=>{
  if(lockedRef.current||checkWorking.current)return;const next=patchInput(inputRef.current,p);if(JSON.stringify(next)===JSON.stringify(inputRef.current))return;
  inputRef.current=next;setInput(next);invalidateCheck();
 };
 const changeRiskBudget=(next:RiskBudget)=>{
  if(lockedRef.current||checkWorking.current)return;
  const previous=budgetRef.current;
  budgetRef.current=next;setRiskBudget(next);
  if(JSON.stringify(riskBudgetFields(previous))!==JSON.stringify(riskBudgetFields(next)))invalidateCheck();
 };
 const annotate=(id:number,part:Partial<Turn>)=>setTurns(items=>items.map(t=>t.id===id?{...t,...part}:t));
 const annotateThread=(target:string,id:number,part:Partial<Turn>)=>{
  if(activeThread.current===target){annotate(id,part);return;}
  const cached=sessions.current.get(target);if(!cached)return;
  const updated=cached.turns.map(t=>t.id===id?{...t,...part}:t);
  sessions.current.save(target,updated,cached.chart);
  const records=updated.map(archiveTurn);
  setArchive(previous=>({...previous,items:mergeArchive(previous.items,makeArchiveEntry(target,records,Date.now(),cached.chart??undefined))}));
 };
 const cancelDraftAgent=()=>{draftAgent.current.cancel();if(pendingAgent.current!==null){annotate(pendingAgent.current,cancelledDraftAnalysis);pendingAgent.current=null;}
  if(checkedRef.current?.assessment?.state==='pending'){const updated={...checkedRef.current,assessment:{state:'error',error:'這次助手分析已取消；請重新檢查委託。'} as DraftAssessment};checkedRef.current=updated;setChecked(updated);}
 };
 const send=async(question:string,forcedSide?:Side)=>{
  if(requests.current.has(threadId)||!question.trim())return;working.current=true;setBusy(true);setError('');setText('');
  const origin=threadId,initialInput={...inputRef.current},initialBudget={...budgetRef.current},initialSide=sideRef.current;
  let analysisInput=initialInput,analysisRevision=revisionRef.current;
  const id=++sequence.current,sentRevision=revisionRef.current;setTurns(v=>[...v,{id,question,at:new Date().toISOString()}]);
  const selectedOptions={...assistantSettings.requestOptions};
  const controller=new AbortController();requests.current.set(origin,controller);const timeout=window.setTimeout(()=>controller.abort('timeout'),180000);
  const receive=(part:Partial<Turn>)=>{if(requests.current.get(origin)===controller)annotateThread(origin,id,part);};
  const post=async<T,>(path:string,body:unknown):Promise<T>=>{const r=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:controller.signal});return readAPIResponse<T>(r);};
  const requestAnalysis=async(message:string,side:Side|null,advice_mode?:AdviceMode)=>{
   const reply=await post<MarketReply>(environment==='live'?'/live/assistant/chat':'/assistant/live-chat',{
    message,llm_enabled:true,...selectedOptions,conversation_id:threadId,conversation:buildDialogueMemory(turns,threadId),
    previous_questions:turns.slice(-4).map(t=>t.question.slice(0,600)),
    // Cases and advice are always requested; without a side the backend compares both.
    ...(side?{side}:{}),advice_mode,include_cases:true,include_macro:requestsMacroContext(question),
    draft:{...analysisInput,...riskBudgetFields(initialBudget)},input_revision:analysisRevision,
   });
   receive({reply});
  };
  try{
   const intentMode=adviceMode(question,adviceSide(question));
   if(intentMode==='COMPARE'){
    await requestAnalysis(question,initialInput.side??initialSide,'COMPARE');
    return;
   }
   const goldKind=intentMode?null:goldQuestionKind(question);
   const generalGold=goldKind==='knowledge'&&!curatedGoldKnowledge(question);
   if(goldKind&&!generalGold){
    if(import.meta.env.MODE==='pages'){receive({error:'黃金知識與事件工具需啟動本機後端。'});return;}
    const reply=await post<MarketReply>('/assistant/gold-chat',{message:question,llm_enabled:true,...selectedOptions,conversation_id:threadId,conversation:buildDialogueMemory(turns,threadId)});
    receive({reply});return;
   }
   if(!intentMode&&(generalGold||generalQuestion(question))){
    if(import.meta.env.MODE==='pages'){receive({error:'黃金交易助手需啟動本機後端。'});return;}
    const reply=await post<MarketReply>('/assistant/general-chat',{message:question,llm_enabled:true,...selectedOptions,conversation_id:threadId,conversation:buildDialogueMemory(turns,threadId)});
    receive({reply});return;
   }
   const interpretation=await post<Interpretation>('/assistant/interpret',{message:question,draft:initialInput,analysis_side:forcedSide??initialSide,input_revision:sentRevision});
   if(requests.current.get(origin)!==controller)return;
   const switched=activeThread.current!==origin,stale=switched||!acceptRevision(interpretation.input_revision,revisionRef.current);
   // Close/cancel/protect requests become a card; nothing is sent until the user clicks.
   if(!switched&&interpretation.intent==='ACCOUNT_ACTION'&&interpretation.action){receive({action:interpretation.action,note:interpretation.message,noteImportant:true});return;}
   const before=initialInput;
   if(!stale&&Object.keys(interpretation.patch).length){patch(interpretation.patch);analysisInput={...inputRef.current};analysisRevision=revisionRef.current;}
   const staleNote=switched?'已切換對話，本次沒有自動修改委託。':'欄位已在解析期間變更，本次沒有套用文字修改。';
   receive({noteImportant:stale||['CLARIFY','UNSUPPORTED','PREPARE','EDIT'].includes(interpretation.intent),note:stale?staleNote:interpretation.message,proposal:!stale&&interpretation.intent==='DISCUSS'&&Object.keys(interpretation.proposal).length?interpretation.proposal:undefined,proposalRevision:analysisRevision});
   if(interpretation.intent==='CLARIFY'||interpretation.intent==='UNSUPPORTED')return;
   if(interpretation.focus==='COMPARE'){await requestAnalysis(question,null,'COMPARE');return;}
   const side=discussionSide(forcedSide??interpretation.analysis_side,analysisInput.side,initialSide);if(!switched)sideRef.current=side;
   if(!needsAnalysis(interpretation.intent,interpretation.patch,before.side,side,turns.some(t=>Boolean(t.reply)))){
    if(interpretation.intent==='EDIT'||interpretation.intent==='PREPARE')receive({noteImportant:true,note:stale?staleNote:`${changedFields(before,analysisInput).join('；')||interpretation.message}。請重新檢查委託。`});
    return;
   }
   const safeQuestion=['PREPARE','EDIT'].includes(interpretation.intent)?`分析${side==='BUY'?'做多':side==='SELL'?'做空':''}想法的盤面支持、相反訊號與案例差異。`:question;
   await requestAnalysis(safeQuestion,side,adviceMode(question,side));
  }catch(e){receive({error:controller.signal.aborted?(controller.signal.reason==='user'?'已停止這次回覆，可以繼續提問。':'分析逾時或已取消，請重試。'):e instanceof Error?e.message:'盤面分析失敗。'});}
  finally{window.clearTimeout(timeout);if(requests.current.get(origin)===controller)requests.current.delete(origin);if(activeThread.current===origin){working.current=requests.current.has(origin);setBusy(working.current);}}
 };
 // Choosing a ticket side edits only the shared draft. Discussion remains an
 // explicit chat action; checking evaluates the actual filled order snapshot.
 const edit=(p:InputPatch)=>patch(p);
 const resetPreparation=()=>{
  cancelDraftAgent();revisionRef.current+=1;setRevision(revisionRef.current);
  const next=emptyInput();inputRef.current=next;setInput(next);sideRef.current=null;
  setChecked(null);checkedRef.current=null;setPlanNote('');setPrior(emptyPrior());setError('');setLock(false);
 };
 const cancelPreparation=async(origin:TicketOrigin)=>{
  if(checkWorking.current||lockedRef.current)return;
  checkWorking.current=true;setClearing(true);setErrorOrigin(origin);setError('');
  try{
   const previous=checkedRef.current;
   if(previous)await api(`${brokerPath}/drafts/${previous.draft.id}/cancel`,{});
   resetPreparation();
  }catch(e){setError(e instanceof Error?e.message:'取消草稿失敗，請稍後再試。');}
  finally{checkWorking.current=false;setClearing(false);}
 };
 const check=async(origin:TicketOrigin,refresh=false)=>{
  if(checkWorking.current||lockedRef.current)return;
  setErrorOrigin(origin);
  const sent=revisionRef.current,v={...inputRef.current};const missing=[...missingInput(v),...(environment==='live'&&!v.sl.trim()?['停損']:[])];if(missing.length){setInline(true);setError('請先填寫：'+missing.join('、'));return;}
  cancelDraftAgent();
  const configuredProvider=assistantSettings.status?.provider;
  const provider=assistantSettings.selection.provider??(configuredProvider==='program'||configuredProvider==='codex'||configuredProvider==='openai_compatible'?configuredProvider:'claude_code');
  const modelOptions=requestModelOptions(assistantSettings.status,{...assistantSettings.selection,provider});
  const explain=provider!=='program';
  checkWorking.current=true;setChecking(true);setError('');
  try{
   const previous=checkedRef.current;if(previous&&!refresh){await api(`${brokerPath}/drafts/${previous.draft.id}/cancel`,{});setChecked(null);checkedRef.current=null;}
   const draft=await api<CheckedOrder>(`${brokerPath}/drafts`,{...v,...riskBudgetFields(budgetRef.current),limit_price:v.order_type==='LIMIT'?v.limit_price:null,sl:v.sl.trim()||null,tp:v.tp.trim()||null,retrieval_method:'context_contract_v1',input_revision:sent,plan_note:planNote.trim()||turns.filter(t=>t.question!=='檢查目前委託').at(-1)?.question||'',conversation_id:threadId});
   if(!acceptRevision(sent,revisionRef.current)){await api(`${brokerPath}/drafts/${draft.id}/cancel`,{});setError('欄位已變更，舊檢查已取消。請用最新欄位重新檢查。');return;}
   const next={draft,revision:sent,assessment:{state:refresh?'stale':explain?'pending':'disabled'} as DraftAssessment,...(refresh&&previous?{previousDraft:previous.draft}:{})};setChecked(next);checkedRef.current=next;setReviewOrigin(origin);
   if(draft.plan_record_error)setError(draft.plan_record_error);
   if(refresh){
    // Only replace the reviewed ticket once a fresh check succeeds. Failed
    // refreshes retain inputs and the old review, with a retry action.
    if(previous)void api(`${brokerPath}/drafts/${previous.draft.id}/cancel`,{}).catch(()=>{});
    return; // Refresh is numerical revalidation, not another paid model call.
   }
   const id=++sequence.current;setTurns(t=>[...t,{id,question:'檢查目前委託',at:new Date().toISOString(),agentPending:explain,note:explain?undefined:'請在助手設定選擇 AI 助手，再重新檢查委託。'}]);
   if(explain){
    pendingAgent.current=id;
    void draftAgent.current.start(draft,modelOptions,async(path,body,signal)=>{const response=await fetch('/api'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});return readAPIResponse<MarketReply>(response);},result=>{
     if(checkedRef.current?.draft.id!==draft.id||revisionRef.current!==sent)return;
     pendingAgent.current=null;
     if(result.status==='done'&&isModelAnalysis(result.reply.provider)){
      const updated={...checkedRef.current!,assessment:{state:'ready',reply:result.reply} as DraftAssessment};checkedRef.current=updated;setChecked(updated);
      annotate(id,{agentPending:false,reply:result.reply});
     }else{
      const detail=result.status==='error'?result.message:result.reply.llm_status==='market_unavailable'?'這份草稿沒有有效行情，請更新盤面。':fallbackNotice(result.reply)??'請檢查助手連線。';
      const updated={...checkedRef.current!,assessment:{state:'error',error:detail} as DraftAssessment};checkedRef.current=updated;setChecked(updated);
      annotate(id,{agentPending:false,error:`助手未能完成這次委託分析。 ${detail} 請重新檢查委託。`});
     }
    });
   }
  }catch(e){setError(e instanceof Error?e.message:'委託檢查失敗');}finally{checkWorking.current=false;setChecking(false);}
 };
 const jumpToLatest=()=>{const host=log.current,turn=lastTurn.current;if(host&&turn){host.scrollTo({top:turnScrollTarget(host.scrollTop,host.getBoundingClientRect().top,turn.getBoundingClientRect().top)});follow.current=true;setShowLatest(false);}};
 useEffect(()=>{if(!visible||!turns.length)return;const fresh=lastSeen.current!==turns.length;lastSeen.current=turns.length;if(fresh||follow.current)jumpToLatest();else if(!busy)setShowLatest(true);},[turns.length,busy,visible]);
 const latest=[...turns].reverse().find(t=>t.reply)?.reply;
 const quoteTime=Date.parse(market?.quote.source_time_utc??'')/1000,newBar=Boolean(latest?.query_as_of_utc&&Number.isFinite(quoteTime)&&Math.floor(quoteTime/300)*300>latest.query_as_of_utc);
 const ready=Boolean(market?.environment===environment&&market.order_connection&&market.token_scope==='TRADE'&&market.quote.status==='CURRENT'&&market.account?.status==='CURRENT'&&(environment==='demo'||market.account?.currency==='USD'&&Number(market.account.equity)>0));
 const missing=[...missingInput(input),...(environment==='live'&&!input.sl.trim()?['停損']:[])];
 const orderReview=checked&&<ConversationOrderReview key={checked.draft.id} draft={checked.draft} checkedRevision={checked.revision} currentRevision={revision} environment={environment} externalBusy={clearing||checking} previousDraft={checked.previousDraft} assessment={checked.assessment} onRefresh={()=>check(reviewOrigin,true)} accountUpdated={market?.account?.status==='CURRENT'?market.account.updated_at_utc:undefined} accountLast4={market?.environment===environment?market.account?.account_last4:null} accountCurrency={market?.environment===environment?market.account?.currency:null} onCancelled={resetPreparation} onClear={()=>{cancelDraftAgent();setChecked(null);checkedRef.current=null;setPrior(emptyPrior());setLock(false);}} experiment={priorFields(prior)} onLock={setLock} onSwitchLock={setSwitchLocked} onHistory={()=>{setToolsTab('broker');setDrawer(true);setDrawerTab('records');}}/>;
 const cancelAction=(origin:TicketOrigin)=><button type="button" className="cw-cancel-preparation" disabled={checking||clearing||locked||(!checked&&!Object.values(input).some(Boolean)&&!planNote)} onClick={()=>void cancelPreparation(origin)}>{clearing?'取消中…':'取消準備中委託'}</button>;
 railRef.current=command=>{if(checkWorking.current||lockedRef.current)return;if(command==='new')openThread();else if(command==='history')historyDialog.current?.showModal();};
 const sideLabel=input.side==='BUY'?'做多':input.side==='SELL'?'做空':'尚未選方向';
 const chips=['現在該做多還是做空？','我想做多，現在有哪些支持與相反訊號？','如果做空，有類似案例嗎？','最近有哪些總經事件會影響黃金？'];
 const openHistory=()=>{setToolsTab('broker');setDrawer(true);setDrawerTab('records');};
 const openTools=(tab:'plans'|'alerts'|'broker'='plans')=>{setToolsTab(tab);setDrawer(true);setDrawerTab('records');};
 const openPlanThread=(id:string)=>{if(checkWorking.current||lockedRef.current)return;const entry=archive.items.find(e=>e.id===id);if(entry)openThread(entry);else setHistoryError('原對話已移除，交易計畫中的固定依據仍保留。');};
 useEffect(()=>{const show=(event:Event)=>{const info=(event as CustomEvent).detail;openTools(info?.tab==='alerts'?'alerts':'plans');if(info?.conversationId)openPlanThread(info.conversationId);};window.addEventListener('gd:trading-tools',show);return()=>window.removeEventListener('gd:trading-tools',show);},[archive.items,threadId,turns,planNote]);
 const turnActions=useRef<TurnActions>({chart:showChart,apply:()=>{}});
 turnActions.current={chart:showChart,apply:t=>{patch(t.proposal!);setInline(true);setDrawer(true);setDrawerTab('order');annotate(t.id,{proposal:undefined,noteImportant:true,note:'已套用到準備中委託。'});}};
 const prepareTicket=()=>{setDrawer(true);setDrawerTab('order');requestAnimationFrame(()=>document.querySelector<HTMLButtonElement>('#ag-order-panel button')?.focus());};
 return <main id={visible?'market-workspace':undefined} className={`conversation-workspace ag-desk ${drawer?'ag-with-drawer':''} ${chatHeight!==null?'ag-sized':''}`} hidden={!visible} tabIndex={-1} aria-label="聊天交易工作台">
  <div className="ag-main">
   <AgentTopbar market={market} light={light} onTheme={()=>onToggleTheme?.()} drawerOpen={drawer} onDrawer={()=>setDrawer(v=>!v)} environment={environment} onEnvironment={checking||clearing||switchLocked?undefined:onEnvironment}/>
   <div className="ag-body" ref={grid} style={drawer&&chatShare!==null?{gridTemplateColumns:`minmax(0,${chatShare}fr) minmax(300px,${100-chatShare}fr)`}:undefined}>
    <section className="ag-center" aria-label="交易對話">
     <div className="ag-agent-head"><AgentOrb busy={busy||checking}/><div className="ag-agent-id"><strong>Gold Desk Agent</strong><small>{busy?'正在整理盤面與案例':checking?'正在核對委託':'交易對話'}</small></div>
      <div className="ag-head-tools"><AssistantSettings settings={assistantSettings} busy={checking||locked} open={settingsOpen} onOpen={setSettingsOpen}/><button type="button" className="ag-ghost" onClick={()=>openTools('plans')}>計畫</button><button type="button" className="ag-ghost" onClick={()=>openTools('alerts')}>提醒</button><button type="button" className="ag-ghost" disabled={busy} onClick={()=>void send('更新目前盤面與案例')}>{newBar?'有新收盤 · 更新':'更新盤面'}</button></div>
     </div>
     <div id="conversation-log" className="ag-log" ref={log} style={chatHeight===null?undefined:{height:chatHeight}} role="log" aria-label="聊天紀錄" aria-live="polite" aria-relevant="additions text" tabIndex={0} onScroll={()=>{const el=log.current;if(el){follow.current=nearChatBottom(el.scrollHeight,el.clientHeight,el.scrollTop);setShowLatest(!follow.current&&Boolean(lastTurn.current&&lastTurn.current.getBoundingClientRect().top>el.getBoundingClientRect().top+32));}}}>
      {!turns.length&&<div className="ag-welcome"><AgentOrb busy={false} size={72}/><h2>今天想怎麼交易黃金？</h2><p>聊盤面、找案例，或準備一筆待確認委託。</p><div className="ag-starters">
       <button type="button" onClick={()=>void send('黃金交易新手要先了解什麼？')}><strong>新手教學</strong><span>黃金交易新手要先了解什麼？</span></button>
       <button type="button" onClick={()=>void send('目前黃金盤面有哪些偏多與偏空訊號？')}><strong>看多空訊號</strong><span>目前黃金盤面有哪些偏多與偏空訊號？</span></button>
       <button type="button" aria-expanded={chooseCaseSide} onClick={()=>setChooseCaseSide(v=>!v)}><strong>找相似案例</strong><span>先選要比較做多還是做空</span></button>
       <button type="button" onClick={prepareTicket}><strong>準備一筆委託</strong><span>在右側填寫方向、單型與手數</span></button>
      </div>{chooseCaseSide&&<div className="ag-case-direction" role="group" aria-label="選擇案例比較方向"><p>只用於查案例，不更改委託草稿。</p>{(['BUY','SELL'] as const).map(side=><button type="button" key={side} onClick={()=>{setChooseCaseSide(false);void send(side==='BUY'?'如果做多，有類似案例嗎？':'如果做空，有類似案例嗎？',side);}}>{side==='BUY'?'比較做多案例':'比較做空案例'}</button>)}</div>}</div>}
      {turns.map((t,i)=><div key={t.id} ref={i===turns.length-1?lastTurn:undefined} className="ag-turn"><TurnContent turn={t} light={light} revision={revision} locked={locked} actions={turnActions} market={t.action?market:null} environment={environment}/></div>)}
      {busy&&<div className="ag-thinking" role="status"><AgentOrb busy size={28}/><p>正在整理這次盤面、案例與回覆…</p><button type="button" onClick={()=>requests.current.get(threadId)?.abort('user')}>停止回覆</button></div>}
      {chart&&<div className="ag-chart-evidence"><ConversationCharts key={chart.id+chart.mode+chart.period+JSON.stringify(chart.selection)} selection={chart.selection} initialPeriod={chart.period} analysisRef={chart.analysis_ref} reference={input} onViewChange={view=>{if(currentChart.current)rememberChart({...currentChart.current,...view},false);}} snapshotId={chart.id} mode={chart.mode} light={light} onClose={()=>{rememberChart(null);chartTrigger.current?.focus();}}/></div>}
     </div>
     {showLatest&&<button type="button" className="ag-latest" onClick={jumpToLatest}>回到最新對話 ↓</button>}
     <div className="ag-size-row"><ConversationResize axis="height" value={chatHeight} target={log} onChange={setChatHeight}/><button type="button" onClick={()=>{setChatHeight(null);setChatShare(null);}}>還原大小</button></div>
     <div className="ag-dock"><details className="cw-inline" open={inline||(reviewOrigin==='inline'&&Boolean(checked))} onToggle={e=>setInline(e.currentTarget.open)}><summary><strong>準備中委託</strong>{sideLabel} · {input.lot?input.lot+' 手':'手數未填'} · {input.order_type==='LIMIT'?'限價 '+(input.limit_price||'未填'):input.order_type==='MARKET'?'市價':'單型未選'}<small>編輯委託</small></summary><div className="ag-inline-ticket"><SharedTicket environment={environment} preview={ticketPreview} id="chat-ticket" value={input} onPatch={edit} disabled={locked||checking||clearing} riskBudget={riskBudget} onRiskBudgetChange={changeRiskBudget}/><TicketCheckAction environment={environment} id="chat-ticket-check" ready={ready} checking={checking||clearing} locked={locked} missing={missing} error={errorOrigin==='inline'?error:undefined} onCheck={()=>void check('inline')}/>{cancelAction('inline')}{reviewOrigin==='inline'&&orderReview}</div></details>
      <div className="ag-chips">{chips.map(q=><button type="button" key={q} disabled={busy} onClick={()=>void send(q)}>{q}</button>)}</div>
      <form className="ag-composer" onSubmit={(e:FormEvent)=>{e.preventDefault();void send(text);}}><label className="sr-only" htmlFor="conversation-message">輸入交易想法或委託條件</label><textarea id="conversation-message" rows={1} maxLength={1500} value={text} onChange={e=>setText(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send(text);}}} placeholder="和 Agent 說你的想法，例如「買進 0.02 手，停損 4020」"/><button className="ag-send" aria-label="送出對話" disabled={busy||!text.trim()}><DeskIcon name="arrow"/></button></form>
      {(historyError||archive.error)&&<p className="ag-error" role="alert">{historyError||archive.error}</p>}
     </div>
    </section>
    <AgentDrawer resizer={<ConversationResize axis="width" value={chatShare} target={grid} onChange={setChatShare}/>} open={drawer&&visible} tab={drawerTab} onTab={tab=>{if(tab==='records')setToolsTab('plans');setDrawerTab(tab);}} onClose={()=>setDrawer(false)} light={light} market={market} environment={environment}
     draft={{...input,entry_price:input.order_type==='LIMIT'?input.limit_price:input.side==='BUY'?market?.quote.ask:market?.quote.bid,digits:market?.symbol?.digits??2,disabled:locked||market?.quote.status!=='CURRENT'||(market?.quote.age_seconds??Infinity)>5,onPatch:edit}}
     tools={<TradingToolsPanel environment={environment} active={drawer&&visible&&drawerTab==='records'} initialTab={toolsTab} market={market} conversationId={threadId} light={light} onOpenThread={openPlanThread}/>}
     order={<><h2 className="ag-ticket-title">準備中委託 <small>cTrader {environment.toUpperCase()}</small></h2>{environment==='live'&&<p className="ag-live-warning" role="status">LIVE 為真實資金；新單必填停損。帳戶淨值 {market?.account?.equity??(market?.account?.status==='CURRENT'?'更新中':'未取得')} {market?.account?.currency??''}、槓桿 {market?.account?.account_leverage?`1:${market.account.account_leverage}`:'未確認'}；目前需有正數 USD 淨值、交易權限與本機風險上限才能核對。最後仍由你手動確認。</p>}<SharedTicket environment={environment} preview={ticketPreview} id="side-ticket" value={input} onPatch={edit} disabled={locked||checking||clearing} riskBudget={riskBudget} onRiskBudgetChange={changeRiskBudget}/><details className="ticket-plan-note"><summary>這筆交易的理由</summary><textarea aria-label="交易計畫理由" rows={2} maxLength={2000} value={planNote} disabled={locked||checking||clearing} onChange={e=>setPlanNote(e.target.value)} placeholder="選填；空白時保存最近一次討論問題"/><small>檢查委託時保存當時草稿與分析{environment==='live'?'，只存入 LIVE 帳戶的計畫':''}。</small></details><Rq3Prior id="side-rq3" value={prior} onChange={setPrior} disabled={locked||checking||clearing}/><TicketCheckAction environment={environment} id="side-ticket-check" ready={ready} checking={checking||clearing} locked={locked} missing={missing} error={errorOrigin==='side'?error:undefined} onCheck={()=>void check('side')}/>{cancelAction('side')}{reviewOrigin==='side'&&orderReview}<p className="fine">先檢查，再核對本筆委託與風險。</p></>}/>
   </div>
  </div>
  <dialog ref={historyDialog} className="ag-history-dialog" aria-labelledby="ag-history-heading"><header><h2 id="ag-history-heading">對話紀錄</h2><button type="button" aria-label="關閉對話紀錄" onClick={()=>historyDialog.current?.close()}>×</button></header><div className="pd-history">{archive.items.length?archive.items.map(entry=><div className="pd-history-entry" key={entry.id}><button className="pd-history-open" type="button" disabled={checking||locked} aria-pressed={entry.id===threadId} onClick={()=>{openThread(entry);historyDialog.current?.close();}}>{entry.title}<small>{new Date(entry.updatedAt).toLocaleString('zh-TW')}</small></button><ConversationHistoryActions entry={entry} busy={checking||locked} onRename={(id,title)=>setArchive(v=>({...v,items:renameConversation(v.items,id,title)}))} onDelete={removeThread}/></div>):<p className="ag-empty">完成對話後會保存在這裡。</p>}</div><ConversationHelp/></dialog>
 </main>;
}
