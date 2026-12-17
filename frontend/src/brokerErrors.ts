// Plain-language cTrader rejection reasons; unknown codes stay visible verbatim (2026-11-24).
const TEXT:Record<string,string>={
 NOT_ENOUGH_MONEY:'可用保證金不足：淨值扣掉持倉已用保證金後，不夠這張單需要的保證金。請減少手數或先平掉部分持倉。',
 TRADING_BAD_STOPS:'停損或停利價位不被券商接受，請確認方向與距離。',
 TRADING_BAD_VOLUME:'手數不符合券商規格。',
 MARKET_CLOSED:'市場休市中，券商不接受委託。',
 TRADING_DISABLED:'券商目前不允許這個帳戶或商品交易。',
 POSITION_NOT_FOUND:'券商找不到這個部位，可能已經平倉。',
};
export function brokerErrorText(code:string|null|undefined):string|null{
 if(!code)return null;
 return TEXT[code]?`${TEXT[code]}（${code}）`:`券商錯誤碼 ${code}`;
}
