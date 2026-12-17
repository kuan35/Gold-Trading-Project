// 2026-12-17: questions that are not about the live quote, an order, a position or
// similar cases go to the general gold-trading assistant instead of a market check.
const MARKET=/盤|走勢|行情|報價|價位|點位|金價|現價|做多|做空|多單|空單|偏多|偏空|看多|看空|進場|出場|買進|買入|賣出|下單|掛單|撤單|平倉|加碼|減碼|停損|停利|手數|委託|草稿|持倉|部位|倉位|支撐|壓力|突破|跌破|反彈|回檔|均線|RSI|MACD|ATR|K線|K棒|案例|類似|相似|量能|成交量|tick|現在|目前|這筆|\d/i;
export function generalQuestion(text:string):boolean{return text.trim().length>0&&!MARKET.test(text);}
// The gold-chat knowledge route only holds curated facts on macro events, margin,
// tick volume and order types. Other gold questions (ETF vs physical gold, history,
// storage...) go to the general assistant so they get a real answer.
const CURATED=/CPI|PCE|GDP|PPI|非農|FOMC|聯準會|利率|升息|降息|總經|經濟|通膨|美元|保證金|槓桿|tick|成交量|量能|限價單|市價單|停損|停利|新手|入門|先了解/i;
export function curatedGoldKnowledge(text:string):boolean{return CURATED.test(text);}
