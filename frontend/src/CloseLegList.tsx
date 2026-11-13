import {useEffect,useState} from 'react';
import {cancelLeg,LEG_STATUS,legLine,legOpen,listLegs,type CloseLeg,type Environment} from './closeLegs';

// Active and recent 到價自動減碼 conditions; cancelling one is local and sends nothing.
export function LegRows({legs,onCancel,busy}:{legs:CloseLeg[];onCancel?:(id:string)=>void;busy?:string}){
 return <ul className="close-leg-list">{legs.map(leg=><li key={leg.id}>
  <span>{legLine(leg)}</span>
  <small className={leg.status==='FAILED'||leg.status==='UNKNOWN'?'negative':undefined}>{LEG_STATUS[leg.status]??leg.status}
   {leg.receipt?.execution_price?` · 成交價 ${leg.receipt.execution_price}`:''}{leg.note&&!['ACTIVE','DONE','CANCELLED'].includes(leg.status)?` · ${leg.note}`:''}</small>
  {leg.status==='ACTIVE'&&onCancel&&<button type="button" disabled={busy===leg.id} onClick={()=>onCancel(leg.id)}>取消條件</button>}
 </li>)}</ul>;
}

export default function CloseLegList({environment,positionId,refreshKey=0,compact=false}:{environment:Environment;positionId?:string;refreshKey?:number;compact?:boolean}){
 const [legs,setLegs]=useState<CloseLeg[]>([]),[busy,setBusy]=useState(''),[error,setError]=useState('');
 useEffect(()=>{
  let active=true;
  const load=()=>listLegs(environment).then(r=>{if(active){setLegs(r.items);setError('');}}).catch(()=>{if(active)setError('條件清單暫時讀不到');});
  void load();const timer=window.setInterval(load,4000);
  return()=>{active=false;window.clearInterval(timer);};
 },[environment,refreshKey]);
 const shown=legs.filter(leg=>(!positionId||leg.position_id===positionId)&&(compact?legOpen(leg):true)).slice(0,compact?6:12);
 const cancel=async(id:string)=>{setBusy(id);setError('');
  try{const next=await cancelLeg(environment,id);setLegs(rows=>rows.map(row=>row.id===id?next:row));}
  catch(e){setError(e instanceof Error?e.message:'無法取消條件');}finally{setBusy('');}
 };
 if(!shown.length&&!error)return null;
 return <section className="close-legs" aria-label="到價自動減碼">
  <strong>到價自動減碼{positionId?'（這個部位）':''}</strong>
  <LegRows legs={shown} onCancel={id=>void cancel(id)} busy={busy}/>
  <small>只在本機後端開著時有效；到價後以市價平倉，可能有滑價。cTrader 上的整筆停損停利不受影響。</small>
  {error&&<small role="alert">{error}</small>}
 </section>;
}
