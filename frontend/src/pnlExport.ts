// Closed-trade P&L export: Taipei date presets and the export URL (owner request 2026-11-23).
export type PnlPreset='today'|'week'|'month'|'custom';
export type PnlFilters={preset:PnlPreset;from?:string;to?:string;side?:''|'BUY'|'SELL';result?:''|'WIN'|'LOSS'};
export type PnlSummary={trades:number;counted:number;wins:number;losses:number;net_total:string;start_balance:string|null;end_balance:string|null;
 total_return_pct:string|null;account_equity_now?:string|null;reset_floor_utc?:string|null;
 stats?:{win_rate_pct:string|null;win_rate_text:string;payoff_ratio:string|null;profit_factor:string|null;max_drawdown_pct:string|null;sharpe_per_trade:string|null};history_status?:string;history_has_more?:boolean;since_utc?:string|null;until_utc?:string|null};
// Owner 2026-11-23: only today, this week, this month and a custom range; nothing before the 100 USD start.
export const PRESETS:[PnlPreset,string][]=[['today','今天'],['week','本週'],['month','本月'],['custom','自訂']];
const DAY=86_400_000;

export function taipeiDate(at:Date):string{
 return new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Taipei',year:'numeric',month:'2-digit',day:'2-digit'}).format(at);
}

// Inclusive Taipei calendar days for a preset; an empty custom range means "from the 100 USD start".
export function presetRange(filters:PnlFilters,now=new Date()):{from?:string;to?:string}{
 const today=taipeiDate(now),back=(days:number)=>taipeiDate(new Date(now.getTime()-days*DAY));
 switch(filters.preset){
  case 'today':return {from:today,to:today};
  case 'week':{const weekday=new Date(`${today}T12:00:00+08:00`).getUTCDay();return {from:back((weekday+6)%7),to:today};}
  case 'month':return {from:`${today.slice(0,8)}01`,to:today};
  case 'custom':return {from:filters.from||undefined,to:filters.to||undefined};
  default:return {from:today,to:today};
 }
}

export function pnlExportUrl(environment:'demo'|'live',filters:PnlFilters,format:'csv'|'json'|'xlsx',now=new Date()):string{
 const params=new URLSearchParams({format});
 const {from,to}=presetRange(filters,now);
 if(from)params.set('date_from',from);
 if(to)params.set('date_to',to);
 if(filters.side)params.set('side',filters.side);
 if(filters.result)params.set('result',filters.result);
 return `${environment==='live'?'/api/live':'/api/broker'}/pnl-export?${params}`;
}

export function summaryText(summary:PnlSummary):string{
 if(!summary.counted)return '這個範圍沒有已平倉交易。';
 const pct=summary.total_return_pct?`，總報酬 ${Number(summary.total_return_pct)>0?'+':''}${summary.total_return_pct}%`:'';
 const balance=summary.start_balance&&summary.end_balance?`，餘額 ${summary.start_balance} → ${summary.end_balance}`:'';
 const s=summary.stats,stats=s?.win_rate_pct?`。勝率 ${s.win_rate_pct}%（${s.win_rate_text}）${s.payoff_ratio?`，賺賠比 ${s.payoff_ratio}`:''}${s.max_drawdown_pct?`，最大回撤 ${s.max_drawdown_pct}%`:''}${s.sharpe_per_trade?`，夏普 ${s.sharpe_per_trade}（每筆）`:''}`:'';
 return `${summary.counted} 筆（${summary.wins} 勝 ${summary.losses} 敗），淨損益 ${Number(summary.net_total)>0?'+':''}${summary.net_total} USD${pct}${balance}${stats}`;
}
