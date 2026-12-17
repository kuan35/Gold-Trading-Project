import NoCaseReasons from './NoCaseReasons';
import {MacroEvents,GoldInfluence,Source} from './MacroEvents';
import type {ComparisonSelection} from './caseComparisonData';
import {isModelAnalysis,analysisLabel} from './assistantProvider';
import {selectionLabel} from './modelSettings';
import {useId,useState} from 'react';
import LiveVolumeAnalysis,{asksVolume} from './LiveVolumeAnalysis';
import type {MarketReply,ChartRef} from './LiveAssistant';import CaseComparison from './CaseComparison';
import CaseOperations,{operationLabel} from './CaseOperations';
import {trendSignals} from './discussionPanels';
import CaseOutcomePanel from './CaseOutcomePanel';import DraftScenarioRisk from './DraftScenarioRisk';
import TradeAdviceCard from './TradeAdviceCard';
import {oldRevision} from './caseOutcomes';
export function compactSections(sections:MarketReply['sections']){
 const first=sections[0],hour=sections.find(s=>s!==first&&s.fact_ids.some(id=>id.startsWith('f1.')));
 return first?[first,...(hour?[hour]:sections.slice(1,2))]:[];
}
const factText=(f:MarketReply['evidence'][number])=>f.text.replace(/\{\{([a-z0-9_]+)\}\}/g,(_,k)=>f.values[k]??'資料不足');
export function compactReplySections(r:MarketReply,question=''):MarketReply['sections']{
 if(r.analysis_mode==='gold_knowledge'||r.analysis_mode==='macro_events'||r.analysis_mode==='general_chat'){
  const narrative=r.sections.filter(s=>s.source!=='program');return (narrative.length?narrative:r.sections).slice(0,4);
 }
 const scenarioQuestion=/後續|情境|逆向|回撤|停損|停利|風險/.test(question);
 if(isModelAnalysis(r.provider)){
  if(scenarioQuestion){const focused=[r.sections.find(s=>s.fact_ids.includes('history.outcome')),r.sections.find(s=>s.fact_ids.includes('draft.risk')),r.sections.find(s=>s.fact_ids.some(id=>/^f(5|15|1)\./.test(id)))].filter((s):s is MarketReply['sections'][number]=>Boolean(s));if(focused.length)return [...new Set(focused)];}
  const narrative=r.sections.filter(s=>s.source!=='program');
  const shown=compactSections((narrative.length?narrative:r.sections).filter(s=>s.fact_ids.some(id=>id!=='limits'&&!id.startsWith('history.'))));
  // The model's own chart reading always stays visible next to the summary.
  const reading=narrative.find(s=>s.chart_reading);
  return reading&&!shown.includes(reading)?[...shown,reading]:shown;
 }
 const frames=r.sections.filter(s=>s.fact_ids.some(id=>/^f(5|15|1)\./.test(id)));
 const axis=/支撐|壓力|前高|前低/.test(question)?'levels':/RSI|MACD|動能/i.test(question)?'momentum':/波動|ATR/i.test(question)?'range':'trend';
 const chosen=compactSections(frames);
 const compact=chosen.length?chosen.map(s=>{
  const f=r.evidence.find(f=>s.fact_ids.includes(f.id)&&f.id.endsWith('.'+axis))??r.evidence.find(f=>s.fact_ids.includes(f.id)&&f.id.endsWith('.trend'))??r.evidence.find(f=>s.fact_ids.includes(f.id));
  if(!f)return s;
  const prefix=f.id.split('.')[0],v=f.values;
  const levelText=f.id.endsWith('.levels')&&v[prefix+'_support']&&v[prefix+'_resistance']?`下方參考：${v[prefix+'_support']}；上方參考：${v[prefix+'_resistance']}。`:null;
  const text=levelText??(f.id.endsWith('.trend')&&v[prefix+'_bias']&&v[prefix+'_live_structure']?`${v[prefix+'_bias']}（已收棒）。${v[prefix+'_live_structure'].replace('；均線仍以已收棒計算。','。')}`:factText(f));
  return {...s,text,fact_ids:[f.id]};
 }):compactSections(r.sections);
 const future=scenarioQuestion?r.evidence.find(f=>f.id==='history.outcome'):undefined;
 return future?[...compact,{title:'歷史情境解讀',text:factText(future),fact_ids:[future.id]}]:compact;
}
const PERIOD:Record<string,string>={'5m':'5分K','1h':'1小時K'};
/** '4121.00＝5分K UTC 08:55 最高' for each price the model read off the chart. */
export const chartRefText=(ref:ChartRef)=>`${ref.price}＝${ref.bars.map(b=>`${PERIOD[b.interval]??b.interval} UTC ${b.time_utc} ${b.field}`).join('、')}`;
export function AnswerSection({section:s,onChart,chartImage}:{section:MarketReply['sections'][number];onChart?:()=>void;chartImage?:string}){
 const [expanded,setExpanded]=useState(false),id=useId(),long=s.text.length>170;
 return <section className={'cw-answer-section'+(s.chart_reading?' cw-chart-reading':'')}><h3>{s.title}{s.chart_reading&&<span className="cw-chart-badge" title="模型看了同一快照的K線圖與原始K棒；價位只能是某根K棒的開高低收">AI 看圖判讀</span>}</h3><p id={id} className={long&&!expanded?'cw-answer-preview':undefined}>{s.text}</p>{s.chart_reading&&!!s.chart_refs?.length&&<p className="fine cw-chart-refs">對照K棒：{s.chart_refs.map(chartRefText).join('；')}</p>}<div className="cw-answer-actions">{long&&<button type="button" aria-expanded={expanded} aria-controls={id} onClick={()=>setExpanded(!expanded)}>{expanded?'收合這段':'展開這段'}</button>}{onChart&&<button type="button" className="cw-point-link" onClick={onChart}>看圖</button>}{s.chart_reading&&chartImage&&<a className="cw-point-link" href={chartImage} target="_blank" rel="noreferrer">看 AI 讀的圖</a>}</div></section>;
}
const sourceHost=(url:string)=>{try{return new URL(url).hostname.replace(/^www\./,'');}catch{return url;}};
export default function ConversationReply({reply:r,onChart,question='',light=false,currentRevision,showTradeAdvice=true,showSummary=true}:{reply:MarketReply;onChart:(mode:'analysis'|'cases',period?:'5m'|'15m'|'1h',selection?:ComparisonSelection)=>void;question?:string;light?:boolean;currentRevision?:number;showTradeAdvice?:boolean;showSummary?:boolean}){
 const c=r.case_comparison,first=c?.cases[0],p=first?.representative,displayed=!showSummary||r.analysis_mode==='macro_events'&&r.macro_context&&!isModelAnalysis(r.provider)?[]:asksVolume(question)&&!/趨勢|走勢|RSI|MACD|支撐|壓力|波動|ATR/i.test(question)&&!isModelAnalysis(r.provider)?[]:compactReplySections(r,question);
 const provider=analysisLabel(r.provider)+(isModelAnalysis(r.provider)&&r.llm_status==='partial_grounding'?'＋程式':'');
 const signals=trendSignals(r,c?.side==='BUY'||c?.side==='SELL'?c.side:null);
 const signalPanel=(title:string,items:typeof signals.support,kind:string)=><section className={`pd-signal pd-signal-${kind}`}><h3>{title}</h3>{items.length?<ul>{items.map(s=><li key={s.factId}><span>{s.period}</span><div>{s.text}<small>已收棒</small>{r.snapshot_id&&<button type="button" onClick={()=>onChart('analysis',s.period)}>看圖</button>}</div></li>)}</ul>:<p>{kind==='support'?'目前沒有明確的同向趨勢訊號。':'目前沒有明確的反向趨勢訊號。'}</p>}</section>;
 return <article className="cw-reply"><header><strong>{r.analysis_mode==='general_chat'?'黃金交易助手':r.market_status==='INFORMATION'?'黃金知識與事件':'盤面重點'}</strong><small>{new Date(r.as_of_utc).toLocaleTimeString('zh-TW',{hour12:false})} · {provider}{r.model?` · ${selectionLabel(r.model,r.requested_effort)}`:''}</small></header>
  {r.web_sources?.length?<p className="fine cw-web-sources">網路搜尋整理，數字已由程式對照原始網頁 · 來源：{r.web_sources.map((u,i)=><span key={u}>{i?'、':''}<a href={u} target="_blank" rel="noreferrer noopener">{sourceHost(u)}</a></span>)}</p>:null}
  {showTradeAdvice&&r.trade_advice&&<TradeAdviceCard advice={r.trade_advice} staleDraft={Boolean(r.outcome_analysis&&oldRevision(r.outcome_analysis,currentRevision))} onChart={r.snapshot_id?()=>onChart('analysis','5m'):undefined}/>}
  {r.chart_reading?.summary_uses_chart===false&&r.trade_advice&&<p className="fine" role="note">綜合建議未使用讀圖；看圖判讀見下方段落。</p>}
  {r.analysis_history_error&&<p role="status">{r.analysis_history_error}</p>}
  {r.market_status!=='CURRENT'&&r.market_status!=='FROZEN'&&r.market_status!=='INFORMATION'&&<p role="status">{r.message||'行情尚未就緒，此次無法判讀完整盤面。'}</p>}
  {(displayed.length>0||Boolean(c))&&<div className="pd-answer-grid"><div className="pd-summary">{displayed.map((s,i)=><AnswerSection key={i} section={s} chartImage={r.chart_reading?.image&&r.snapshot_id?`/api/assistant/snapshots/${encodeURIComponent(r.snapshot_id)}/chart.png`:undefined} onChart={r.snapshot_id&&s.fact_ids.some(id=>/^f(5|15|1)\./.test(id))?()=>onChart('analysis',s.fact_ids.some(id=>id.startsWith('f1.'))?'1h':s.fact_ids.some(id=>id.startsWith('f15.'))?'15m':'5m'):undefined}/>)}</div>
  {c?.side&&['CURRENT','FROZEN'].includes(r.market_status)&&<>{signalPanel(c.side==='BUY'?'做多支持':'做空支持',signals.support,'support')}{signalPanel('相反訊號',signals.against,'against')}</>}
  {c&&first&&<section className="cw-case"><h3>{first?'相似歷史案例':c.label}</h3>{first?<><p>{c.side==='BUY'?'做多':'做空'} · {first.event} · {operationLabel(p?.action)}</p><p className={p?.result==='LOSS'?'negative':p?.result==='WIN'?'positive':''}>代表單筆原報表結果：<strong>{p?.profit??'未提供'}</strong> {p?.currency_stated?p.currency:'幣別未載'}</p><button type="button" onClick={()=>onChart('cases')}>查看 K 線證據</button><CaseOperations snapshotId={r.snapshot_id??null} caseRef={first.ref}/></>:<p>{c.reason}</p>}
  </section>}</div>}
  {c&&!first&&<NoCaseReasons comparison={c} compact/>}
  {r.outcome_analysis&&<div className="scenario-sections"><DraftScenarioRisk analysis={r.outcome_analysis} currentRevision={currentRevision}/><CaseOutcomePanel analysis={r.outcome_analysis} snapshotId={r.snapshot_id??null} light={light} currentRevision={currentRevision} onCompare={selection=>onChart('cases',undefined,selection)}/></div>}
  {r.gold_relation&&<GoldInfluence relation={r.gold_relation}/>} {r.macro_context&&<MacroEvents snapshot={r.macro_context}/>}
  {!!r.knowledge_sources?.length&&<div className="macro-sources">{[...new Set(r.knowledge_sources)].map(url=><Source key={url} url={url} label="知識來源"/>)}</div>}
  {r.market_status!=='INFORMATION'&&(asksVolume(question)?<LiveVolumeAnalysis reply={r} question={question}/>:<details className="pd-volume"><summary>成交量觀察</summary><LiveVolumeAnalysis reply={r} question={question}/></details>)}
  <details className="cw-answer-evidence"><summary>詳細依據{first?' · 案例差異與歷史分布':''}</summary>
   <p className="fine">分析時間：{new Date(r.as_of_utc).toLocaleString('zh-TW',{hour12:false})}。本次回答與案例保留原快照。</p>
   {r.llm_status!=='ok'&&r.llm_status!=='disabled'&&<p>{isModelAnalysis(r.provider)?'部分內容由程式補充。':r.message.split('\n\n')[0]||'目前使用程式摘要；模型暫未提供完整解讀。'}</p>}
   {r.sections.filter(s=>showSummary||s.source==='program').map((s,i)=><section key={i}><h3>{s.title}</h3><p>{s.text}</p></section>)}
   {!!r.evidence.length&&<details><summary>逐項數據</summary>{r.evidence.map(f=><p key={f.id}>{factText(f)}</p>)}</details>}
   {c&&<>{c.distribution&&<p>{c.distribution.basis}：{c.distribution.total??'未知'} 群；獲利 {c.distribution.wins??'未知'}／虧損 {c.distribution.losses??'未知'}／持平 {c.distribution.flat??'未知'}／未知 {c.distribution.unknown??'未知'}。</p>}<CaseComparison comparison={c} snapshotId={r.snapshot_id??null} hideCharts/></>}
  </details>
 </article>;
}
