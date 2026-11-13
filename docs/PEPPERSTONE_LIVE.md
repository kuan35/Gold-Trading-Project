# Pepperstone cTrader LIVE 工作區

新版本機網站（8766）頂端「交易環境」可切換 DEMO 模擬與 LIVE 真實資金。兩邊行情、持倉、草稿、送單紀錄及瀏覽器聊天分開；歷史交易員案例是共同參考庫，檢索時使用目前所選環境的已收 K 棒。LIVE 畫面顯示帳戶末四碼與券商回報的帳戶槓桿。使用者截圖中的 LIVE 餘額為 0、帳戶槓桿為 1:30；這不代表 XAUUSD 一定按 1:30 收取保證金，仍需依該帳戶的商品規格與券商預估結果。

## 本機設定

1. 先由帳戶持有人在 Pepperstone／cTrader 完成官方授權。把產品根目錄的 `.env.ctrader.live.example`（clone 下來的 repo 根目錄；原研究工作區則在 `product/` 底下）複製為同一層的 `.env.ctrader.live`；只在本機填 cTrader Open API 憑證、`trading` scope 的 access token，以及明確的 LIVE Open API 帳戶 ID。瀏覽器不輸入 token，設定檔不可提交 GitHub。
   - Open API 帳戶 ID（`ctidTraderAccountId`）不是券商客戶區顯示的登入號；可在 cTrader Open API 應用的 Playground 帳戶清單看到，清單會同時列出登入號與是否為 LIVE。
   - 同一個 cTrader ID 的 DEMO 授權 token 若已涵蓋該 LIVE 帳戶，可沿用同一組 App 憑證與 token；兩邊共用時，token 到期或撤銷會同時影響 DEMO 與 LIVE。
2. `CTRADER_LIVE_TRADING_ENABLED=NO` 是預設。維持此值仍可用獨立唯讀 LIVE 連線查行情、帳戶與案例。
3. 若帳戶持有人日後要自行啟用真實資金委託，先設定正數 `GOLD_LIVE_MAX_ORDER_STOP_USD`（單筆停損情境損失上限；2026-11-13 起不再需要、也不再檢查 `GOLD_LIVE_MAX_GROSS_LOTS` 總手數上限，手數由停損上限與券商預估保證金限制），再明確設 `CTRADER_LIVE_TRADING_ENABLED=YES` 並重啟後端。設定空白、權限不足、非 USD、淨值不足、報價或保證金未就緒都不能送新單。
4. 每筆新 LIVE 單必填停損，先檢查草稿，核對帳戶末四碼、預估保證金、情境損失與累計手數，再由本人按「確認送出 LIVE 委託」。已接受不等於成交，回報不明時先到 cTrader 核對，勿重送。

## 已提供與目前限制

- 已提供 LIVE 報價、已收／形成中 K 棒、歷史案例查詢、Agent 分析、帳戶持倉與券商紀錄、唯讀試算、依風險反算手數、市價／限價新單草稿、市價平倉、保護價修改及掛單取消，後三項也需人工核對。自動測試使用合成帳戶，沒有執行真實資金委託。
- LIVE 交易計畫與條件提醒已接入，與 DEMO 分開儲存（`private/live_trade_plans.sqlite`、`private/live_trade_alerts.sqlite`）。檢查 LIVE 委託時保存當下草稿、分析與「交易理由」，送出後附上券商回報；可事後復盤與回顧原始計畫。提醒在唯讀連線下也可建立，只有啟用中的 LIVE 提醒存在時才讀取 LIVE 行情，觸發只通知、不送單。「依風險反算手數」只用 LIVE 帳戶淨值，不用 DEMO 帳戶。
- 2026-11-13 帳戶持有人決定：LIVE 與 DEMO 相同，可依比例市價減碼，並以「到價自動減碼」做限價平倉與分批停利停損。DEMO 實測綁 positionId 的反向 LIMIT／STOP 被 cTrader 記為開倉單（intent OPEN），成交可能開出反向新部位，所以券商端掛單式平倉全面停用（後端與 worker 皆拒絕）。到價自動減碼由持有人先確認條件，後端在 CURRENT、5 秒內報價到價時送原生 ClosePositionReq（部分數量），走既有防重送 journal、每個條件只送一次；同一部位所有條件合計不得超過持有手數；部位消失或方向改變自動作廢；後端沒開不會觸發、市價成交可能滑價，cTrader 整筆停損停利仍是最後保護。
- 停損損失與保證金是事前估算，跳空、滑價、費用及強平可能讓實際結果不同。歷史案例的結果只是事後描述，不能當成未來勝率。

## 入金

入金在 Pepperstone 官方安全客戶區選該 LIVE 帳戶後，依當頁顯示的方式、最低額、費用與地區規則操作。Gold Desk 不收款或執行入金。

2026-11-10 查核官方公開頁：帳戶頁列 Standard／Razor 開戶最低存款 $0，實際入金每次最少 $10 或等值當地幣；入金方式頁列國內銀行轉帳無最低額（最多 7 個營業日），信用卡、Apple Pay、Google Pay、PayPal、Neteller、Skrill 最低 $10，加密貨幣表格列 $18。Pepperstone 不收入金費，但銀行或支付商可能另收。匯款帳戶須與 Pepperstone 帳戶同名，不接受第三方付款。公開頁沒有依地區或監管實體列出差異，實際可用方式以登入後客戶區為準。來源：<https://pepperstone.com/en/trading/trading-accounts>、<https://pepperstone.com/en/trading/funding-methods>。此帳戶截圖餘額為 0，因此目前不能建立新 LIVE 委託；足額與否要看 LIVE 商品規格、券商預估保證金與使用者設定的風險上限，不能只看某個通用最低入金數字。
