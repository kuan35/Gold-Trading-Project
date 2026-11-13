import {useEffect,useRef,useState} from 'react';
import {api,key} from './api';
import type {DemoMarket} from './demoMarket';
import {brokerCloseReady,confirmBrokerClose,CloseConfirmError} from './BrokerClosePanel';
import ClosePercent from './ClosePercent';
import CloseLegList from './CloseLegList';
import {confirmLeg,draftLeg,dropLegDraft,legKindLabel,legRequest,type LegDraft,type LegKind} from './closeLegs';
type Choice='KEEP'|'SET'|'CLEAR';
type Mode='WHOLE'|'LEG';
export function protectionChanges(sl:Choice,slValue:string,tp:Choice,tpValue:string){
 const changes:Record<string,string|null>={};
 for(const [field,choice,value] of [['sl',sl,slValue],['tp',tp,tpValue]]){
  if(choice==='CLEAR')changes[field]=null;
  if(choice==='SET'){if(!value.trim())throw new Error('請填寫指定價格');changes[field]=value.trim();}
 }
 if(!Object.keys(changes).length)throw new Error('請選擇要變更的停損或停利');
 return changes;
}
type Draft={id:string;revision:number;position_id:string;sl:string|null;tp:string|null;order_id?:string;explanation:string};
type Result={status:string;status_observed_at_utc?:string};
const LABELS:Record<string,string>={CANCELLED:'券商已取消掛單',REJECTED:'未通過或券商拒絕',UNKNOWN:'結果待核對，勿重送'};
export default function BrokerPositionActions({market,positionId,orderId}:{market:DemoMarket|null;positionId:string;orderId?:string}){
 const [open,setOpen]=useState(false),[draft,setDraft]=useState<Draft|null>(null),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 const [sl,setSl]=useState<Choice>('KEEP'),[tp,setTp]=useState<Choice>('KEEP'),[sv,setSv]=useState(''),[tv,setTv]=useState('');
 // 分批 = 到價自動減碼: a local condition per share of the position (closeLegs.ts).
 const [mode,setMode]=useState<Mode>('WHOLE'),[legKind,setLegKind]=useState<LegKind>('TP'),[legPrice,setLegPrice]=useState(''),[legPct,setLegPct]=useState('50');
 const [legDraft,setLegDraft]=useState<LegDraft|null>(null),[legNotice,setLegNotice]=useState(''),[legRefresh,setLegRefresh]=useState(0);
 const [result,setResult]=useState<Result|null>(null);
 const dialog=useRef<HTMLDialogElement>(null),working=useRef(false),confirmKey=useRef('');
 const environment=market?.environment==='live'?'live':'demo',brokerPath=environment==='live'?'/live':'/broker';
 const ready=brokerCloseReady(market,positionId),position=market?.account?.positions.find(p=>p.id===positionId);
 const locked=Boolean(result&&(['UNKNOWN','ACCEPTED','PARTIALLY_FILLED'].includes(result.status)||result.status==='APPLIED'&&!(Date.parse(market?.account?.updated_at_utc??'')>Date.parse(result.status_observed_at_utc??''))));
 useEffect(()=>{if(open)dialog.current?.showModal();else dialog.current?.close();},[open]);
 useEffect(()=>{if(!draft||!result||!['UNKNOWN','ACCEPTED','PARTIALLY_FILLED'].includes(result.status))return;
  let active=true;const timer=window.setInterval(()=>{void api<Result>(`${brokerPath}/drafts/${draft.id}/status`).then(r=>{if(active)setResult(r);}).catch(()=>{});},2500);
  return()=>{active=false;clearInterval(timer);};
 },[draft?.id,result?.status]);
 const legMode=!orderId&&mode==='LEG';
 const review=async()=>{if(working.current||locked)return;working.current=true;setBusy(true);setMessage('');
  try{
   if(legMode){setLegDraft(await draftLeg(environment,positionId,legRequest(legKind,legPrice,legPct)));confirmKey.current=key();return;}
   const endpoint=orderId?`${brokerPath}/pending/${encodeURIComponent(orderId)}/cancel-draft`:`${brokerPath}/positions/${encodeURIComponent(positionId)}/protection-draft`;
   const next=await api<Draft>(endpoint,orderId?{}:protectionChanges(sl,sv,tp,tv));setDraft(next);confirmKey.current=key();
  }catch(e){setMessage(e instanceof Error?e.message:'無法建立草稿');}finally{working.current=false;setBusy(false);}
 };
 const cancel=async()=>{if(working.current)return;working.current=true;setBusy(true);
  try{
   if(legDraft){await dropLegDraft(environment,legDraft);setLegDraft(null);}
   if(draft&&!result)await api(`${brokerPath}/drafts/${draft.id}/cancel`,{});setOpen(false);
   // Closing a dialog must not discard an unresolved submitted operation: keep
   // polling its receipt and keep resubmission disabled.
   if(!result)setDraft(null);
  }catch{setMessage('取消草稿失敗，請稍後重試');}
  finally{working.current=false;setBusy(false);}
 };
 const confirm=async()=>{
  if(working.current)return;
  if(legDraft){working.current=true;setBusy(true);setMessage('');
   try{const leg=await confirmLeg(environment,legDraft,confirmKey.current);setLegNotice(`已設定${legKindLabel(leg.kind)} ${leg.trigger_price}，平 ${leg.lot} 手`);setLegDraft(null);setLegRefresh(n=>n+1);setOpen(false);}
   catch(e){setMessage(e instanceof Error?e.message:'條件未設定，請重新檢查');}
   finally{working.current=false;setBusy(false);}
   return;
  }
  if(!draft||locked)return;working.current=true;setBusy(true);setResult({status:'UNKNOWN'});
  try{setResult(await confirmBrokerClose(draft.id,draft.revision,confirmKey.current,environment));setOpen(false);}
  catch(e){if(e instanceof CloseConfirmError&&e.safeRejected)setResult({status:'REJECTED'});setMessage(e instanceof Error?e.message:'回報待核對，勿重送');}
  finally{working.current=false;setBusy(false);}
 };
 const advanced=position?.trailing_stop_loss||position?.guaranteed_stop_loss;
 const reviewing=Boolean(draft||legDraft);
 return <span className="broker-position-actions"><button disabled={!ready||busy||locked||!!advanced} onClick={()=>{setSl('KEEP');setTp('KEEP');setSv(position?.sl??'');setTv(position?.tp??'');setMode('WHOLE');setLegKind('TP');setLegPrice('');setLegPct('50');setLegDraft(null);setLegNotice('');setDraft(null);setResult(null);setMessage('');setOpen(true);}}>{orderId?'取消限價平倉':'修改停損／停利'}</button>
  {advanced&&<small>移動／保證停損請至 cTrader 管理</small>}
  {result&&<small role="status">{result.status==='APPLIED'?(locked?'停損／停利已更新，等待帳戶同步':'停損／停利已更新'):LABELS[result.status]??'等待券商回報'}</small>}
  {legNotice&&<small role="status">{legNotice}</small>}
  <dialog ref={dialog} className="review-dialog" onCancel={e=>{e.preventDefault();void cancel();}} aria-label={orderId?'取消限價平倉':'修改停損停利'}><div className="dialog-heading"><h2>{orderId?'取消限價平倉':'修改停損／停利'}</h2></div>
   <div className="dialog-body"><p>原部位 {positionId}{position?.lot?` · 持有 ${position.lot} 手`:''}{orderId?` · 掛單 ${orderId}`:''}</p>
   {!reviewing&&!orderId&&<div className="protection-mode" role="group" aria-label="設定方式">
    <button type="button" aria-pressed={mode==='WHOLE'} onClick={()=>setMode('WHOLE')}>整筆（cTrader 停損停利）</button>
    <button type="button" aria-pressed={mode==='LEG'} onClick={()=>setMode('LEG')}>分批（到價自動減碼）</button>
   </div>}
   {!reviewing&&!orderId&&mode==='WHOLE'&&<>{([['sl','停損',sl,setSl,sv,setSv],['tp','停利',tp,setTp,tv,setTv]] as const).map(([field,label,choice,setChoice,value,setValue])=><label key={field}>{label}（目前 {position?.[field]??'未設定'}）<select aria-label={`${label}修改方式`} value={choice} onChange={e=>setChoice(e.target.value as Choice)}><option value="KEEP">保留原設定</option><option value="SET">新增／改為指定價</option><option value="CLEAR">移除</option></select>{choice==='SET'&&<input inputMode="decimal" value={value} onChange={e=>setValue(e.target.value)} aria-label={`${label}指定價`}/>}</label>)}
    <p className="fine">整筆停損停利掛在 cTrader，管這個部位剩下的全部手數；電腦關機也有效。</p></>}
   {!reviewing&&legMode&&<>
    <label>類型<select aria-label="分批類型" value={legKind} onChange={e=>setLegKind(e.target.value as LegKind)}><option value="TP">停利：價格到了先平一部分</option><option value="SL">停損：價格反向到了先平一部分</option></select></label>
    <label>{legKind==='TP'?'停利價':'停損觸發價'}<input inputMode="decimal" value={legPrice} onChange={e=>setLegPrice(e.target.value)} aria-label={`${legKindLabel(legKind)}價格`}/></label>
    <ClosePercent value={legPct} positionLot={position?.lot} disabled={busy} onChange={setLegPct}/>
    <p className="fine">Gold Desk 盯券商報價，到價時自動送市價減碼（每個條件只送一次）。只在本機後端開著時有效，可能有滑價；同一部位所有條件合計不能超過持有手數。</p>
    <CloseLegList environment={environment} positionId={positionId} refreshKey={legRefresh} compact/></>}
   {legDraft&&<p>{legDraft.explanation}</p>}
   {draft&&<><p>{draft.explanation}</p>{!orderId&&<p>確認後：停損 {draft.sl??'移除／未設定'} · 停利 {draft.tp??'移除／未設定'}</p>}</>}
   {message&&<p role="alert">{message}</p>}</div><div className="dialog-actions"><button disabled={busy} onClick={()=>void cancel()}>關閉</button>{!reviewing?<button disabled={busy||!ready||locked} onClick={()=>void review()}>{legMode?`檢查${legKindLabel(legKind)}`:'檢查變更'}</button>:<button className="primary" disabled={busy||!ready||locked} onClick={()=>void confirm()}>{legDraft?`確認設定${legKindLabel(legDraft.kind)}${environment==='live'?'（真實資金）':''}`:orderId?'確認取消掛單':'確認修改停損／停利'}</button>}</div></dialog>
 </span>;
}
