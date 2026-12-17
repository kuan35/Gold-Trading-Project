// Header account figures: a refresh right after an order briefly marks PnL as loading;
// keep the last confirmed figures (labelled 更新中) for a short grace instead of blanking.
type Account={status?:string;pnl_status?:string;equity?:string|null;xau_net_unrealized_pnl?:string|null;positions?:unknown[]};
export type AccountFigures={equity:string|null;pnl:string|null;positions:number|null;updating:boolean};
export type LastGood={at:number;figures:AccountFigures}|null;
export const ACCOUNT_GRACE_MS=20_000;
const EMPTY:AccountFigures={equity:null,pnl:null,positions:null,updating:false};

export function steadyAccount(account:Account|null|undefined,last:LastGood,now:number):{figures:AccountFigures;last:LastGood}{
 if(account?.status==='CURRENT'&&account.pnl_status==='CURRENT'){
  const figures={equity:account.equity??null,pnl:account.xau_net_unrealized_pnl??null,positions:Array.isArray(account.positions)?account.positions.length:null,updating:false};
  return {figures,last:{at:now,figures}};
 }
 if(last&&now-last.at>=0&&now-last.at<=ACCOUNT_GRACE_MS)return {figures:{...last.figures,updating:true},last};
 return {figures:EMPTY,last};
}
