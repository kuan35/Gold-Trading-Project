// RQ3 experiment (2026-11-13): the trader's own view written BEFORE asking the AI,
// stored with the confirmed order so the report can see what the AI changed.
export type Rq3PriorValue={side:''|'BUY'|'SELL'|'WAIT'|'UNDECIDED';note:string;set_at_utc:string|null};
export const emptyPrior=():Rq3PriorValue=>({side:'',note:'',set_at_utc:null});

export function priorFields(value:Rq3PriorValue):{prior_side?:string;prior_note?:string;prior_set_at_utc?:string}{
 if(!value.side)return {};
 return {prior_side:value.side,...(value.note.trim()?{prior_note:value.note.trim().slice(0,500)}:{}),...(value.set_at_utc?{prior_set_at_utc:value.set_at_utc}:{})};
}

const SIDES:[Rq3PriorValue['side'],string][]=[['','未記錄'],['BUY','做多'],['SELL','做空'],['WAIT','觀望'],['UNDECIDED','還沒決定']];

export default function Rq3Prior({value,onChange,disabled=false,id}:{value:Rq3PriorValue;onChange:(next:Rq3PriorValue)=>void;disabled?:boolean;id:string}){
 // The time is taken when the view is first written, so the report can tell it came before the AI's answer.
 const set=(patch:Partial<Rq3PriorValue>)=>onChange({...value,...patch,set_at_utc:value.set_at_utc??new Date().toISOString()});
 return <details className="ticket-plan-note rq3-prior" open={Boolean(value.side)}>
  <summary>RQ3 實驗：問 AI 前你的判斷</summary>
  <label htmlFor={id+'-side'}>問 AI 之前，你自己的方向<select id={id+'-side'} value={value.side} disabled={disabled} onChange={e=>set({side:e.target.value as Rq3PriorValue['side']})}>{SIDES.map(([v,l])=><option key={v} value={v}>{l}</option>)}</select></label>
  <input aria-label="問 AI 前的想法" maxLength={500} value={value.note} disabled={disabled} placeholder="選填：點位或理由" onChange={e=>set({note:e.target.value})}/>
  <small>{value.set_at_utc?`寫下時間 ${value.set_at_utc.slice(11,19)} UTC；`:''}先寫再問 AI，確認下單時會一起存入實驗紀錄。</small>
 </details>;
}
