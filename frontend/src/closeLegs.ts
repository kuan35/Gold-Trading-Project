import Decimal from 'decimal.js';
import {api,key} from './api';
import {closePctField,validClosePct} from './ClosePercent';

// 到價自動減碼 (2026-11-13): the broker treats position-tied limit/stop orders as
// new opening orders, so price-based closes are local conditions. The user
// reviews and confirms each one; the backend sends the market close when the
// price is reached, at most once.
export type LegKind='TP'|'SL';
export type CloseLeg={id:string;position_id:string;position_side:'BUY'|'SELL';kind:LegKind;trigger_price:string;lot:string;pct:string;
 status:'ACTIVE'|'SENDING'|'SENT'|'DONE'|'FAILED'|'CANCELLED'|'VOIDED'|'UNKNOWN';note:string|null;created_at_utc:string;updated_at_utc:string;
 receipt:{status?:string;execution_price?:string|null;error_code?:string|null}|null};
export type LegDraft={id:string;revision:number;kind:LegKind;position_id:string;trigger_price:string;lot:string;pct:string;explanation:string};
export type Environment='demo'|'live';

export const legPath=(environment:Environment)=>environment==='live'?'/live':'/broker';
export const legKindLabel=(kind:LegKind)=>kind==='TP'?'到價停利':'到價停損';
export const LEG_STATUS:Record<CloseLeg['status'],string>={ACTIVE:'等待到價',SENDING:'送出中',SENT:'已送出，等待券商回報',DONE:'已成交',
 FAILED:'券商拒絕',CANCELLED:'已取消',VOIDED:'已作廢',UNKNOWN:'結果待核對，勿重送'};
export const legOpen=(leg:CloseLeg)=>['ACTIVE','SENDING','SENT'].includes(leg.status);
export const legLine=(leg:CloseLeg)=>`${legKindLabel(leg.kind)} ${leg.trigger_price} · 平 ${leg.lot} 手（約 ${new Decimal(leg.pct).toDecimalPlaces(0).toFixed()}%）`;

export function legRequest(kind:LegKind,price:string,pct:string){
 if(!price.trim())throw new Error('請填寫觸發價格');
 if(!validClosePct(pct))throw new Error('請輸入 1 到 100 之間的比例');
 return {kind,trigger_price:price.trim(),...closePctField(pct)};
}

// A price on the profit side of the closing quote is a take-profit, the other side a stop.
export function legKindFor(side:'BUY'|'SELL',price:string,bid:string|null|undefined,ask:string|null|undefined):LegKind|null{
 try{
  const value=new Decimal(price.trim()),close=new Decimal((side==='BUY'?bid:ask)??'');
  if(!value.isFinite()||!close.isFinite()||value.eq(close))return null;
  return (side==='BUY')===value.gt(close)?'TP':'SL';
 }catch{return null;}
}

export const draftLeg=(environment:Environment,positionId:string,body:ReturnType<typeof legRequest>)=>
 api<LegDraft>(`${legPath(environment)}/positions/${encodeURIComponent(positionId)}/leg-draft`,body);
export const confirmLeg=(environment:Environment,draft:LegDraft,idempotencyKey:string=key())=>
 api<CloseLeg>(`${legPath(environment)}/legs/drafts/${encodeURIComponent(draft.id)}/confirm`,{revision:draft.revision,idempotency_key:idempotencyKey});
export const dropLegDraft=(environment:Environment,draft:LegDraft)=>api(`${legPath(environment)}/legs/drafts/${encodeURIComponent(draft.id)}/cancel`,{});
export const listLegs=(environment:Environment)=>api<{items:CloseLeg[]}>(`${legPath(environment)}/legs`);
export const cancelLeg=(environment:Environment,id:string)=>api<CloseLeg>(`${legPath(environment)}/legs/${encodeURIComponent(id)}/cancel`,{});
