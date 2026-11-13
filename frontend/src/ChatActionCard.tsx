import {useEffect,useRef,useState} from 'react';
import {api,key} from './api';
import type {DemoMarket} from './demoMarket';
import {brokerCloseReady,confirmBrokerClose,CloseConfirmError} from './BrokerClosePanel';
import {resolveAction,actionVerb,type AccountAction,type ActionTarget} from './accountActions';

// A card the chat produces for 「平倉空單」「撤掉3890的掛單」「停損移到3940」.
// The model never presses anything: the user's click creates the draft and a
// second click confirms it through the same broker endpoints as the panels.
type Draft={id:string;revision:number;explanation:string;sl?:string|null;tp?:string|null};
type Result={status:string;status_observed_at_utc?:string;message?:string};
const unresolved=(status:string)=>['UNKNOWN','ACCEPTED','PARTIALLY_FILLED'].includes(status);
const STATUS:Record<string,string>={FILLED:'已成交',ACCEPTED:'券商已接受，等待成交',PARTIALLY_FILLED:'部分成交',APPLIED:'已更新',
 CANCELLED:'已取消',REJECTED:'未通過檢查或券商拒絕',UNKNOWN:'結果待核對，請勿重送',EXPIRED:'草稿已過期，請重新檢查'};

export function ordersReady(market:DemoMarket|null):boolean{
 const age=market?.quote.age_seconds;
 return Boolean(market&&['demo','live'].includes(market.environment)&&market.order_connection&&market.token_scope==='TRADE'&&
  market.quote.status==='CURRENT'&&market.account?.status==='CURRENT'&&typeof age==='number'&&Number.isFinite(age)&&age>=0&&age<=5);
}

function ActionRow({target,market,environment}:{target:ActionTarget;market:DemoMarket|null;environment:'demo'|'live'}){
 const [draft,setDraft]=useState<Draft|null>(null),[result,setResult]=useState<Result|null>(null);
 const [busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const working=useRef(false),confirmKey=useRef('');
 const path=environment==='live'?'/live':'/broker',verb=actionVerb[target.kind];
 const ready=target.positionId?brokerCloseReady(market,target.positionId):
  ordersReady(market)&&Boolean(market?.account?.pending_orders.some(o=>o.id===target.orderId));
 useEffect(()=>{
  if(!draft||!result||!unresolved(result.status))return;
  let active=true;
  const timer=window.setInterval(()=>{void api<Result>(`${path}/drafts/${draft.id}/status`).then(r=>{if(active)setResult(r);}).catch(()=>{});},2500);
  return()=>{active=false;window.clearInterval(timer);};
 },[draft?.id,result?.status]);
 const review=async()=>{
  if(working.current||!ready)return;working.current=true;setBusy(true);setMessage('');
  try{
   const levels={...(target.sl?{sl:target.sl}:{}),...(target.tp?{tp:target.tp}:{})};
   const next=target.kind==='CLOSE'?await api<Draft>(`${path}/positions/${encodeURIComponent(target.positionId!)}/close-draft`,{order_type:'MARKET',limit_price:null}):
    target.kind==='CANCEL'?await api<Draft>(`${path}/pending/${encodeURIComponent(target.orderId!)}/cancel-draft`,{}):
    await api<Draft>(`${path}/positions/${encodeURIComponent(target.positionId!)}/protection-draft`,levels);
   setDraft(next);confirmKey.current=key();
  }catch(e){setMessage(e instanceof Error?e.message:'無法建立草稿');}
  finally{working.current=false;setBusy(false);}
 };
 const drop=async()=>{
  if(working.current||!draft||result)return;working.current=true;setBusy(true);
  try{await api(`${path}/drafts/${draft.id}/cancel`,{});setDraft(null);}
  catch{setMessage('取消草稿失敗，請稍後重試');}
  finally{working.current=false;setBusy(false);}
 };
 const confirm=async()=>{
  if(!draft||working.current||result)return;working.current=true;setBusy(true);setResult({status:'UNKNOWN'});
  try{setResult(await confirmBrokerClose(draft.id,draft.revision,confirmKey.current,environment));}
  catch(e){if(e instanceof CloseConfirmError&&e.safeRejected)setResult({status:'REJECTED'});setMessage(e instanceof Error?e.message:'回報待核對，勿重送');}
  finally{working.current=false;setBusy(false);}
 };
 return <li className="ag-action-row">
  <p>{target.label}{target.kind==='PROTECT'&&<> → 停損 {target.sl??'不變'} · 停利 {target.tp??'不變'}</>}</p>
  {!draft&&!result&&<button type="button" disabled={!ready||busy} onClick={()=>void review()}>檢查{verb}</button>}
  {!ready&&!draft&&!result&&<small>券商連線、交易權限或報價未就緒，暫時不能建立草稿。</small>}
  {draft&&!result&&<>
   <p className="fine">{draft.explanation}</p>
   <div className="ag-action-buttons">
    <button type="button" className="ag-action-confirm" disabled={busy} onClick={()=>void confirm()}>確認{verb}{environment==='live'?'（真實資金）':''}</button>
    <button type="button" disabled={busy} onClick={()=>void drop()}>先不要</button>
   </div></>}
  {result&&<small role="status">{STATUS[result.status]??result.status}{result.message?`：${result.message}`:''}</small>}
  {message&&<small role="alert">{message}</small>}
 </li>;
}

export default function ChatActionCard({action,market,environment}:{action:AccountAction;market:DemoMarket|null;environment:'demo'|'live'}){
 // Targets are frozen when the card appears, so a closed position does not
 // vanish from the card while its receipt is still being shown.
 const [resolved]=useState(()=>resolveAction(action,market?.account));
 return <section className="ag-action-card" aria-label={`${actionVerb[action.kind]}確認卡`}>
  <header><strong>{actionVerb[action.kind]}</strong><span className={environment==='live'?'ag-env ag-env-live':'ag-env'}>{environment==='live'?'LIVE 真實資金':'DEMO 模擬'}</span></header>
  {resolved.note&&<p>{resolved.note}</p>}
  {resolved.targets.length>0&&<ul>{resolved.targets.map(t=><ActionRow key={t.key} target={t} market={market} environment={environment}/>)}</ul>}
  <p className="fine">先按「檢查」建立草稿，再按「確認」才會送到券商；送出時後端會重新核對帳戶、報價與規則。</p>
 </section>;
}
