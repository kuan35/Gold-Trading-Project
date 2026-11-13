import type {DemoMarket} from './demoMarket';

// 2026-11-12: a chat sentence such as 「平倉空單」 becomes a card. The backend only
// parses the words; the targets come from this account snapshot, and every
// draft is still re-checked by the broker endpoints when the user confirms.
export type AccountAction={kind:'CLOSE'|'CANCEL'|'PROTECT';side:'BUY'|'SELL'|null;price:string|null;all:boolean;partial:boolean;sl?:string;tp?:string};
export type ActionTarget={key:string;kind:AccountAction['kind'];positionId?:string;orderId?:string;label:string;sl?:string;tp?:string};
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
 const targets=positions.map(p=>({key:'p'+p.id,kind:action.kind,positionId:p.id,label:positionLabel(p),
  ...(action.kind==='PROTECT'?{sl:action.sl,tp:action.tp}:{})}));
 const notes=[!positions.length?`目前沒有${action.side?sideLabel(action.side):''}持倉。`:null,
  action.partial&&action.kind==='CLOSE'?'目前只能整筆平倉；部分平倉請在 cTrader 操作。':null,
  positions.length>1&&!action.all?'有多筆符合，請逐筆選擇。':null].filter(Boolean);
 return {targets,note:notes.length?notes.join(''):null};
}

export const actionVerb:Record<AccountAction['kind'],string>={CLOSE:'平倉',CANCEL:'取消掛單',PROTECT:'修改停損停利'};
