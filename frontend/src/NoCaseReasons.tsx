import type {CaseComparisonData,NearCase} from './CaseComparison';
const missing:Record<string,string>={SOURCE_UNAVAILABLE:'目前tick量來源尚未就緒。',SOURCE_MISMATCH:'目前與歷史tick量來源不同，暫不可比較。',QUERY_VOLUME_UNAVAILABLE:'目前沒有可比較的原生tick量。',GAPPED_BASELINE:'前20根tick量基準含缺棒。',INSUFFICIENT_HISTORY:'不足完整21根已收五分棒的tick資料。',ZERO_BASELINE:'前20根tick均量為零，無法計算相對量。',ZERO_TICK_RATIO:'末根tick量為零，暫無法比較倍率。',STALE_VOLUME:'最新已收棒的tick量已過期。'};
export function noCaseReasons(c:CaseComparisonData):string[]{
 if(c.status==='PASSED')return [];
 const reasons:string[]=[];const reason=c.tick_volume?.query_reason;
 if(reason)reasons.push(missing[reason]??c.reason??'目前所需資料不足，無法完成比較。');
 const rows=c.rejections.filter(r=>Number.isFinite(r.count)&&r.count>0).sort((a,b)=>b.count-a.count||a.key.localeCompare(b.key)).slice(0,3);
 reasons.push(...rows.map(r=>`${r.label}：${r.count}筆觀察列`));
 return reasons.length?reasons:[c.reason||'本次所需盤面資料尚未齊全。'];
}
// The closest rejected cases explain the distance to any precedent; they are
// labeled apart and never counted as similar cases or used for advice.
export function nearCaseLine(n:NearCase):string{
 const gaps=n.metrics.filter(m=>m.passed===false&&m.actual!==null&&m.tolerance!==null).map(m=>`${m.label} ${m.actual}${m.unit}／門檻 ${m.tolerance}${m.unit}`);
 return `${n.ref} · ${n.event} · 未通過：${n.failed_checks.join('、')||'條件未全部通過'}${gaps.length?`（${gaps.slice(0,2).join('；')}）`:''}`;
}
function NearCases({items}:{items:NearCase[]}){
 if(!items.length)return null;
 return <div className="cw-near-cases"><strong>最接近但未達相似門檻</strong><ul>{items.map(n=><li key={n.ref}>{nearCaseLine(n)}</li>)}</ul><p className="fine">只用來看目前盤面和歷史前例差在哪裡，不算相似案例，也不列入統計或建議。</p></div>;
}
export default function NoCaseReasons({comparison:c,compact=false}:{comparison:CaseComparisonData;compact?:boolean}){
 if(c.status==='PASSED')return null;
 if(compact)return <section className="cw-no-case cw-no-case-compact" aria-label="案例狀態"><p><strong>{c.label}</strong> · {c.reason||'本次沒有可參考案例，仍可核對目前盤面與草稿風險。'}</p><details><summary>檢視未通過原因</summary><ul>{noCaseReasons(c).map((text,i)=><li key={i}>{text}</li>)}</ul></details><NearCases items={c.near_cases??[]}/></section>;
 return <section className="cw-no-case" aria-label="無案例原因"><h3>{c.label}</h3><strong>{c.status==='INSUFFICIENT_DATA'?'本次資料不足':'主要未通過原因'}</strong><ul>{noCaseReasons(c).map((text,i)=><li key={i}>{text}</li>)}</ul><NearCases items={c.near_cases??[]}/></section>;
}
