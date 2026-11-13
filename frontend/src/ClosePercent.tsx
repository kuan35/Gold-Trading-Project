import Decimal from 'decimal.js';

// 減碼: the user picks how much of one position to close. The backend snaps the
// amount to the broker's lot step and re-checks the whole position on confirm.
export const CLOSE_PRESETS=['25','50','75','100'] as const;

export function validClosePct(value:string):string|null{
 const text=value.trim();
 if(!/^\d{1,3}(?:\.\d{1,2})?$/.test(text))return null;
 const number=new Decimal(text);
 return number.gt(0)&&number.lte(100)?number.toFixed():null;
}

// Approximate lots before the broker step is applied; the draft shows the real amount.
export function closeLotPreview(positionLot:string|null|undefined,pct:string):string|null{
 const share=validClosePct(pct);
 if(!share||!positionLot)return null;
 // Same rounding as the backend: nearest 0.01 lot, a tie keeps more of the position.
 try{return new Decimal(positionLot).times(share).div(100).toDecimalPlaces(2,Decimal.ROUND_HALF_DOWN).toFixed();}
 catch{return null;}
}

// Only a share below 100% is sent; 100% stays an ordinary full close.
export const closePctField=(pct:string):{volume_pct?:string}=>{
 const share=validClosePct(pct);
 return share&&share!=='100'?{volume_pct:share}:{};
};

export default function ClosePercent({value,onChange,positionLot,disabled=false}:{value:string;onChange:(next:string)=>void;positionLot?:string|null;disabled?:boolean}){
 const valid=validClosePct(value),preview=closeLotPreview(positionLot,value);
 return <fieldset className="close-percent" disabled={disabled}>
  <legend>平倉比例</legend>
  <div role="group" aria-label="常用比例">{CLOSE_PRESETS.map(p=><button key={p} type="button" aria-pressed={valid===p} onClick={()=>onChange(p)}>{p==='100'?'全部':p+'%'}</button>)}</div>
  <label>自訂比例 %<input type="text" inputMode="decimal" value={value} aria-invalid={!valid} onChange={e=>onChange(e.target.value)}/></label>
  {!valid?<small role="alert">請輸入 1 到 100 之間的數字。</small>:
   valid==='100'?<small>平掉這個部位全部剩餘數量。</small>:
   <small>約 {preview??'—'} 手{positionLot?`（持有 ${positionLot} 手）`:''}，實際手數依券商最小級距調整，下一步會顯示。</small>}
 </fieldset>;
}
