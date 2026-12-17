import {useEffect,useState} from 'react';
import {PRESETS,pnlExportUrl,summaryText,taipeiDate,type PnlFilters,type PnlSummary} from './pnlExport';

// Filter, preview and download closed-trade P&L for the environment the panel shows.
export default function PnlExportPanel({environment,initial={preset:'today'}}:{environment:'demo'|'live';initial?:PnlFilters}){
 const [filters,setFilters]=useState<PnlFilters>(initial);
 const [preview,setPreview]=useState<{state:'loading'|'ready'|'error';text:string}>({state:'loading',text:'正在整理損益…'});
 const [floor,setFloor]=useState<string|null>(null);
 const set=(change:Partial<PnlFilters>)=>setFilters(current=>({...current,...change}));
 const jsonUrl=pnlExportUrl(environment,filters,'json');
 useEffect(()=>{
  const stop=new AbortController();setPreview({state:'loading',text:'正在整理損益…'});
  fetch(jsonUrl,{signal:stop.signal}).then(async response=>{
   const body=await response.json();
   if(!response.ok)throw new Error(typeof body?.detail==='string'?body.detail:'無法整理損益');
   const summary=body.summary as PnlSummary;
   setFloor(summary.reset_floor_utc?taipeiDate(new Date(summary.reset_floor_utc)):null);
   const note=summary.history_has_more?'（券商只提供最近 30 天、最多 500 筆）':summary.history_status&&summary.history_status!=='CURRENT'?'（券商紀錄尚未就緒）':'';
   setPreview({state:'ready',text:summaryText(summary)+note});
  }).catch(error=>{if(!stop.signal.aborted)setPreview({state:'error',text:error instanceof Error?error.message:'無法整理損益'});});
  return ()=>stop.abort();
 },[jsonUrl]);
 const label=environment.toUpperCase();
 return <section className="pnl-export" aria-label={`${label} 損益匯出`}>
  <div className="pnl-export-row">
   <label>期間<select aria-label="損益期間" value={filters.preset} onChange={e=>set({preset:e.target.value as PnlFilters['preset']})}>
    {PRESETS.map(([value,text])=><option key={value} value={value}>{text}</option>)}</select></label>
   {filters.preset==='custom'&&<><label>從<input type="date" aria-label="開始日期" value={filters.from??''} min={floor??undefined} onChange={e=>set({from:e.target.value})}/></label>
    <label>到<input type="date" aria-label="結束日期" value={filters.to??''} min={floor??undefined} onChange={e=>set({to:e.target.value})}/></label></>}
   <label>方向<select aria-label="持倉方向" value={filters.side??''} onChange={e=>set({side:e.target.value as PnlFilters['side']})}>
    <option value="">全部</option><option value="BUY">做多</option><option value="SELL">做空</option></select></label>
   <label>結果<select aria-label="交易結果" value={filters.result??''} onChange={e=>set({result:e.target.value as PnlFilters['result']})}>
    <option value="">全部</option><option value="WIN">獲利</option><option value="LOSS">虧損</option></select></label>
   {floor&&<span className="pnl-export-floor">最早從 {floor}（100 USD 起始點）起算</span>}
  </div>
  <div className="broker-history-pages"><span role="status" className={preview.state==='error'?'negative':''}>{preview.text}</span>
   <a className="broker-export" href={pnlExportUrl(environment,filters,'xlsx')} download>匯出 {label} 損益 Excel（綠賺紅賠）</a>
   <a className="broker-export" href={pnlExportUrl(environment,filters,'csv')} download>CSV</a></div>
 </section>;
}
