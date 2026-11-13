import type {DemoMarket} from './demoMarket';

// 2026-11-12: a chat sentence such as 「平倉空單」 becomes a card. The backend only
// parses the words; the targets come from this account snapshot, and every
// draft is still re-checked by the broker endpoints when the user confirms.
export type AccountAction={kind:'CLOSE'|'CANCEL'|'PROTECT';side:'BUY'|'SELL'|null;price:string|null;all:boolean;partial:boolean;pct?:string|null;sl?:string;tp?:string};
// pct: 減碼 share (string percent) the card starts with; the user can change it before checking.
// leg: a 分批停利 (TP, limit) or 分批停損 (SL, stop) closing order for part of the position.
export type ActionTarget={key:string;kind:AccountAction['kind'];positionId?:string;orderId?:string;label:string;lot?:string|null;pct?:string;sl?:string;tp?:string;leg?:'TP'|'SL';legPrice?:string};
type Account=NonNullable<DemoMarket['account']>;

const sideLabel=(side:string)=>side==='BUY'?'多單':'空單';
const samePrice=(a:string|null|undefined,b:string)=>a!==null&&a!==undefined&&Number(a)===Number(b);

export function positionLabel(p:Account['positions'][number]):string{
 const pnl=p.net_pnl===null||p.net_pnl===undefined?'浮動盈虧資料不足':`浮動 ${p.net_pnl} USD`;
 return `${sideLabel(p.side)} ${p.lot??p.volume_units+' 單位'} 手 · 進場 ${p.entry??'未知'} · ${pnl} · 停損 ${p.sl??'未設定'}`;
}

export function orderLabel(o:Account['pending_orders'][number]):string{
 const type=o.order_type==='STOP'?'停止單':o.order_type==='LIMIT'?'限價':'掛單';
 return `${o.side==='BUY'?'做多':'做空'}${type} ${o.lot??o.volume_units+' 單位'} 手 @ ${o.limit_price??o.stop_price??'未知'}${o.intent==='CLOSE'?'（限價平倉單）':''}`;
}

export function resolveAction(action:AccountAction,account:DemoMarket['account']|null|undefined):{targets:ActionTarget[];note:string|null}{
 if(!account)return {targets:[],note:'帳戶資料尚未就緒，暫時無法比對持倉或掛單。'};
 if(action.kind==='CANCEL'){
  const orders=account.pending_orders.filter(o=>(!action.side||o.side===action.side)&&(!action.price||samePrice(o.limit_price,action.price)||samePrice(o.stop_price,action.price)));
  return {targets:orders.map(o=>({key:'o'+o.id,kind:'CANCEL',orderId:o.id,label:orderLabel(o)})),
   note:orders.length?(orders.length>1&&!action.all?'有多筆符合，請逐筆選擇要取消的掛單。':null):'目前沒有符合的掛單。'};
 }
 const positions=account.positions.filter(p=>!action.side||p.side===action.side);
 const reducing=action.kind==='CLOSE'&&action.partial,legs=action.kind==='PROTECT'&&action.partial;
 const targets:ActionTarget[]=positions.flatMap((p):ActionTarget[]=>legs?
  ([['TP',action.tp],['SL',action.sl]] as const).filter(([,price])=>Boolean(price)).map(([leg,price])=>({key:'p'+p.id+leg,kind:action.kind,positionId:p.id,
   label:positionLabel(p),lot:p.lot??null,leg,legPrice:price!,pct:action.pct??'50'})):
  [{key:'p'+p.id,kind:action.kind,positionId:p.id,label:positionLabel(p),lot:p.lot??null,
   ...(action.kind==='CLOSE'?{pct:reducing?action.pct??'50':action.pct??'100'}:{}),
   ...(action.kind==='PROTECT'?{sl:action.sl,tp:action.tp}:{})}]);
 const notes=[!positions.length?`目前沒有${action.side?sideLabel(action.side):''}持倉。`:null,
  reducing&&positions.length&&!action.pct?'你沒說減多少，先帶入 50%，可在下方改。':null,
  positions.length>1&&!action.all?'有多筆符合，請逐筆選擇。':null].filter(Boolean);
 return {targets,note:notes.length?notes.join(''):null};
}

export const actionVerb:Record<AccountAction['kind'],string>={CLOSE:'平倉',CANCEL:'取消掛單',PROTECT:'修改停損停利'};
