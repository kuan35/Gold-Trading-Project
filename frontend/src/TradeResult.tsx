import Decimal from 'decimal.js';
import type {Marker} from './types';
export type PriceResult={status:string;entry_price?:string|null;exit_price?:string|null;move_per_oz:string|null;price_return_pct:string|null;margin_roi_pct:string|null;reason:string};
export function priceReturnDisplay(result?:PriceResult){
 const missing={text:'未提供',tone:''};
 if(result?.status!=='AVAILABLE'||typeof result.price_return_pct!=='string'||!result.price_return_pct.trim())return missing;
 try{
  const value=new Decimal(result.price_return_pct);
  if(!value.isFinite())return missing;
  const zero=value.isZero();
  return {text:(value.isPositive()&&!zero?'+':'')+value.toFixed(4)+'%',tone:zero?'':value.isPositive()?'positive':'negative'};
 }catch{return missing;}
}
export function executionReturnMarkers(markers:Marker[],result?:PriceResult){
 const label=priceReturnDisplay(result);
 if(!label.tone&&label.text==='未提供')return markers;
 return markers.map(m=>m.action==='CLOSE'?{...m,text:`${m.text} · 價格報酬率（未扣交易成本） ${label.text}`}:m);
}
/** Trade side from the ledger result when a cached marker lacks it: move sign vs price change. */
function sideOf(markers:Marker[],result?:PriceResult){
 const known=markers.find(m=>m.side==='BUY'||m.side==='SELL')?.side;if(known)return known;
 try{
  const change=new Decimal(result?.exit_price??'').minus(result?.entry_price??''),move=new Decimal(result?.move_per_oz??'');
  if(change.isZero()||move.isZero())return undefined;return change.isPositive()===move.isPositive()?'BUY':'SELL';
 }catch{return undefined;}
}
const ARROWS={BUY:{ENTRY:['arrowUp','atPriceBottom'],CLOSE:['arrowDown','atPriceTop']},SELL:{ENTRY:['arrowDown','atPriceTop'],CLOSE:['arrowUp','atPriceBottom']}} as const;
export const OUTCOME_COLORS={positive:'#22b07d',negative:'#e05d64',flat:'#9aa3ad'};
/** 2026-11-17: put the ledger entry/exit on its exact price; the exit and link take the result colour. */
export function pinExecutionMarkers(markers:Marker[],result?:PriceResult){
 const side=sideOf(markers,result),label=priceReturnDisplay(result);
 const tone=label.tone==='positive'?OUTCOME_COLORS.positive:label.tone==='negative'?OUTCOME_COLORS.negative:OUTCOME_COLORS.flat;
 const pinned=markers.map(m=>{
  if(m.action!=='ENTRY'&&m.action!=='CLOSE')return m;
  const price=m.price??(result?.status==='AVAILABLE'?(m.action==='ENTRY'?result.entry_price:result.exit_price):null);
  if(!price||!side||!(side in ARROWS))return m.action==='CLOSE'?{...m,text:`${m.text} · ${label.text}`}:m;
  const [shape,position]=ARROWS[side as 'BUY'|'SELL'][m.action];
  const word=m.action==='ENTRY'?(side==='BUY'?'做多進場':'做空進場'):'出場';
  const off=m.price_inside_bar===false?'（價格不在此參考棒內）':'';
  return {...m,price,shape,position,side,color:m.action==='ENTRY'?'#4aa3df':tone,text:m.action==='CLOSE'?`${word} ${price}（${label.text}）${off}`:`${word} ${price}${off}`};
 });
 const entry=pinned.find(m=>m.action==='ENTRY'&&m.position.startsWith('atPrice')),exit=pinned.find(m=>m.action==='CLOSE'&&m.position.startsWith('atPrice'));
 const link=entry&&exit&&exit.time>entry.time?{from:{time:entry.time,price:Number(entry.price)},to:{time:exit.time,price:Number(exit.price)},color:tone}:null;
 return {markers:pinned,link};
}
export function TradeReturnSummary({result}:{result?:PriceResult}){
 const label=priceReturnDisplay(result);
 return <span className="case-return-summary">價格報酬率（未扣交易成本） <strong className={label.tone}>{label.text}</strong></span>;
}
export default function TradeResult({result}:{result?:PriceResult}){
 if(!result||result.status!=='AVAILABLE')return <p>單筆價格結果資料不足。</p>;
 const label=priceReturnDisplay(result);
 return <dl className="cw-operation-values"><div><dt>原單進場 → 平倉</dt><dd>{result.entry_price??'—'} → {result.exit_price??'—'}</dd></div><div><dt>方向調整價差／盎司</dt><dd>{result.move_per_oz} USD</dd></div><div><dt>價格報酬率（未扣交易成本）</dt><dd className={label.tone}>{label.text}</dd></div><div><dt>保證金 ROI</dt><dd>缺單筆資金基準</dd></div></dl>;
}
