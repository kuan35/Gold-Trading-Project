# Frontend API contract v1

## 2026-11-17 模型看 K 線圖與歷史進出場標記（本機）

- `POST /api/assistant/live-chat`、`/api/live/assistant/chat`、`/api/assistant/draft-chat`、計畫 `.../discuss` 在使用者啟用模型時，另送同一分析快照的原始 K 棒（`chart_bars`：5m 最近 60 根、1h 最近 20 根，每列 `[UTC HH:MM, 開, 高, 低, 收, tick 量]`，附程式支撐壓力線與快照 Bid；量只供相對比較，模型不得寫出量的數字）。快照圖每格下方畫券商 tick 量能柱（未知量不畫、不補 0），`/snapshots/{id}/charts` 的 analysis bars 在量已知時帶 `volume`。Claude Code／Codex 另收同一份 PNG（Claude 用 stream-json 圖片區塊，Codex 用 `exec -i`；兩者工具仍全關）；Groq 只收文字。
- 模型段落 `fact_ids` 含 `chart` 時，可寫該快照某根 K 棒開高低收原值（兩位小數）與 UTC 時間；其他數字照舊必須是 token，否則整段退回程式說明。
- 回應新增 `chart_reading: {status: IMAGE_AND_BARS|BARS_ONLY|NOT_USED_BY_MODEL, intervals, image, summary_uses_chart}`（2026-11-18：交易計畫或草稿評估的第一段沒引用 `chart` 時重試一次，仍沒有則 `summary_uses_chart=false`，訊息開頭與畫面標「綜合建議未使用讀圖」）；讀圖段落帶 `chart_reading: true` 與 `chart_refs: [{price, bars:[{interval, time_utc, field}]}]`。沒有快照圖時不出現這些欄位。
- `GET /api/assistant/snapshots/{snapshot_id}/chart.png`：本機限定，依保存快照重新繪出模型讀到的同一張圖（決定性輸出），`Cache-Control: no-store`；快照過期回 409、無 5m 已收棒回 404。
- 歷史案例 `execution.markers` 的 `price` 改填原單進場／平倉價，`position` 為 `atPriceBottom`／`atPriceTop`（做多進場↑出場↓、做空進場↓出場↑），新增 `price_inside_bar`（價格是否落在該參考棒高低之間）。缺價格時維持 `belowBar`／`aboveBar`。前端以原單結果補舊快照缺的價格，並畫進出場連線（綠獲利、紅虧損）。

## 2026-11-10 cTrader LIVE 獨立工作區

本機 8766 介面可明選 DEMO／LIVE。LIVE 使用獨立的 cTrader 程序、`.env.ctrader.live`、草稿記憶體與 `private/broker_live_orders.sqlite3`；不使用 DEMO 訂單 key 或 journal。所有 LIVE API 只接受 loopback Host 與允許的本機 Origin，GET 回應 `Cache-Control: no-store`；帳戶只回末四碼與本機雜湊識別，不回完整帳號或 token。

- `GET /api/live/market`：LIVE 行情與帳戶快照；交易連線未啟用時讀獨立唯讀程序。`environment=live`、`source=ctrader_live_xauusd`；`read_only`、`order_connection` 明示可否建立委託。帳戶帶 `account_last4`、`account_leverage`，實際 XAU 保證金仍由券商預估回覆，不能直接用帳戶槓桿代算。
- `GET /api/live/chart-stream?interval=5m|15m|1h`、`GET /api/live/bars`：LIVE 已收 K 棒與僅供繪圖的形成中棒，兩者皆標 `environment=live`。`GET /api/live/cases?side=BUY|SELL&method=...` 用 LIVE 已收盤面檢索同一歷史參考庫；`GET /api/live/cases/{case_id}` 取成熟案例明細。歷史案例事後盈虧不參與排名。
- `GET /api/live/activity`：LIVE 券商紀錄加本機 LIVE 委託 journal，與 DEMO 分開。`POST /api/live/ticket-preview` 唯讀試算，包含券商預估保證金與條件式帳戶淨值歸零情境；缺資料回不可用，不以 DEMO 1:200 替代。
- `GET /api/live/pnl-export`、`GET /api/broker/pnl-export`（2026-11-23）：僅限本機，以券商平倉成交（role=CLOSE）整理已平倉損益。`format=csv`（預設，UTF-8 含 BOM、附合計列，檔名 `gold-desk-{live|demo}-pnl-YYYYMMDD.csv`）或 `format=json`（`summary`、`rows`）。預設從 `GOLD_ACTIVITY_SINCE_UTC` 重新開始時間點起算，`since=ISO時間` 可覆寫；金額為十進位字串，缺損益的列留空且不計入合計；資料來源欄標示 DEMO／LIVE。每列另含平倉前／後餘額、單筆報酬%（淨損益÷平倉前餘額）與累計報酬%（累計淨損益÷起始餘額）；餘額取自券商平倉成交的 `balance_after`，缺值時由目前餘額回推並標示 `balance_source`；summary 另含 `start_balance`、`end_balance`、`total_return_pct`、`account_balance_now`、`account_equity_now`。（2026-11-23 擴充）參數：`date_from`、`date_to`（台灣日期 YYYY-MM-DD，含首尾）、`since`／`until`（含時區 ISO）、`side=BUY|SELL`、`result=WIN|LOSS`；設了 `GOLD_ACTIVITY_SINCE_UTC` 時它是硬下限，任何日期都查不到起始點之前的紀錄（使用者 2026-11-23 決定，不提供包含之前的選項）；`format=xlsx` 輸出三個工作表（交易明細、每日損益、摘要），損益與報酬% 正數綠字、負數紅字，數字可加總；summary 另含 `daily` 每日彙總與 `stats` 績效指標（勝率附「N 筆中 X 筆獲利」、樣本少於 10 筆註明、賺賠比、獲利因子、期望值、平均獲利／虧損、最大單筆、連勝連敗、最大回撤 USD 與 %、每筆夏普比率未年化）。
- `POST /api/live/assistant/chat`：使用 LIVE 固定盤面、歷史案例與選定模型回答；模型無交易寫入權。LIVE 聊天在前端使用獨立本機保存 key。
- `POST /api/live/drafts`：只建立 `REVIEW`，新單必有有效停損；要求 `CTRADER_LIVE_TRADING_ENABLED=YES`、交易權限、正數 `GOLD_LIVE_MAX_ORDER_STOP_USD`／`GOLD_LIVE_MAX_GROSS_LOTS`、USD 帳戶、完整持倉與掛單、當前報價和券商預估保證金。回應含本單情境停損、合計手數、預估保證金，不含帳戶全號。
- `POST /api/live/drafts/{id}/confirm`：由使用者再次按確認，帶 revision 與防重送 key；後端重新核對 LIVE 帳戶、持倉、商品、報價及上限，先持久記錄後只送一次。`GET .../status` 查回報；未知回報禁止盲重送；`POST .../cancel` 只取消未送出的 REVIEW 草稿。
- `POST /api/live/positions/{id}/close-draft`、`.../protection-draft`、`POST /api/live/pending/{id}/cancel-draft`：LIVE 市價平倉、修改保護與取消已送掛單皆走相同人工確認流程。LIVE 限價平倉拒絕，因 Open API 原生平倉不提供限價；不得用反向新單冒充。
- `/api/live/trading/*`：與下方 `/api/trading/*` 同格式的 LIVE 交易工具，只讀 LIVE 帳戶（交易連線未啟用時用唯讀連線），不需 trading 權限、不送單。`POST /api/live/drafts` 建立草稿時另存 LIVE 交易計畫（回 `plan_id` 或 `plan_record_error`），confirm／status 回報只附加到 LIVE 計畫。計畫存 `private/live_trade_plans.sqlite`、提醒存 `private/live_trade_alerts.sqlite`，DEMO 的列不會出現在 LIVE，反之亦然。`POST /api/live/trading/risk-size` 只用 LIVE 帳戶淨值反算手數。LIVE 提醒監控只在有啟用中的 LIVE 提醒時讀取 LIVE 行情，只評估 `environment=live` 快照。

本輪自動測試僅用合成資料，未提交 LIVE 真實委託。帳戶餘額為零或缺本機上限時只能讀取；條件提醒仍可在唯讀連線下建立，交易計畫則只在 LIVE 草稿成功建立時保存。詳見 `docs/PEPPERSTONE_LIVE.md`。

## 2026-11-04 獨立歷史看盤

- `GET /api/history/metadata`：loopback、no-store，啟動／檢查背景索引，回`{status:AVAILABLE|INDEXING|UNAVAILABLE,indexing,error,sources:[{id,label,first,last,count,quote_side,volume_basis}],first,last,earliest_year,built_at_utc,skipped_rows}`。時間為UTC秒；範圍以M5起點計，非全區間完整保證。不公開檔案路徑、hash或帳戶來源key。
- `POST /api/history/refresh`：同Origin／loopback限制，重新整理本機檔案索引；不下載行情、不呼叫模型或改交易狀態。回同metadata。
- `GET /api/history/bars?at=<UTC秒>&interval=5m|15m|1h&source=auto|reference|ctrader_demo&limit=600&direction=around|before|after`。日期2020至2099；limit10至1200。回`{status,bars,requested_at,interval,source,source_label,quote_side,volume_basis,available_range,anchor_time,shifted,has_before,has_after,gaps:[{from_time,to_time,seconds}],reason?}`。Bar的OHLC及可用量轉float僅供繪圖，未知volume欄位不輸出。範圍外回OUT_OF_RANGE；不足完整週期回EMPTY，不補棒。
- around從指定期間或之後第一完整棒定位；最新未完成的高週期定位到最後完整棒，`shifted=true`明示。before／after嚴格不含起點，用於分頁。每個視窗只有一個來源。
- SQL讀取coverage、週期範圍及bars採同一讀取交易，建庫提交原子切換；來源檔建庫期間改變則回滾，保留前次資料。
- 索引為私人`history_library.sqlite`，參考CSV與DEMO `history_native/`分開；M15/H1用Decimal彙整完整連續M5，不用缺棒拼成完整棒。讀取API不改engine游標、版本、帳戶、持倉或草稿，不觸發檢索或模型。

## 2026-11-04 本機交易員工具

本節全部沿用loopback／Origin檢查及`Cache-Control: no-store`，僅DEMO帳戶；缺帳戶讀取回UNAVAILABLE／空集合，寫入需10秒內CURRENT帳戶。帳戶身份由伺服器取得，不接受前端指定account key。金額／比例／手數為十進位字串。
唯讀試算與提醒的來源時間允許0.25秒前向時鐘誤差；5秒過期上限不變，不修改券商草稿／確認的有效性規則。

- `POST /api/broker/ticket-preview`新增`risk`：`status,reason,stop_loss_usd,stop_equity_pct,reward_risk_ratio,existing_positions_risk_usd,pending_orders_risk_usd,gold_total_risk_usd,gold_total_equity_pct,unprotected_positions,unprotected_orders,scope`。未知為null；不是損失上限。USD正淨值與PnL需10秒內，報價需5秒內。
- `POST /api/trading/risk-size`：`{draft:<原ticket-preview輸入>,risk_usd?:string,equity_pct?:string}`，預算二擇一。回`{status,reason,lot,actual_risk_usd,budget_usd,stop_equity_pct}`。可不填原lot；依合約min/max/step向下取整。只讀，沒有草稿或交易副作用；UI套用時再次試算。
- `POST /api/broker/drafts`增加選填`plan_note`（2000字）、`conversation_id`（80字）。原金融草稿／固定快照不含這兩個註記。核對成功另保存不可變原始證據，回`plan_id`或`plan_record_error`。保存失敗不虛稱成功，也不改送單權限。
- `GET /api/trading/plans?limit=50&offset=0`：`{status,items,total,limit,offset}`，summary不含完整盤面。`GET /api/trading/plans/{id}`含原draft/analysis/risk/charts與receipt；不輸出原始context bundle。只以本人帳戶快取刷新券商狀態；平倉證據不推定整筆淨ROI。
- `PATCH /api/trading/plans/{id}/review`：`{revision,note,adherence:UNKNOWN|YES|NO|PARTIAL,lesson}`；原理由／分析不改。版本衝突409，跨帳戶404。
- `POST /api/trading/plans/{id}/discuss`：原ClaudeSelection加`message,llm_enabled`；使用計畫保存的固定context，回原MarketReply／analysis_ref。只在使用者主動要求回顧時呼叫所選模型；沒有重查盤面或送單。
- `GET /api/trading/calendar?refresh=false`：`{status,events:[{id,name,time_utc}]}`；預設只讀官方快取，`refresh=true`是使用者主動更新。只保留CURRENT來源、精確未來時間與SCHEDULED事件。
- `GET /api/trading/alerts`：`{status,items,events,monitoring_note,monitor_running,monitor_error}`；同帳戶列表及通知。
- `POST /api/trading/alerts`：`{name,kind:PRICE|CLOSE_5M|EVENT,conversation_id?,field?:bid|ask,comparator?:GTE|LTE,threshold?:string,event_id?:string,lead_minutes?:int}`。PRICE／CLOSE需有效報價及價位級距；CLOSE僅Bid；EVENT時間只能由後端官方快取確認，不接受瀏覽器event_time。提前時間1至10080分鐘，提醒時點須在未來。
- `PATCH /api/trading/alerts/{id}`：`{revision,enabled}`；每次重新啟用產生新generation，舊事件過提醒時間拒絕。`DELETE /api/trading/alerts/{id}?revision=...`；版本衝突409、非本人404。
- FastAPI lifespan啟動一個唯讀監測worker；沒有active提醒時不抓行情。每代至多一個持久化事件，ACTIVE→TRIGGERED與通知寫入同一SQLite交易。只使用有效DEMO新報價／新完整五分棒，斷線、重啟、換帳戶或長缺口後先建立基準，不補漏觸價。事件不自動呼叫模型或送單。

私人資料庫為`private/trade_plans.sqlite`與`private/trade_alerts.sqlite`，不納入公開白名單。完整使用方式見`docs/TRADER_WORKFLOW.md`。

## 2026-11-04 即時SL/TP試算與背景草稿解讀

`POST /api/broker/ticket-preview`僅本機、no-store，只讀快取行情與商品規格，可排程唯讀保證金查詢；不建立、
取消或確認草稿，不呼叫LLM。body為`{side?:BUY|SELL|null,order_type?:MARKET|LIMIT|null,
lot?:string,limit_price?:string|null,sl?:string|null,tp?:string|null}`，字串最多30字元、
禁止額外欄位。未填完整回WAITING；過期／缺報價回UNAVAILABLE。價格、USD與百分率
全是後端Decimal運算的十進位字串。

AVAILABLE回`entry_price,quantity_oz,sl,tp,margin,quote_time_utc,conditional_on_fill,basis`。
SL/TP各回`{status,reason,price,pnl_usd,price_return_pct,margin_roi_pct}`，未設定UNSET，錯邊
INVALID_SIDE、數值無效INVALID。方向調整價差×盎司數為名目USD；方向調整價差
除擬進場價×100為價格報酬率。市價BUY用Ask、SELL用Bid；限價用指定價、假設已成交。
`margin={source:BROKER_EXPECTED|LEVERAGE_ESTIMATE|UNAVAILABLE,amount_usd,leverage,reason}`。
市價優先同帳戶／商品／數量／持倉狀態的cTrader ExpectedMargin（USD）；讀取不阻塞，
首輪尚未回覆／逾期／失敗時回退估算。快取有效期從請求起算5秒，單一待回覆、每秒至多1次，
不連動交易命令、日誌或草稿。回覆先核對account、volume及moneyDigits，再保留十進位精度。
重連／帳戶／商品／持倉變更不沿用舊值，LIVE不使用此橋接。
限價指定價、非USD帳戶或券商資料不可用時，按`GOLD_PREVIEW_LEVERAGE`計算
`進場價×盎司數÷槓桿`（USD）。預設200是試算假設，可於.env.local修改；不冒稱已核實商品槓桿。
各SL/TP的`margin_roi_pct=未四捨五入名目USD÷未四捨五入預估保證金×100`，
價格報酬率維持原公式，槓桿不另乘USD損益。槓桿非法／缺保證金不補0，仍保留有效價格報酬與USD。
佣金／隔夜費／滑價未扣，稱「預估保證金ROI」；非實際實現淨報酬。頂層舊`margin_roi_pct:null`
只為相容舊回覆保留，不代表SL/TP的值。歷史案例未有單筆保證金，仍只顯示價格報酬率。
這是顯示試算，不代替正式手數、限價、保證金或送單檢查。ExpectedMargin沒有指定限價欄位，
因此不把現價的券商估值套成限價的保證金。

前端的檢查DEMO委託先呈現原`/broker/drafts`程式結果與人工核對區，再以當次選定
provider/model/effort呼叫既有`/assistant/draft-chat`。只傳draft_id與解讀問題，後端
讀取原immutable快照；不抓新行情、不重新檢索、不改風險與草稿，不增加交易權限。
背景解讀不延長原30秒草稿有效時間、不擋人工核對。程式模式／模型未就緒不呼叫。
前端核對snapshot_id、as_of_utc及draft_snapshot/FROZEN；改欄位、換串、重查或取消後
的晚回覆不得覆蓋畫面。失敗保留程式檢查。若模型回覆產生新analysis_ref，已開圖表
在同一驗證快照下改綁新引用，維持重整還原。

## 2026-11-02 唯讀歷史分析與圖表還原

MarketReply新增可選analysis_ref（64位hex）及analysis_history_error。live-chat、
gold-chat、有效draft-chat與草稿analysis_reply會保存唯讀分析；失敗保留原回覆並明示。
GET /api/assistant/analyses/{analysis_ref}回傳同一份MarketReply，draft固定null，
不含草稿ID／確認key／提案。DELETE同路徑只移除該回覆；共享快照仍為本機cache。
兩路沿用僅本機存取與no-store。前端只有成功保存聊天刪除，才清理未共享的回覆引用。

既有snapshots/{snapshot_id}的charts、operations、outcomes、case-preview、case-review
資料讀取可由private/analysis_history讀回原始快照，不用新行情替換。reply和圖表ID均核對。
SnapshotStore.for_draft不使用這個歷史副本，過期或重啟後不恢復交易權限。
聊天schema3只保存文字、analysis_ref及有限圖表選擇，不序列化可執行委託。
舊schema1／2無引用者保留文字，不編造原圖表。資料僅留本機、不列入公開或私人案例匯出包。

## 2026-11-01 黃金知識與官方事件

GET `/api/assistant/macro-calendar?days=60`（1..60）僅本機可用，回固定Fed/BLS/BEA來源。
回傳status、snapshot_id、as_of_utc、coverage、sources狀態／fetched_at_utc，及events／news。
事件含topic、date、scheduled_at_utc（DATE_ONLY為null）、timing_precision、status、
freshness、source_url、actual/consensus/previous（本版全為null）、gold_relation。
gold_relation有title、mechanism、bullish、bearish、unknown、sources，均為條件式文字。

POST `/api/assistant/gold-chat` 使用DialogueFields及message、llm_enabled；provider／
模型選擇沿現有契約。不需要行情，回MarketReply的market_status=INFORMATION、
analysis_mode=gold_knowledge或macro_events、draft=null、macro_context／gold_relation／
knowledge_sources。明確委託指令不走此入口。來源失敗不填0，未涵蓋消息不稱無事件。

LiveChatInput新增include_macro（預設false）；工作台只在本次提問明確涉及消息／
事件時設true，一般盤面及委託不自動讀取。設true時先讀事件再抓
新報價，macro capture hash納入新snapshot_id並同步charts／case_comparison。
當次macro_context存於原bundle，之後不以新資料更新舊快照。原檢索／委託權限不變。
事件時間範圍在後端依Asia/Taipei篩選，先篩主題再截斷；回requested_window與
selection_status，空範圍不是證明市場無重大事件。程式快取存private/macro，不公開。

## 2026-10-31 本機供應商逐請求選擇

GET `/api/assistant/status?provider=codex|claude_code|program|openai_compatible` 查所選
供應商的本機能力，不推論。Codex回傳本人帳戶的`models`（id、label、efforts、
default_effort）、`model_options`、reason；不回傳帳戶身分或token。
本機分析／案例解釋／對話請求可帶`provider`；Codex另用`codex_model`、`codex_effort`，
由後端驗證能力清單，不把Claude的sonnet等別名送給Codex。舊model／effort仍供Claude使用。
所有LLM請求仍需既有request opt-in／去識別摘要／數字驗證；供應商切換不修改伺服器環境。
`program`不呼叫模型；未就緒不偷偷切換付費供應商。公開Pages不具本機CLI能力。

## 2026-10-31 本機預設tick活躍度條件

正式CaseStore的context_contract_v1追加tick gate，comparison.ruleset=`context_tick_activity_v2`。comparison.tick_volume有enabled、limit（十進位字串2）、query_status／query_reason／query_relative及retained_rows；原vol_ratio仍指價格波動。完整四軸通過列先按相對tick量差距≤2倍篩選，再去重及取五例，原排序分數不加權。context_passed_rows為量篩前列數，passed_rows為篩後列數，total及結果分布為最終完整去重池。
2026-12-15：LIVE查詢（`/api/live/cases`、`/api/live/assistant/chat`）因歷史tick參考來自DEMO報價源，不做tick比對：comparison.tick_volume為`enabled=false`、`skipped=true`、query_status=`SKIPPED`、query_reason=`LIVE_SOURCE_DIFFERS`，ruleset=`context_price_v1`；其餘情境條件照常，case_comparison.tick_volume同樣帶`skipped`並加fact `history.tick_volume_skipped`。DEMO不變。

每例tick_comparison={passed,reason,multiplier,query_relative,case_relative,limit}的比值皆十進位字串，不含來源指紋。case_comparison新增tick_volume、每例tick_activity與第五個metrics.key=tick_ratio。query／歷史來源或連續21棒不足時不靜默退回舊結果，明示不可比較原因。來源hash只留worker IPC及內部query_snapshot，不出公開snapshot、API或LLM。新快照hash納入ruleset。研究直接ContextIndex無store保留不含量能基準；公開Pages未改。

## 2026-10-30 已知持倉參考走勢摘要（本機）

`charts.cases[].holding_observation` 是隨原分析快照凍結的程式結果，不重排案例，不改原單價格報酬或固定5／30／60分鐘情境。欄位：`status:'AVAILABLE'|'PARTIAL'|'INSUFFICIENT'|'UNAVAILABLE'`、reason、basis=`REFERENCE_COMPLETE_BARS_WITHIN_HOLDING`、scope=`OBSERVED_REFERENCE_BARS_ONLY`、source／clock_status／alignment／side、anchor_time／anchor_price／last_bar_end、bars_used／expected_closed_slots／missing_closed_slots、reference_return_pct、observed_mae_pct／observed_mfe_pct、observed_mae_per_oz／observed_mfe_per_oz。價格／百分比為Decimal字串，未知null；計數／UTC秒為數值。

僅完整持倉來源可用（execution AVAILABLE／FULL_HOLDING／WHOLE_REFERENCE_HOLDING）才計算。固定錨點為 `ceil(reference_open/300)*300` 的完整五分鐘棒開盤價，必須實際存在，不移到較晚棒；只選 `bar.time>=anchor_time` 且 `bar.time+300<=reference_close` 的已知完整棒，原資料每棒也須不晚於查詢截止。非整棒進出場的邊界棒不參與，沒有完整棒回INSUFFICIENT，不補0。這個錨點不是原券商成交價，不計實際單筆MAE／損益或保證金ROI。

AVAILABLE僅表示該可觀察完整棒窗口沒有五分鐘日曆槽缺口，並非原單全程／原券商時間已核實。PARTIAL表示窗口有休市或來源缺口，數字只代表已知棒的觀察極值，不能宣稱未知缺口的全程最大值；觀察段收尾是最後一根已知完整棒收盤。BUY／SELL方向調整由程式Decimal計算，順向／逆向幅度皆非負，收尾可正可負。scope與UNKNOWN／PROJECT_REFERENCE始終保留。

既有`case-review`只把原快照最多五例的持倉觀察加入匿名facts模板；精確數值僅放本機values，外部writer拿到定性basis及占位符，不含原始K棒、實際時間／價位／ID。持倉數字引用的每個空白行分隔段落都須含對應 `{{cN_observation_basis_state}}`，否則整次改程式說明並回invalid_grounding，不重試供應者。圖像依舊只有進場前，不用它聲稱驗證持倉後續；LLM不得自行計算或編造順序。引用檢查不等於全面自然語言真實性驗證。指定case_ref時，圖像配置／完整性預檢失敗仍回三段程式摘要及可選`notice`，前端保留該原因。

## 2026-10-30 完整持倉參考行情（本機）

既有 `charts.cases[].execution` 新增 `mode:'FULL_HOLDING'`，`bars` 為進場所在棒至出場所在棒之間來源可用、完整觀測五分鐘的K棒，`close_bars:[]`。中間可能有休市或資料缺口，不插值、不補零；缺首尾任一參考棒仍回 `UNAVAILABLE`，不以最近棒代替。原進出價報酬、markers 與 `PROJECT_REFERENCE／UNKNOWN` 不變；進出場及每根棒結束都不晚於查詢截止。

可選 `coverage:{scope:'WHOLE_REFERENCE_HOLDING'|'ENDPOINT_WINDOWS',calendar_slots:number,available_bars:number,gap_slots:number}`。`calendar_slots` 是首尾含端點的五分鐘日曆槽數，`available_bars` 是本次返回的去重來源棒數，差值 `gap_slots` 含休市／來源缺漏，首尾模式時也含刻意未展開範圍，不能解讀成開市漏資料率。scope表示請求／展示範圍，不宣稱連續觀測。完整範圍最多17,280日曆槽（60日顯示效能界線，非檢索門檻）；超限保留 `SEPARATE_CLOSE` 首尾模式及ENDPOINT_WINDOWS。

本機離線 `python -m scripts.build_execution_history` 另建 `private/case_execution_bars_v2.json`，不覆蓋v1或原始CSV。runtime初始化時優先v2，核對cases／profiles／bars／alignment四來源SHA及窗口；v2不存在才用v1，存在但失配時不靜默降級。來源變動仍拒絕，舊分析快照保留原資料，不回填新棒；服務重啟後舊快照409需重查。沒有新外部API路由；後續與原單結果不參與排名，也不自動加入LLM圖像／文字payload。

## 2026-10-30 模型／思考程度與預設自動解讀

本機UI依使用者新指示不再顯示啟用checkbox；送出問題／要求分析時傳`llm_enabled:true`（案例分析`enabled:true`）。既有API旗標省略仍為false，舊回放自動摘要與DEMO確認不變。不是每tick呼叫。

`LiveChatInput`、`DraftChatInput`、`CaseReviewInput`新增可選`model:'sonnet'|'opus'|'haiku'`與`effort:'low'|'medium'|'high'|'xhigh'|'max'`。非法字串422，非Claude服務收到這些覆寫亦422。省略時用服務預設；每請求局部傳遞，不寫process env。status另提供`model_options,effort_options,default_effort`。前端未確認provider時不傳Claude欄位。

模型回覆保留`model`（請求的模型別名）及`requested_effort`，是原請求設定，不宣稱管理政策下的effective effort已獨立核實。舊回覆／原快照不因目前選單改變；聊天紀錄以文字保留。CLI timeout預設120、允許1–150秒；聊天fetch上限180秒。新詳細說明見`docs/model_controls_20261030.md`。

## 2026-10-30 官方 Claude Code 本機文字 provider

`GOLD_LLM_PROVIDER=openai_compatible|claude_code`；未設定保留原HTTP服務，非法值拒絕啟用。`GET /api/assistant/status` 保留原本機／no-store規則並新增 `provider,provider_label,reason,supports_vision`。Claude 的 configured 代表官方CLI已安裝且唯讀登入探測成功；enabled還需GOLD_ENABLE_LLM=true，不保證額度／模型回覆。探測不發起模型推論，最多快取10秒，不回帳號、token或原始CLI輸出。舊HTTP模式configured仍只是有key，不保證授權。

Claude reason包含`ready,authentication_required,cli_not_installed,cli_probe_failed`。前端保留request opt-in，未啟用不呼叫模型；`claude_market_analysis`／`claude_case_review` 為Claude成功解讀的新provider，原Groq值保留。共同引用／占位符核對與partial_grounding不變，程式降級仍為HTTP200。新增安全錯誤status：`cli_not_installed,cli_unavailable,busy,unsupported_image`，以及原authentication_failed／rate_limited／timeout／invalid_response等。

第一版Claude只接受文字。`image_url`回unsupported_image且不推論；前端依supports_vision=false停用送圖，仍可本機預覽。訂閱模式走使用者官方CLI登入、不需要GOLD_LLM_API_KEY，不自提OAuth token；空工作目錄／safe-mode／無工具MCP／無session持久化。模型從既有後端接收受限摘要，無券商工具或委託權限。啟動切換、環境與實際驗收範圍見 `docs/claude_local_adapter_20261030.md`；公開Pages Groq Worker不變。

## 2026-10-27 後續5分鐘與統一圖表（本機更新）

中檔thresholds現為.25/.50/.12/2；末段准入與score正規化分母同步，舊凍結研究不覆寫。`outcome_analysis.cases[].horizons/scenarios`及快照outcomes現在都含`5`,`30`,`60`，5分鐘為首根完整五分棒（1根）。離線側檔method升為`case_forward_outcomes_v2`，舊v1不冒充提供5分鐘，需重建。

charts端點仍只含進場前query／cases；前端另讀同一快照outcomes，以同ref、同期間接歷史後續。後續K線不寫回query或檢索特徵。切換只顯示目前request key的資料；回傳快照／案例／期間不符即拒絕。圖表可顯示歷史未來，但查詢盤面未來保持空白。


## 2026-10-27 歷史後續情境與本筆草稿風險（本機）

`POST /api/assistant/live-chat` 可加 `draft:{side?,order_type?,lot,limit_price,sl,tp}` 與 `input_revision:int|null`；欄位沿ConversationDraftInput、extra forbid。`POST /api/broker/drafts` 可加input_revision，建立委託後以同一報價與欄位保留分析。下單確認／版本／防重送權限不變。分析快照fingerprint加草稿六欄與input_revision／合約大小，防止相同行情的不同草稿共用舊風險。

MarketReply新增 `outcome_analysis:{status,draft_risk,input_revision,matched_cases,displayed_cases,basis:'DISPLAYED_CASES_ONLY',cases:[{ref,horizons:{'5':HistoricalSummary,'30':...,'60':...},scenarios:{'5':Scenario,'30':...,'60':...}}]}`。matched_cases仍為完整檢索池去重數，後續僅呈現最多五個展示案例，沒有全池後續分布宣稱。後續本身不參與檢索；中檔末段容忍的後續微調見本檔最上方，公開Pages未同步。

HistoricalSummary含status/reason/minutes/anchor_time/end_time/source/basis/side/change_pct/mae_pct/mfe_pct/clock_status/alignment，無bars。錨點為`ceil(case_as_of/300)*300`首根完整五分棒開盤，不是原成交價；固定1、6或12根連續棒、observed_minutes=5且OHLC合法才可用。change_pct依BUY／SELL方向調整，mae_pct／mfe_pct非負；所有百分比、價格、金額以有限十進位字串傳輸，未知null、不補0。source為HistData BID；PROJECT_REFERENCE／UNKNOWN維持。每個觀察期end_time都須不晚於查詢截止；尚未完整發生回NOT_YET_KNOWN，不回傳該期bars與指標。

`draft_risk`含status（AVAILABLE／INCOMPLETE／INVALID／UNAVAILABLE）、reason、side、lot、order_type、entry_price、quantity_oz、contract_units_per_lot、stop_price、target_price、stop_loss_usd、reward_risk、conditional_on_fill、scope:'THIS_DRAFT_ONLY'、currency:'USD'、assumption。券商合約規格缺失不假設100oz；市價採同快照Ask(BUY)/Bid(SELL)，限價採指定價並明示假設已成交。停損距離名目損失不保證成交損失，未含成本／既有持倉／保證金。

Scenario含status（AVAILABLE／UNAVAILABLE／SIDE_MISMATCH）、reason、end_pnl_usd、mae_loss_usd、mfe_profit_usd、stop_nominal_loss_usd、touch_state/touch_label、first_touch_minutes、gap_at_first_touch、executed_pnl_usd:null、conditional_on_fill、path_basis:'RETURN_PCT_REBASED'、mae_basis:'FULL_PATH_WITHOUT_EXIT'。以完整歷史百分比路徑平移到本筆擬進場價、乘券商盎司單位；最大逆向損失是在未套退出的完整路徑，不是已觸發停損後損益。SL／TP觸價只依OHLC判定STOP_FIRST／TARGET_FIRST／BOTH_SAME_BAR／NEITHER／NO_LEVELS；同棒先後未知、跳空不假定可於SL成交。討論方向與草稿不同不投射；沒有匹配案例仍保留盤面及draft_risk。

`GET /api/assistant/snapshots/{snapshot_id}/outcomes?case_ref=案例甲&minutes=5|30|60`：與其他快照路由相同loopback client／Host／Origin限制、成功no-store。只讀原快照選中ref；未知ref404、minutes其他值422、失效／重啟409，不刷新行情或案例。回 `{snapshot_id,case_ref,query_as_of_utc,history,scenario}`；history額外含anchor_price與已收bars（OHLC轉float僅繪圖）。不得回傳case ID、帳號、檔名或私密路徑。圖表手動展開、5/30/60切換與案例選擇均固定原分析。

私人`case_forward_outcomes.json`由`scripts/build_case_outcomes.py`離線建立；來源沿candidate sidecar的同一CSV，cases／profiles／bars三個SHA綁定，runtime檔案異動重驗。缺檔／失配／不完整保留MISSING／STALE／GAPPED_WINDOW／INCOMPLETE_MINUTES等原因。本輪全10887 profiles建置，非獨立交易數。

LLM新增`history.outcome`與`draft.risk`事實模板、token及定性basis；精確價格／手數／損益保留本機代入。模型不得計算、選例、改草稿／確認委託或把事後觀察當預測。數字或引用不通過驗證時回程式摘要，不重試供應者。多週期程式fallback逐段驗證，模型敘事段數上限不變。

## 2026-10-23 即時量能（本機）

原生技術盤面各週期新增`volume_activity:{status,last,mean20,ratio,baseline_count,relation}`；數量／平均／倍率皆十進位字串或null，relation為ABOVE／BELOW／EQUAL或null。status為AVAILABLE／INSUFFICIENT_HISTORY／GAPPED_BASELINE／UNKNOWN_VOLUME／ZERO_BASELINE。最後21根已收棒需連續；ratio=末根tick量／此前20根均量，形成棒排除。真實0保持0，均量0不除。

即時助手evidence新增`f5.volume`／`f15.volume`／`f1.volume`，values為各前綴的`_volume_count`、`_volume_mean`、`_volume_ratio`、`_volume_window`、`_volume_state`、`_volume_note_state`。缺值在解讀ledger中以「未提供／無法計算」呈現，數值API仍null。模型只用token與程式關係，後端凍結後代入原值。range事實保留價格／ATR，量問題另選volume。前端量能區標明券商tick量與均量定義。未增加送單權限或檢索特徵；公開Pages未部署此更新。

## 2026-10-22 聊天案例操作明細與未知回報補強（本機）

`GET /api/assistant/snapshots/{snapshot_id}/operations?case_ref=案例甲`：本機client／Host／Origin限制、成功no-store。case_ref限原快照選出的別名（1..64字）；未知別名404、快照過期或不存在409，不回退讀新資料。回傳 `{snapshot_id,case_ref,as_of_utc,clock_status:UNKNOWN,source:trader_history,status:AVAILABLE|UNAVAILABLE,representative,rows,provided_rows,displayed_rows,reported_total,truncated,coverage,limitations}`。

`representative`為該案例代表單筆 `{side,action,lot,entry,exit,profit,currency,...}`。`rows`最多100筆，每筆 `{index,side,lot,entry,exit,profit,currency,result,role,ordering_uncertain}`；金額皆有限十進位字串或null。每列幣別只讀本列，不繼承代表單筆的USD；unknown不補0，不提供群和。coverage為VISIBLE_ONLY（僅來源可見，不保證完整帳戶）、PARTIAL（缺漏／截斷）、COUNT_CONFLICT（記載筆數與序列衝突）。原始帳號／來源檔／case ID不在此輸出。

操作資料於live-chat／DEMO草稿原分析建立時，從選出案例的來源可見序列製成白名單並凍結；存在SnapshotStore的獨立operations欄位，不加入context.facts或外部模型資料。讀取明細不再讀行情／案例／檢索，不改案例排序與時間界線。

`POST /api/broker/drafts`及新進場confirm新增耐久日誌檢查：同帳戶有UNKNOWN／未辨識回報時回409，禁止用另一份草稿／重開頁面／重啟程序繞過；confirm在SQLite寫入交易中再次檢查。相同草稿及相同防重送key仍只查原結果。兩個明確不同帳戶不互相阻擋；舊紀錄無法證明帳戶時保守阻擋不明回報。已接受、部分成交與已辨識終態不是UNKNOWN，不能因此把已接受限價稱為成交。畸形回報（含status的null／陣列／物件）保存為UNKNOWN並供核對，不自動重送。

## 2026-10-22 聊天共用委託與固定圖層（本機）

`POST /api/assistant/interpret`：loopback client／Host／Origin限制及no-store；body `{message:string(1..1500),draft?:{side?:BUY|SELL|null,order_type?:MARKET|LIMIT|null,lot?:string,limit_price?:string,sl?:string,tp?:string},analysis_side?:BUY|SELL|null,input_revision?:int>=0}`；draft各字串最多30字，禁止額外欄位。純程式解析，不讀報價／模型／券商，不建立後端草稿。回傳 `{intent:DISCUSS|PREPARE|EDIT|CLARIFY|UNSUPPORTED,analysis_side,patch,proposal,message,missing_fields,input_revision}`。patch僅明確欄位、SLTP null表清空；proposal需使用者另按套用；前端必須比對input_revision，假設／澄清不可改欄位。沒有方向不能因API舊預設BUY而查案例，首頁以include_cases=false分析。

`POST /api/broker/drafts`增加 `analysis_reply`（與analysis_snapshot_id／asof一致的程式解讀、FROZEN）。仍只讀一次市場快照；不因產生解釋再次查市場／案例，不呼叫外部模型，不改確認權限或期限。

`GET /api/assistant/snapshots/{id}/charts`增加 `analysis:{as_of_utc,frames:{5m,15m,1h:{bars,layers,quality}}}`。bars最多90已收棒數值座標；layers為程式 `{id,kind:line|region|marker,label,price?,time?,start_time?,end_time?,high?,low?}`，價格字串、UTC秒；不是模型圖上建議。quality保留原生缺棒／不足／過期資訊。原query／cases雙週期60／20窗口保持。缺快照409，不用新行情代替。

`case_comparison.cases[]`增加僅本機展示的 `representative:{result:WIN|LOSS|FLAT|UNKNOWN,profit:string|null,currency:string|null,currency_stated:boolean,side,action,lot:string|null}`；是代表單筆，不是群和。`case_comparison.distribution:{total,wins,losses,flat,unknown,basis}`使用完整通過去重池；矛盾或缺值為null。新增原值不進模型facts；既有去識別化模型資料契約不變。


## 2026-10-22 即時盤面對話（僅本機）

`GET /api/assistant/status`：沿用 loopback client／Host／Origin 檢查、`Cache-Control:no-store`。回傳 `configured:boolean,enabled:boolean,model:string,provider,provider_label,reason,supports_vision,source:'ctrader_demo_xauusd',read_only:true`；不回金鑰，不發起模型推論。HTTP的configured只表示後端已設定key；Claude則作官方CLI唯讀登入探測，均不保證可用額度。

`POST /api/assistant/live-chat`：同一本機限制、no-store。body `{message:string(1..1500),llm_enabled?:boolean=false,previous_questions?:string[0..4](每項<=600),side?:'BUY'|'SELL'='BUY',include_cases?:boolean=true}`，禁止額外欄位。每次只取得一次券商串流快照；include_cases=true且有效即時報價時，從同份已收棒檢索情境案例。false不執行案例檢索。stale不呼叫外部模型。

回傳 `{message,provider,llm_status,model,source,market_status,as_of_utc,quote_time_utc,sections:[{title,text,fact_ids,source?:'model'|'program'}],evidence:[{id,text,values}],followups:string[],draft:null,snapshot_id,query_as_of_utc,analysis_mode:'live'|'draft_snapshot',case_comparison:null|object}`。provider為`groq_market_analysis`、`claude_market_analysis`或`local_market_rules`；llm_status包括`ok,partial_grounding,not_requested,market_unavailable,read_only,invalid_grounding`及既有模型錯誤狀態（disabled、timeout、expired_key、authentication_failed、rate_limited等）。部分段落被替換時必須標記partial_grounding，不能稱全部是模型產生。程式降級仍是HTTP200，輸入錯誤422、本機存取拒絕403。

`case_comparison`：`{status,label,reason,method,side,snapshot_id,query_as_of_utc,query_state:{event,tail_direction},counts:{eligible:int|null,passed:int|null,displayed:int},cases:[{ref,case_id,metrics:[{key,label,actual:decimal_string|null,tolerance:decimal_string|null,unit,passed:bool|null}],event,tail_direction,similarities:string[],differences:string[]}],rejections:[{key,label,count}]}`。五個status為PASSED／NO_RULE_MATCH／NO_COMPARABLE_CASES／UNCERTAIN_EVENT／INSUFFICIENT_DATA。cases最多五組，case_id只供本機連結，不送Groq；外部facts只含前兩組別名與程式比較事實，不含逐筆成果／識別欄位。actual為距離或倍率，非機率。未通過次數按列、可重複；counts不可混用。

`POST /api/broker/drafts`加回傳`analysis_snapshot_id,analysis_as_of_utc`，原確認版本／idempotency／30秒期限不變。`POST /api/assistant/draft-chat` body `{draft_id:string(1..64),message:string(1..1500),llm_enabled?:boolean=false,previous_questions?:string[0..4]}`，禁止額外欄位；只讀該草稿原分析，不重新讀行情／檢索。回傳同上但analysis_mode=draft_snapshot、market_status=FROZEN、draft=null。FROZEN指歷史快照，不表示原報價一定有效；原資料不足仍回market_unavailable且說明當時缺資料。沒有確認送單權限。

`GET /api/assistant/snapshots/{snapshot_id}/charts`：回`{snapshot_id,query_as_of_utc,source,query:{'5m':OHLC[],'1h':OHLC[]},cases:[{ref,as_of_utc,clock_status:'UNKNOWN',alignment:'PROJECT_REFERENCE','5m':OHLC[],'1h':OHLC[]}]}`。只含決策前60／20根，價格float僅供繪圖；未知量不補零。原始案例ID不在此圖表回應。快照最多32份、TTL20分鐘，過期／被釋放／服務重啟409，不換新盤面。上述新路由均loopback client／Host／Origin＋no-store。

`GET /api/assistant/acceptance/{filename}`：同一本機限制；只提供固定index.html與D01–D10 PNG十日圖集，其他名稱404。不提供任意private檔案、CSV／JSON／雜湊清單。此為離線凍結回看，非本輪十次即時行情。詳細見`docs/case_assistant_integration_20261022.md`。

`evidence.text`是帶占位符的程式事實，`values`是精確十進位字串或明確缺值文字。Groq只接收選定事實模板、token名稱及程式算好的關係／動能判讀，不接收原始帳戶、憑證或逐筆案例；回覆經已提供事實ID、占位符及部分宣稱檢查後，程式才填回原值。evidence並非所有語意都驗證的保證。原生5m／15m／1h完整指標只用已收棒，報價須五秒內；唯讀解讀容許來源時鐘領先本機最多100毫秒，但不得跨入下一個五分鐘已收棒邊界。券商執行檢查不變。舊棒／無行情明示原因，不用回放代替現在。詳細流程見`docs/live_market_assistant_20261022.md`及本輪case_assistant_integration文件。

## 2026-10-22 形成中繪圖串流與 DEMO 平倉

`GET /api/broker/chart-stream?interval=5m|15m|1h`：loopback Host／Origin、no-store、text/event-stream；最多每250ms一個`data:`完整展示快照，未變更送註解keepalive。沿用bars回應並加`closed_only:false,forming_status:CURRENT|WAITING,price_basis:BID,volume_basis:observed_bid_updates,forming:null|{bar,pending_bars,updated_at_ms,partial,price_basis,volume_basis}`。形成中bar為UTC開始秒OHLC及本機接收量，只供繪圖；pending_bars亦是待原生棒覆蓋的觀測值。原`/broker/bars`與檢索query_snapshot仍closed-only，沒有形成中資料。

`POST /api/broker/positions/{position_id}/close-draft`：建立全量平倉草稿，僅DEMO且須有效帳戶／交易權限／5秒內報價。回應`intent:CLOSE,action:CLOSE,position_id,side`（原部位方向）、`lot`（全部剩餘）、`price`（BUY取Bid／SELL取Ask）、revision／expires_at_utc／explanation。使用既有`/broker/drafts/{id}/confirm|cancel|status`；confirm帶revision與idempotency_key，先持久記錄再送ClosePositionReq。status新增`intent,position_id,status_observed_at_utc`；activity提交行新增intent，畫面須分辨平倉與新進場。未知／接受／部分成交的同帳戶同部位平倉禁止跨草稿重送，FILLED等待更新帳戶快照。詳見`docs/live_candles_and_close_20261022.md`。公開Pages未開私人券商API。

## 2026-10-21 本機 DEMO 帳戶與交易紀錄

`GET /api/broker/activity?limit=50&offset=0`：只讀、loopback Host／Origin 限制、no-store；limit 1–200、offset 0–1000000。回應 `source=ctrader_demo_xauusd,environment=demo,connection_status,account_scope,updated_at_utc`；`submissions={items,total,offset,limit,has_more}` 是 SQLite 提交紀錄；`broker_orders`／`broker_deals` 為 `{status,items,has_more,from_utc?,to_utc?,updated_at_utc?}`，各限最近30天500筆。status CURRENT／LOADING／UNAVAILABLE／STALE；本機提交 status 與券商訂單進度同既有契約。未知不重送；列表不回傳 idempotency key、account_key 或憑證。

行情快照 account 新增 `net_unrealized_pnl,xau_net_unrealized_pnl,pnl_status,pnl_updated_at_utc`；positions 新增 `lot,opened_at_utc,gross_pnl,net_pnl`，保留 entry/sl/tp；財務值皆字串或 null。PnL 狀態 CURRENT／LOADING／INCOMPLETE／UNAVAILABLE／STALE。淨值與損益須同時通過連線、帳戶及損益新鮮度檢查才顯示；逐倉回覆須屬同一帳戶快照世代。各類歷史與回放來源分開，詳見 `docs/broker_account_workspace_20261021.md`。公開 Pages 未接此私人 API。

## 2026-10-21 本機情境相似規則更新（優先於下方歷次契約）

本機私人案例 `GET /api/cases`、回放草稿及對話查詢預設 `context_contract_v1`；`GET /api/broker/cases?side=BUY|SELL&method=context_contract_v1` 及 `POST /api/broker/drafts` 的 `retrieval_method` 同樣預設此法。可明選 `dual_path_structure_v1`／`path_indicator_pattern_v1` 作對照。完整規格見 `docs/context_rules_product_20261021.md`。公開Pages仍維持既有靜態混合法，本輪未發布。

新增 `rule_status`: `PASSED|NO_RULE_MATCH|NO_COMPARABLE_CASES|UNCERTAIN_EVENT|INSUFFICIENT_DATA`。`similarity_sufficiency=RULE_PASSED` 只代表通過固定試驗條件，人工校準仍false；其餘無通過回NO_MATCH，資料不足回INSUFFICIENT_DATA。資料不足保留 `query_status=insufficient` 和 `query_reason`，即使券商行情本身已就緒也不能覆寫。空但資料可用時 `candidate_market_unavailable_reason=null`。

`comparison` 新增 `thresholds={d5:0.25,d1h:0.50,dtail:0.12,vol_ratio:2}`、`query_event_stage/label`、`query_tail_direction`、`eligible_rows`、`passed_rows`、`passed_unique`、`rejections`、`first_rejection`、`rejection_labels`。拒絕可重疊計數，`first_rejection`才是每筆只計第一個原因。`total`為全部通過且去重池，歷史損益分布只取此池，每次最多展示五筆。

案例新增 `retrieval_method`、`event_stage/label`、`query_event_stage/label`、`tail_direction`、`query_tail_direction`、`tail_path_distance_pct`、`context_check={passed,score_max,score_sum,thresholds}`；保留 `path_distance_pct`、`hour_path_distance_pct`、`volatility_ratio`。路徑差是百分點，波動是較大／較小倍率，分數非機率。草稿確認、防重送及交易權限不改。API仍用十進位字串傳財務金額；float僅用無單位差距與排名。


## Optional public Groq explanation proxy (2026-10-13)

This Cloudflare Worker is separate from the local `/api` contract. When configured, Pages may POST `/explain` with `{message,facts,token}` after explicit visitor opt-in and Turnstile verification. It returns `{message,provider:"groq_explanation"}`. `facts` contain the synthetic replay snapshot and aggregate counts from the public real-case retrieval; they exclude per-case rows and credentials. The Worker validates the Turnstile token with Siteverify, checks hostname/action, and keeps `GROQ_API_KEY` / `TURNSTILE_SECRET_KEY` in Worker secrets. The response is display-only: it cannot create or confirm drafts, change similarity results, or execute orders. If absent or unavailable, `/chat` remains the local deterministic browser implementation. See `groq-proxy/README.md`.

All amounts/prices/lots are decimal strings. OHLC plotting is numeric. REST base /api. Errors JSON {detail: string}. Modes replay and broker_demo. Synthetic demo is clearly named, private imported data source is labelled.

## Local cTrader DEMO market, retrieval and confirmed orders (2026-10-20)

All `/api/broker/*` routes accept loopback clients and approved local origins only. GET responses use `Cache-Control: no-store`. One DEMO SDK child owns market subscriptions and the confirmed order command channel. Credentials and account ID remain server-side. The browser's global quote bar polls every second; the closed-candle chart polls every 15 seconds. `CURRENT` requires a live connection and recent source timestamp; cached quotes/bars become `STALE` on disconnect. Outside market hours, the last tick may age out.

- `GET /api/broker/market` → `{source:'ctrader_demo_xauusd',environment:'demo',connection_status,token_scope,order_connection:boolean,symbol:{lot_size_cents,min_volume_cents,max_volume_cents,step_volume_cents,digits,trading_schedule:{time_zone,intervals:[{start_second,end_second}]}}|null,quote:{status,bid,ask,source_time_utc,age_seconds},account:{status,balance,equity,currency,positions,pending_orders,all_positions_count,all_pending_orders_count,updated_at_utc}|null}`. `order_connection` requires DEMO, TRADE scope, symbol metadata, current account and tick. The schedule is broker-provided XAUUSD weekly trading sessions; interval seconds are measured from Sunday 00:00 in `time_zone`. Prices, money, and volumes in the account payload are decimal strings. The two position/order lists contain XAUUSD only; counts cover all symbols.
- `GET /api/broker/bars?interval=5m|15m|1h` → `{source,environment:'demo',status,interval,closed_only:true,bars:[{time,open,high,low,close,volume}]}`. `time` is UTC Unix seconds. A forming candle is excluded. OHLC are numeric plotting coordinates, not order prices.
- `GET /api/broker/quote` is a compatibility view of the same cached quote; it does not open a second SDK connection.

`GET /api/broker/cases?side=BUY|SELL` uses the latest cTrader DEMO source timestamp as the query clock, requires the latest closed 5m bar and 5m/15m/1h observed-bar windows, then calls the same `path_indicator_pattern_v1` ranker. A timestamp gap is allowed only when every missing minute is outside the broker-provided XAUUSD weekly trading sessions in the broker's time zone; no candle is synthesized. Missing bars while the market is scheduled open, unknown schedule zones, forming bars and stale bars return an explicit unavailable reason. It returns the normal retrieval object plus `query_source`, `query_as_of_utc`, `query_status`, `query_reason`; no replay or TradingView candle is substituted. `GET /api/broker/cases/{id}` returns the mature historical case detail under the same local guard. Historical reference-clock status stays `UNKNOWN`; rank remains `UNCALIBRATED`.

`POST /api/broker/drafts` accepts `{side,lot,order_type:'MARKET'|'LIMIT',limit_price,sl,tp}` and returns a DEMO `REVIEW` draft with broker-derived lot size and USD nominal risk. It requires a current tick no older than five seconds, current DEMO account, TRADE scope and symbol volume rules. No order is sent at this step. `POST /api/broker/drafts/{id}/confirm` accepts `{revision,idempotency_key}`; it rechecks the account, symbol and quote and rejects expired (30-second) or changed drafts. It durably records one submission before forwarding to the DEMO SDK. Response status is `ACCEPTED`, `FILLED`, `PARTIALLY_FILLED`, `REJECTED` or `UNKNOWN`; accepted is not equivalent to filled, and an unknown result is never auto-retried. `GET /api/broker/drafts/{id}/status` queries the latest in-process broker event or durable record. `POST /api/broker/drafts/{id}/cancel` cancels a `REVIEW` draft only, not a live pending order. Market SL/TP is sent as distance from proposed entry and may shift with actual fill; LIMIT SL/TP is absolute. Live-account endpoints are never used.

The public static Pages build has no broker routes or credentials. It embeds a clearly attributed TradingView OANDA price widget and retains synthetic replay queries. The legacy `/api/drafts` and `/api/state` routes remain replay-only, even if `mode='broker_demo'`; the separate `/api/broker/drafts` flow is the only DEMO order path. External reference charts never enter either similarity rank.

- GET /api/state → {mode,version,clock,data_source,broker_connected:false,llm_enabled:false,quote:{bid,ask,time},account:{balance,equity},positions:[{id,side,lot,entry,sl,tp,pnl,opened_at}],pending_orders:[{id,side,lot,limit_price,sl,tp,created_at,action,status:'PENDING'}],orders:[{id,side,lot,price,status,time,action,pnl}],market:{change_pct,range_pct,high,low,ma20,ma60},data_quality:[string]}
- GET /api/bars?interval=5m|15m|1h&focus=optional_order_id → {bars,markers,source,interval,focus,analysis}. Unknown focus returns 404. GET does not advance time or alter positions.
  - bars: complete closed OHLCV only. Default latest250; focused view includes selected entry/exit plus100 bars before (enough for MA60) and40 after if already known, possibly more than250 for long holds.
  - new markers: {id,position_id,action,time,executed_at,price:decimal_string,time_precision:'snapshot'|'bar',position:'belowBar'|'aboveBar',color,shape,text}. price is execution price; time anchors to last available CLOSED candle at the event (boundary uses just-closed candle). executed_at is original replay timestamp. Higher frame forming candles are never fabricated. time_precision=bar for OHLC stop/target triggers, not precise execution seconds. Legacy case markers without price may retain aboveBar/belowBar.
  - focus: null or {selected_id,order_ids,orders,pairing:'linked'|'open'|'unavailable',note}. New fills and exits carry position_id. Old exits missing this key are not guessed. Other orders inside the visible window can still appear, selected prices have reference lines.
  - analysis: current replay snapshot, even when focusing OLD trades: {interval,count,last_closed_at,rsi14,macd_line,macd_signal,macd_histogram,atr14,boll_lower,boll_middle,boll_upper,source_volume_ratio,levels,definitions}. Financial values are decimal strings, missing values null. Wilder14 RSI/ATR; SMA-seeded EMA12/26/9 MACD; population-SD Bollinger20×2. Source volume ratio is latest source volume / prior20 average, not global volume.
  - levels: candidate supports/resistances from120 closed bars, strict local pivots with2 closed bars on each side; same-kind pivots merged within max(ATR14/4,0.20), nearest2 per side of last close. Each {price,pivot_count,confirmed_at}. This is not a trader-drawn line, validated reversal probability or historical decision-time signal.
- POST /api/replay/step {bars:1|6|12} → state; POST /api/replay/reset {} → state; POST /api/mode {mode:'replay'|'broker_demo'} → state. Switching mode to unconfigured demo clearly disables submitting; no synthetic broker response.
- POST /api/drafts {side:'BUY'|'SELL',lot:'0.10',sl:null|string,tp:null|string,order_type:'MARKET'|'LIMIT',limit_price:null|string} → {id,revision,side,lot,sl,tp,price,order_type,limit_price,action:'FIRST'|'ADD'|'OPPOSITE',status:'REVIEW',risk:{before_lot,after_lot,average_entry,stop_loss_usd:null|string,reward_risk:null|string,scenarios:[{move,loss}],warnings:[string]},retrieval:{total,wins,losses,flat,unknown,win_rate:null|string,cases:[Case],limitations:[string]},explanation:string}. MARKET 預設且限價須空；BUY LIMIT 低於當前 ask，SELL LIMIT 高於當前 bid，0.01 單位。
- POST /api/drafts/{id}/confirm {revision:number,idempotency_key:string} → {status:'FILLED'|'PENDING',order_id:string,state}; 限價確認後僅列待成交，409 stale/repeated other-version，503 unconnected broker。POST /api/drafts/{id}/cancel {} → {status:'CANCELLED'}。
- POST /api/pending/{id}/cancel {} → {status:'CANCELLED',order_id,state}；已觸價或不存在回 409。回放下一根已收 5m K 棒以固定 0.30 價差的 ask low（BUY）或 bid high（SELL）判定限價觸及，以指定限價模擬成交；不重建棒內先後、排隊、價差變動、跳空改善價、滑價或同棒停損停利。重設清空待成交單。
- POST /api/positions/{id}/close {confirmed:true,idempotency_key:string} → {status,order_id,state}. UI confirmation required; close must still work when entry cases absent.
- POST /api/chat {message:string,lot?:string,side?:string} → {message:string,draft:Draft|null,provider:'local_rules'|'configured_llm'}. Never auto-confirm.
- GET /api/cases?side=BUY&action=FIRST&lot=0.1 → retrieval (same fields as draft).
- GET /api/cases/{id} → Case + {bars:[],markers:[]} when true verified OHLC exists, otherwise clear empty-chart reason; no invented chart.
- GET /api/audit → {source_files,total_gold_records,period,groups:[{code,label,count,description}],limitations:[string],refreshed_at,source:'synthetic_demo'|'private_audit'}.

Case = {id,label,side,action,lot,entry,exit,opened_at,closed_at,profit,distance,match_reasons:[string],differences:[string],group,source_kind:'synthetic_demo'|'trader_history',time_alignment:'confirmed'|'unknown',behavior,sequence:[{index,side,lot,entry,exit,profit,role}]}. Historical outcomes are available only before query clock. UI must show source and limitations; never call win_rate a forecast.


## Operation similarity extension (2026-10-12)

`POST /api/drafts`, `POST /api/chat` accept optional `typical_lot: null|string`;
`GET /api/cases` accepts optional `typical_lot` query string. Empty/null means absolute-lot comparison;
a supplied non-positive/non-finite value returns 400. It is the user's declared usual order lot,
not account equity or a broker lot conversion. Chat and form share the same retrieval.

Retrieval additionally returns:
- `profit_cases`, `loss_cases`: closest six of each outcome, selected AFTER full matching/group deduplication.
- `cases`: up to three profit and three loss cases, shortages filled by nearest remaining candidates.
- `comparison`: `{method,basis:'relative_lot'|'absolute_lot',max_distance:0.65,excluded_missing_profile,market_features_enabled:false,parameters_validated:false}`.
- `sufficiency`: `{status:'usable'|'limited'|'insufficient',label,reasons:string[],matched_groups,is_success_probability:false}`.
- Each ranked Case has `comparison_basis`, `missing_features`, `components:[{feature,label,query:null|string,case:null|string,weight,distance,missing}]`.

The full matched pool statistics do not change when displaying profits/losses. Distance is not
a forecast probability. FIRST relative-lot matching requires a past-only profile for the historical case;
missing-profile cases are excluded from that mode, never silently compared with another distance basis.
Historical profiles use the previous 20 completed local 5m order batches per source, with at least
10 batches across 3 dates. Source is not a verified account; ordering and completeness remain provisional.
ADD dimensions: lot scale .35, same-side count .20, new/prior lot .25, signed distance-to-average .20.
Missing ADD dimensions retain their weight with distance 1. Hard guards: lot/exposure scale <=2x,
signed-price gap <=0.5 percentage points, opposite favorable/adverse signs beyond +/-0.02% rejected.
FIRST distance uses only the lot scale. Maximum weighted distance .65; unvalidated engineering defaults.
No P/L, holding duration, close price, future sequence or market shape enters distance.

Evidence: fewer than 5 matched groups is insufficient; 5-29 or missing information is limited.
Unverified clocks, absolute-only comparison, incomplete fields or unverified independent sources cap
the result at limited. At present all private sources remain unverified, so usable is not emitted.
Case detail still returns no unverified historical candles. Private profiles live in
`private/case_size_profiles.json`; stale case-file hashes disable profiles and disclose the reason,
while absolute comparison and the rest of the app remain available. No private source identifiers
or profile metadata are returned in Case responses.


### 2026-10-12 LLM explanation contract

- `POST /drafts` and `POST /chat` use the same anonymized, closed-bar market and retrieval summary when external LLM use is enabled. No-match is valid and never forces a looser match.
- Drafts add optional `llm: {status, model, provider?}`; chat adds `llm_status` and `model`. `configured_llm` is returned only after a complete, nonempty response. Disabled, expired-key, timeout and provider failures preserve deterministic summaries and pending drafts.
- `state.llm_enabled` means configured, not verified connectivity or valid credit. The model receives no original identifiers, files, account numbers or access tokens. Examples use request-local H1/H2 labels.
- Explanations include mode/time, completed 5m/15m/1h bar statistics, operation-based matches/differences, matured outcomes and known gaps. Live TradingView contents are not available to this API. Volume, confirmed trendlines and validated support/resistance remain unavailable.
- Network waits occur after the snapshot is captured, without holding the global engine lock. Confirming still checks the original draft revision; explanations cannot execute orders. No LLM output determines retrieval distance, financial arithmetic or rule triggers.

### Grounded explanation card (2026-10-12)

Draft and chat responses add optional `explanation_card`:
`{version:1,as_of_utc,origin:'model_selection'|'program',status,model,sections:[{id,title,facts:[{id,text,source,evidence}]}]}`.
Four sections: `market`, `history`, `risk`, `limits`. `evidence` contains anonymized program-produced values only.
Chat also returns `intro` (draft/instruction notice). Existing `message` and `explanation` remain text equivalents for older clients.

The production chat/draft path asks the model ONLY for a JSON selection of fact IDs. All displayed sentences and numbers are generated from the decision snapshot, not model prose.
Unknown, duplicate, missing, or cross-section IDs reject the entire selection (`invalid_selection`) and use deterministic defaults. Required context, evidence caveats, risk facts and profit/loss examples when present cannot be hidden by model selection.
`ok` / `configured_llm` now means validated model selection, not free-form financial reasoning. Disabled/failure responses return the same card with program origin and honest status.
The low-level legacy free-text helper is retained for compatibility tests; product routes do not use that mode. Model selection is not a truth verifier or a validated recommendation engine.
The scenario values are total floating P/L of all positions including the hypothetical order, NOT incremental loss from now. The existing replay assumes 100 oz/lot and a 0.30 quote spread; scenarios do not execute stops or include slippage, fees or overnight financing. No broker specifications are inferred.
Cards are immutable snapshots. Existing revision checks and user confirmation still control execution.


### Descriptive market reading / arrow markers (2026-10-12)

Bar analysis adds optional `reading: {bias,label,reasons,indicators:{rsi,macd,atr,bollinger,volume},method}`.
`bias` is bullish, bearish, bullish_pullback, bearish_rebound, mixed or insufficient.
The server describes close/MA20/MA60 structure; RSI45–55 is an explicit neutral buffer and MACD zero/signal positions are explained separately. No fitted accuracy, probability or forecast is implied. ATR and source volume never determine direction. Missing MA60 warmup returns insufficient.
Market explanation catalog adds `{interval}.reading`; 5m reading is mandatory so model ID selection cannot hide the direction's numerical basis. Current-frame UI uses the same program-owned text. Other frames require that frame's complete candles.
All execution markers use BUY arrowUp/belowBar and SELL arrowDown/aboveBar, including close orders. `price` remains the exact executed-price string for labels and focused price lines; the arrow's Y location is deliberately outside the candle, not the executed price. Order record linkage, timestamps and conservative closed-candle anchoring are unchanged.


## 個人提醒規則（2026-10-12）

POST `/api/drafts`、`/api/chat`、`/api/drafts/{id}/confirm` 可帶 `personal_rules`，預設空清單。規則保存於前端此origin的localStorage `gold-personal-rules-v1`，不在後端共用帳戶保存，沒有跨裝置同步或登入隔離的宣稱。

每條固定欄位：`{id,kind,value,op,enabled,side}`，最多50條、id唯一。kind為 `order_lot/after_lot/same_side_count/missing_sl/stop_loss_usd/market_bias`。前三種與stop_loss_usd的value為正有限十進位字串，op為gt/gte，筆數必須整數。missing_sl為value=null/op=is。market_bias為value=bullish/bearish/bullish_pullback/bearish_rebound/mixed、op=is。side為ANY/BUY/SELL；其他欄位拒絕。

草稿與一般聊天回應新增 `personal_rules:{source:"program",reminder_only:true,results:[{id,text,status,actual,reason}]}`。status為triggered/clear/unknown，停用規則不參與。沒有草稿時，訂單條件unknown；market_bias限定方向也需草稿。after_lot為所有多空部位手數絕對值總和加新單，same_side_count為下單前同方向筆數，不含新單。

提醒不阻止使用者確認成交，但確認時規則清單須與草稿快照相同，不同回409要求重建草稿。行情／帳戶變更仍依既有revision檢查。重送已成功確認維持冪等。規則設定、假設或否定語句先隔離，不可走訂單解析。

口語設定採本地明確語句解析，不呼叫LLM猜規則；支援「單筆超過0.1手提醒我」「沒設定停損就提醒我」「把第1條改成0.2手」「暫停第1條」「列出我的規則」。複合條件、含糊單位及不支援週期要求使用管理表單。新增／修改／暫停／啟用／刪除均先預覽並由使用者確認。無法保存報錯，既有壞儲存不覆蓋。

頁面開啟且使用回放時，5m任何方向分類會隨已收棒更新；持續觸發不重複新增對話。不是背景24小時監控。Pages使用合成資料與decimal.js檢查；缺乏技術判讀會回unknown，不借用iframe即時行情。


## Operation / market evidence axes (2026-10-12)

### 本機參考盤面模式（2026-10-18，覆蓋下述舊檢索說明）

`trader_history` 使用經 SHA-256 綁定的私人 `case_candidate_market_profiles.json` 及其進出場標記台帳。專題可用門檻：來源時間模型有唯一進場時刻，進出場皆定位到參考五分鐘棒且時序一致，進場前有足夠已收 K 線形成特徵。原有 10,921 筆特徵中 10,887 筆符合（完整三週期 6,542、五分鐘限定 4,345）。這是「參考盤面可用」的操作定義，不等同券商原始時鐘獨立核實。`GET /api/cases`、草稿與聊天共用回放決策時刻及已收完 K 線；`action`、`lot`、`typical_lot` 仍為既有 API／下單驗證欄位，但案例檢索只按 `side` 篩選，手數與盈虧不參與排序。來源側檔失效或查詢盤面不足時，`candidate_market_unavailable_reason` 說明原因，回傳空案例，不退回操作權重。

`comparison.mode='candidate_market'`（相容欄位名稱）、`alignment_scope='PROJECT_REFERENCE'`、`clock_status='UNKNOWN'`、`independent_clock_verified=false`、`similarity_sufficiency='UNCALIBRATED'` 表示本機參考盤面近鄰。`production_enabled=false` 仍保留為原時鐘／券商成交的嚴格旗標，不否定專題檢索可用。`total`／`cases`／`full_cases` 是完整三週期層；`five_minute_only_total`／`five_minute_only_cases` 是獨立的五分鐘限定層。`comparison.method='path_indicator_pattern_v1'` 表示 60 根已收五分鐘 K 線的首棒百分比收盤路徑與技術指標分軸排名，按兩軸較差者排序；每層前 15 個不同操作群內，三段固定走勢型態完全相同者提前，最後各展示前五。五分鐘限定層只用五分鐘指標，不與完整層比較分數。`comparison.query_pattern_code`、`query_market_text` 與 `rerank_window` 說明查詢盤面；案例的 `path_rank`、`path_distance_pct`、`indicator_rank`、`pattern_code`、`pattern_match`、`market_state_text` 說明逐案結果。`shape_rank` 保留舊欄位相容，此方法下值等於 `path_rank`。相對排名不是準確率，型態取自同一批 K 線，沒有獨立訊號或足夠相似門檻。查詢時若沒有合格案例回 `NO_MATCH`；有案例回 `UNCALIBRATED`，不表示足夠相似。`GET /api/cases/{id}` 僅在成熟且側檔有效時展示 60 根進場前已收盤參考行情，不畫進出場點；對時依據在詳情中揭露。LLM 僅接收去識別化的方向、層級、盤面固定描述、兩軸排名、型態與限制。

2026-10-19 起，公開 Pages 的回放行情／模擬成交仍為合成資料，但案例檢索改用使用者明確核准公開的真實逐筆案例。靜態檔為 `data/trader-cases.json`（11,902 筆原樣案例資料）、`data/trader-market-index.json`（10,887 筆進場前路徑、指標、三段型態及固定文字）和 `data/synthetic-query-profiles.json`（361 個合成回放查詢盤面）。Pages 在瀏覽器內依本節 `path_indicator_pattern_v1` 流程排序，`comparison.basis='synthetic_query_real_history'`，來源時鐘 `UNKNOWN`、`similarity_sufficiency='UNCALIBRATED'`。靜態檔案可公開下載，不包含金鑰、帳戶號碼或原始對帳單。以下舊版操作／盤面權重契約只供原型與向下相容，不適用目前檢索。

Retrieval `comparison` adds `mode:operation_only|market_and_operation`, `operation_candidates`, `verified_market_candidates`, `excluded_unverified_market`, `query_market_ready`, `market_matches`, and a program-generated `reason`. Counts of market-eligible rows are distinct from deduplicated operation candidate groups. `market_features_enabled` indicates this query's actual filtering mode, including a zero-match strict result; it is not a global coverage claim.

Ranked cases add `operation_distance`, `operation_comparison:{distance,label,strength:weak|limited,reason}`, and `market_comparison:{status:matched|unavailable,label,reason,distance,coverage,components}`. Market components have the same decimal-string query/case values and dimensionless distance/weight fields as operation components. Private profiles, evidence paths and hashes are not returned.

Operation-only mode preserves the original matcher and labels market comparison unavailable. If a ready query and eligible historical market profiles exist, only independently passing operation (<=0.65) and market (<=0.40) candidates are ranked by 0.4*operation + 0.6*market. Missing optional market fields retain cost1; known feature weights must cover >=0.8, and all three timeframe price/MA gaps must exist. No fallback to weaker examples when strict mode returns zero. A lack of verified historical profiles or incomplete current data is explicitly disclosed as operation-only.

`parameters_validated` remains false in production; sufficiency always discloses this and cannot upgrade solely because many candidates exist. Source/independence limitations are conditional on actual metadata, not hard-coded permanent claims. No probability is inferred from distances, coverage or historical outcomes. Profit/loss grouping occurs only after matching.

Chat facts include actual comparison scope and use the same snapshots as form drafts. New snapshots use closed candles only; no embeddings, LLM ranking, broker order connection or automatic order execution is introduced. Pages 提供真實歷史案例近鄰，但查詢行情屬合成回放；Groq 僅接收彙總，不傳逐筆案例。`GET /api/broker/quote` 僅在本機 FastAPI 可用，回傳 `{source:'ctrader_demo_xauusd',environment:'demo',status,bid,ask,source_time_utc,age_seconds,order_connection:false}`，由 DEMO XAUUSD 唯讀 spot 訂閱取得單次快照並快取十秒；未設定或失敗時價格為 `null`。此路由不進入回放、檢索或送單流程，Pages 沒有該路由。


### Local live dual-path retrieval (2026-10-21)

`GET /api/broker/cases?side=BUY&method=dual_path_structure_v1` defaults to the new method. `path_indicator_pattern_v1` remains an explicit alternative. `POST /api/broker/drafts` accepts the same optional `retrieval_method`, defaulting to the new method; confirmation/idempotency semantics remain unchanged. No new order endpoint is added.

The new method requires 60 closed 5m candles (plus one for ATR metadata) and 20 closed 1h candles. It uses two normalized close-path RMSE axes, same previous-20-bar high/low state first, then minimax percentile rank, rank sum and ID. One result per group and reference window; top five. Mature same-side historical profiles must end before the query context starts. No lot, P/L or indicator distance participates in ranking.

Results retain the standard case response, add `retrieval_method`, `hour_path_rank`, `hour_path_distance_pct`, structure keys/labels/match, `volatility_ratio` (metadata only), and query/case descriptions. `path_distance_pct` and `hour_path_distance_pct` are percentage-point RMSE, not match probabilities. `comparison.method` preserves the requested method even for insufficient data. Missing private history does not fall back to synthetic ranking. `UNCALIBRATED` means nearest ranked references, not a calibrated similarity threshold. Replay/chat/Pages retain their prior method.

本機 live-chat 對已收到、同一五分鐘區間且來源領先超過 100 毫秒、最多 750 毫秒的即時快照，最多等 755 毫秒，再用真實本機時間執行原有 100 毫秒／5 秒檢查。跨棒或更大偏差直接拒絕。等待期間沿用同一份快照，券商草稿與確認規則維持原樣。來源領先造成資料不足時，回覆明示時鐘原因。
# 2026-10-30：本機案例解讀與 LIVE 唯讀

- `GET /api/live-readonly`：loopback Host/Origin/client守衛，no-store，獨立LIVE程序與設定，回 `{source:ctrader_live_xauusd,environment:live,read_only:true,order_connection:false,quote,account,bars}`。bars為原生5m/15m/1h已收棒；帳戶與損益保留新鮮度。無POST送單／平倉／撤單路由。SDK輸出只允許讀取訊息，TRADE token也不啟用交易。`.env.ctrader.live`須明確指定LIVE帳戶，不繼承DEMO設定。
- 原快照`charts.cases[].execution`：`{status,reason,bars,close_bars,markers,result,mode?,clock_status?,alignment?}`。以既有ledger映射進出秒，floor參考棒標記；主窗口最長288根，長持倉平倉附近另圖。缺棒不補、不移標記；缺圖仍可提供原單價格結果。原快照建立時凍結，後續讀取不重新配單。入場所在未收棒僅在歷史事後圖顯示，不進入查詢特徵。
- `operations.representative.price_result`及`operations.rows[].price_result`：`status,entry_price,exit_price,move_per_oz,price_return_pct,margin_roi_pct:null,basis:DIRECTION_ADJUSTED_PRICE_BEFORE_FEES,reason`。BUY=(exit-entry)、SELL=(entry-exit)，報酬率=方向價差/entry*100。Decimal字串；零／非法價未知。與原報表損益及固定5/30/60分鐘期末變動分別命名。
- `GET /api/assistant/snapshots/{id}/case-preview`：可選query `case_ref`（1–64字元），本機no-store，回`{snapshot_id,case_ref,image_url:data:image/png;base64,...,rows,columns,complete_panels,basis}`。指定時只有查詢與該案例兩列；省略保留最多6列（查詢＋5例）×2欄。只畫進場前OHLC、首收盤歸零，同週期共用比例尺，不含帳戶、ID、日期、價軸、進出價／後續或PNG metadata。無此ref為404，圖表快照不一致為409，不改用其他案例。
- `POST /api/assistant/snapshots/{id}/case-review`：body嚴格`{enabled:false,vision:false,case_ref:null,model?,effort?}`；未知欄位422。回`{snapshot_id,case_ref,provider,llm_status,sections,message,model?,requested_effort?}`。case_ref選填且1–64字元；缺快照409、無此ref404，均不呼叫模型。指定時只提供該原案例的匿名事實，保留原編號（例如案例乙仍history.case2／c2），固定「相同點／重要差異／持倉過程」三段；格式／引用不合格整體回程式三段，不重試。省略ref保持原最多五例介面。無匹配不造例。enabled=false只在本機解說；true仍須全域LLM設定可用。vision=true還需`GOLD_LLM_VISION_MODEL`與完整60/20窗口，否則配置／資料不足而不呼叫；指定ref只送該例＋查詢圖。匿名摘要包含比較與方向調整結果，以token由本機填數值，不轉發自由聊天歷史，不回流檢索。前端用snapshot_id與case_ref共同核對回應；切換案例清空舊文字／圖像，只有按分析才推論。圖像不增加交易權限。
- 公開Pages不提供這些本機能力。新增私人`case_execution_bars.json`不在公開白名單內。

# 2026-10-31 additive contract

圖表、部位管理與對話上下文的新增契約見 [workspace_expansion_20261031.md](docs/workspace_expansion_20261031.md)。原確認／防重送流程及LIVE唯讀不變。新增PROTECT/CANCEL意圖與APPLIED保護結果；不能當成成交。

2026-11-10 新版操作補齊見 [草稿取消與成交後停損停利](docs/order_controls_20261110.md)：右側持倉直接管理停損／停利，保留欄位省略、移除傳null；確認及回報沿用既有API。取消準備中委託只取消REVIEW草稿並清空兩處共用表單，失敗保留；不代表取消券商已接受掛單。`/assistant/draft-chat`仍綁定原`analysis_snapshot_id`與`analysis_as_of_utc`，新增專用「這筆委託評估」提示，與一般方向分析區分；沒有新增送單權限或改API schema。

本輪續補 [取消已送掛單與更新續單](docs/pending_cancel_and_refresh_20261110.md)：`POST /api/broker/pending/{order_id}/cancel-draft`同時支援黃金進場／平倉LIMIT、STOP、STOP_LIMIT，不要求原進場已有position；回傳`pending_intent,pending_order_type,stop_price`供核對。原`/broker/drafts/{id}/confirm`處理CANCEL意圖、明確CANCELLED與UNKNOWN核對，原單已成交不當作取消成功。30秒檢查未移除，過期草稿可使用原欄位重建及對照後確認，不自動再呼叫AI。

`GET /api/broker/market`每筆position新增`used_margin,used_margin_source,margin_roi_pct,actual_margin_roi_pct,estimated_margin_roi_pct,margin_return_source,return_currency,price_return_pct,return_basis,return_reason`。金額、比例均字串或null；主要持倉ROI優先券商目前占用，無資料時明示估算，已知零不估算。券商平倉deal新增`position_entry_price,original_side,price_return_pct`，pending新增`stop_price`。`POST /api/broker/ticket-preview`及OPEN確認草稿`risk`新增`account_zero`（status、歸零情境價格、方向、參考價、淨數量、淨值及依據），不是強平價格。詳見[計算條件](docs/account_scenarios_20261110.md)。

固定分析新增`history.query_shape,history.shapeN,history.shape_comparisonN,draft.terms`事實及最多五例原單操作；`case_comparison`／charts附固定事前形態。財務占位符仍在本機填回，案例盈虧不參與形態或排序；Agent不具確認／送單權限。詳見[案例證據整合](docs/market_case_agent_evidence_20261110.md)。

## 下單前建議

本機 `POST /api/assistant/live-chat` 可傳 `advice_mode`。`COMPARE` 比較做多與做空，`SIDE` 檢查指定 `side`。一般盤面問題仍用原欄位。`draft` 可傳 `risk_usd` 或 `equity_pct` 其中一種，DEMO `POST /api/broker/drafts` 則在最外層接收同名欄位。

回覆 `trade_advice` 連同分析快照保存。它包含程式決定的 `action`（BUY、SELL、WAIT、ADJUST）、方向、理由代碼、訊號、試算成本、同盤面 30 分鐘配對統計、交易員原單統計及草稿風險。數值採十進位字串，缺值用 null。報酬分母為進場價格。原單標示未扣成本，同盤面試算則依兩組來回成本扣費。模型只接收去識別化的結論代碼及既有證據模板。

下單前建議與固定草稿分析會提供模型一份訪談原則摘要，以及同一分析快照的支壓、相似處與差異、首例三十分鐘後續觀察、多空歷史試算和草稿風險。市場原值由本機依引用標記填入。新版聊天預設呈現首段模型綜合建議，其餘段落、試算及案例可展開。樣本不足時仍可依當前盤面說明條件式方向，維持程式的進場狀態與人工確認流程。

`trade_advice.protection` 提供建議停損、停利、進場基準、預估報酬／風險與價位依據。突破用區間邊界加緩衝判定失效，目標延伸一個區間高度。收回用最近六根已收棒的極值加緩衝判定失效，目標為區間另一側。等待或調整手數時標為條件式參考。缺有效方向、行情或價格級距時回 `UNAVAILABLE`，附原因。

2026-11-09：固定分析可增加 `history.trade1`／`history.trade2` 證據。只取已選且成熟的首兩筆案例，驗證來源ID一致、原進出日期與正價格後，提供原單方向、進出日期／價格和未扣交易成本的價格報酬。對帳單時間維持時區未知，不替換成圖表參考UTC。模型只取得占位符與定性狀態，精確日期與數值在本機填回；不新增原始帳戶或來源欄位，也不參與檢索排序。缺值不產生該操作事實，保留既有案例／盤面資料。當前價位建議仍取同快照有效的支壓或保護價，不能搬用原單的絕對價格。

新版前端在券商 `ACCEPTED`／`PARTIALLY_FILLED`／`FILLED` 後，等待 `CURRENT` 帳戶的 `updated_at_utc` 晚於 `status_observed_at_utc`，才開放「準備下一筆委託」。此動作只清除已完成的本次核對畫面，保留券商持倉／掛單；下一筆建立新草稿並再次人工確認。`UNKNOWN` 或未知狀態不能藉此解鎖。後端送單／防重送檢查未變更。

2026-11-09 白話交易計畫：對模型以簡短 `*_live_reading_state` 與已收棒 bias 描述均價關係，完整價格仍可透過token取用。模型不再接收原始 `advice.decision` 的WAIT／組數理由作回答指令；本機evidence、`trade_advice.action`、研究門檻與送單檢核保留。另以 `advice.plan` 提供樣本限制、風險預算、成本或方向反證等具體狀態。停損停利事實新增適用方向，不能套到反向計畫。原單事實增加短日期和有來源的原報表損益／幣別，模型只收token與定性結果。

新版摘要顯示主要交易計畫與首例原單操作解說；模型沒有寫齊原單日期、進出價、價格報酬時，介面以同一份本機證據補簡短資料列。詳細統計才展開。均線名稱依token的週期換成約100分鐘／5小時／20小時等均價，Bid／Ask稱可賣出／可買進價，不更改金融計算。詳見 `docs/clear_agent_plan_20261109.md`。

2026-11-10：歷史多空比較的最低完整配對數由10降為1；0組或未成熟資料不能作試算樣本。其他事件、成本、原單反證、風險預算與人工確認維持。新版摘要後方顯示 `case_comparison.counts.passed` 的實際相似案例總數；若與 `trade_advice.simulations.count` 不同，分別標示兩個母體，不使用已顯示案例長度、可比較觀察列或缺值補0。API欄位未變更，舊快照保留當時判定，新請求才使用新門檻。

2026-11-10 全池歷史結果：情境索引在截取前五例之前，對全部通過且去重的代表原單計算 `original_performance`；固定分析以 `case_comparison.performance` 與 `history.aggregate` 保存。含 `total/known_results/wins/losses/flat/unknown_results`、`win_rate_pct`、`price_results_count/mean_price_return_pct/mean_move_per_oz`、`unknown_currency_results` 及 `pnl_by_currency[{currency,count,mean_pnl,mean_win,mean_loss}]`。金額／百分比為十進位字串，缺值null；不混合不同／未知幣別，獲利比例以有效損益為分母，完整匹配池總數另保留。平均價格報酬為未扣成本的原單方向調整價格報酬，不是保證金ROI。沒有全池統計的舊快照不從可見前五例假造平均。

案例圖 `cases[].original_times` 及操作端點 representative／rows 新增 `opened_at/closed_at`（對帳單記載字串或null）。每例各自保存，來源缺值不繼承或填圖表UTC。切換案例仍核對原snapshot_id／case_ref。詳見 `docs/matched_pool_results_20261110.md`。

本機 `.env.local` 提供兩組交易成本假設。依 `.env.local.example` 分別填入點差、佣金與滑價的來回 USD/oz。較高成本總額須大於基準總額，缺設定時建議卡顯示等待。這些欄位為試算假設。

離線重跑在產品根目錄執行 `python -m backend.trade_advice_replay --start 2026-10-01 --end 2026-11-01 --baseline 0.50 --stress 1.00 --output advice_replay/report.json`。日期以 UTC 計，結束日不含在內。輸出留在 private，資料需有已授權的原生行情歸檔及案例側檔。


2026-11-10 同快照助手摘要：MarketReply新增可選 `summary_evidence_state`（COMPLETE／INCOMPLETE_HISTORY／MODEL_REJECTED／NOT_REQUIRED／NOT_CHECKED）、`summary_evidence_missing`及受控 `grounding_failure_code`。COMPLETE僅是首段引用與結構檢查，不表示預測正確。新版聊天與確認區共用同draft固定snapshot_id/as_of_utc的首個model section；pending／error／刷新後stale不引用程式WAIT。模型失敗不自動重試或送單。全池平均價格報酬及獲利比例token固定顯示百分號；有效分母與全池總數仍區分。詳見docs/coherent_order_review_20261110.md。

2026-11-12 交易員問法與相似案例補充（取代上文「沒有方向不能查案例、首頁以include_cases=false分析」的舊作法）：
- `POST /api/assistant/interpret` 回傳新增 `focus:'COMPARE'|null`。「多還是空／偏多還是偏空／long or short」為 `DISCUSS`＋`focus=COMPARE`、`analysis_side=null`，不是CLARIFY。交易員簡寫（3930空、空3930、接多、追空、放空、long、short、3955停損、3940進）可辨識；只有方向與點位、沒有手數或單型且沒有準備／修改字眼時為 `DISCUSS`，點位只放 `proposal`，`patch` 為空。區間、點數、否定字眼在問句中改為 `DISCUSS`（無proposal）；在建立／修改委託時仍 `CLARIFY`。
- `POST /api/assistant/live-chat`：`side` 改為可省略；省略且 `include_cases=true` 時預設 `advice_mode=COMPARE`，有 `side` 時預設 `SIDE`。後端以同一解析器讀問句：問句方向優先於 `side`，`focus=COMPARE` 時用 COMPARE。問句自帶點位時，後端另建只用於本次分析的計畫副本（`plan_source:'MESSAGE'`、`plan_notes`），委託表單與後端草稿不變；未給單型時依同快照報價判斷掛單（LIMIT）或觸價進場（內部 `STOP`，只用於試算）；未給手數時用券商最小手數並揭露。
- `trade_advice.costs` 新增 `source:'CONFIGURED'|'QUOTE_SPREAD'`。未設定 `GOLD_ADVICE_*` 時，基準＝同快照點差、較高＝2×點差＋0.10 USD/oz，並標示為估算。
- `case_comparison` 新增 `near_cases`（最多3筆，`ref` 為近似甲／乙／丙、`metrics`、`failed_checks`、`event`、`tail_direction`），只在沒有案例通過時出現；不計入 `counts.passed`、歷史結果分布或建議。檢索結果同步新增 `near_cases`（`candidate_tier:'near_miss'`、`context_check.passed=false`）。新增 fact `history.near`。定義見 `docs/similarity_definition_20261112.md`。

2026-11-12 Agent 交易台擴充（設計 `docs/superpowers/specs/2026-11-12-agent-trading-desk-design.md`，於本機研究工作區）：
- `POST /api/assistant/interpret` 新增 `intent:'ACCOUNT_ACTION'` 與 `action:{kind:'CLOSE'|'CANCEL'|'PROTECT',side:'BUY'|'SELL'|null,price:string|null,all:boolean,partial:boolean,sl?:string,tp?:string}`。只有祈使句（「平倉空單」「撤掉3890的掛單」「空單停損移到3940」）產生；問句（「要不要平倉」）仍是 DISCUSS。前端依同一帳戶快照解析目標，使用者先按「檢查」才呼叫既有 close-draft／cancel-draft／protection-draft，再按「確認」才走既有 confirm（防重送 key）；模型無法觸發。部分平倉目前只提示「只能整筆平倉」。「實盤／真實資金」字眼回 UNSUPPORTED，請改切換 LIVE 環境。
- live-chat（DEMO 與 LIVE）在行情有效時加入去識別化持倉事實：`position.summary`、`position.N`（方向、手數、進場價、平倉價、浮動盈虧、停損停利、觸及停損損益、距停損、持有時間）、`position.pendingN`；不含帳號、account key、末四碼、部位編號。問持倉時全數提供，其他問題在有持倉時只附摘要。
- `history.aggregate` 改稱「歷史勝率」，附 `pool_known`／`pool_wins`、Wilson 區間 `pool_win_low`／`pool_win_high`（`pool_ci_level`=95）及 `pool_sample_state`（少於 10 筆註明）。
- gold-chat：新聞或「公布值／最新」類問題且供應者為 claude_code／codex 時，先以 CLI 網路搜尋（Claude 只開 WebSearch、WebFetch；Codex 只開 web_search）產生附來源段落；後端自行抓取引用網址（https、非私網、2MB、10 秒），段落中每個數字須出現在引用頁面，否則移除。成功時 `analysis_mode:'web_research'`、`web_sources:string[]`；失敗時 `web_research_status` 說明原因並回到原官方排程回答。
- 新 fact `macro.data`：BLS 公布值（CPI 月增／年增、核心 CPI 月增、非農增減、失業率；無 `BLS_API_KEY` 用 v1，快取 6 小時）。只在問題提到 CPI／通膨／非農／就業／失業／PCE／數據／公布時加入 gold-chat 或含總經的 live-chat；不是市場預期。
- 回覆保存新增 `attempts`、`section_rejections`、`web_research_status`、`web_sources`。

2026-11-13 委託評估白話化：
- `trade_advice` 新增 `trigger:null|{side,price,relation:'ABOVE'|'BELOW'}`：盤面仍在區間、該方向尚未出現訊號時，五分K收盤要站上（區間上緣＋緩衝）或跌破（區間下緣－緩衝）的確認價；已出現該方向訊號或缺區間資料時為 null。
- `trade_advice.draft` 新增可選 `reference_pct`、`reference_budget_usd`、`reference_lot`：只在使用者沒填風險預算、且本筆停損占淨值超過 1% 時，以淨值 1% 反算參考手數（只會比原手數小，不建議加大）；最小手數也超過時 `reference_lot` 為 null。1%／2% 是常見參考，不是規定。
- 新 fact `advice.budget`（`advice_budget_state`：手數偏大／偏上緣／不算大／超出或在你設定的上限內／無法比較，及參考手數 token）與 `advice.trigger`（`advice_trigger_state` 如「五分K收盤跌破3904.03」）。`advice.draft`、`draft.risk` 改口語（「打到停損約虧」「試算進場價」），`advice_equity_pct` 取兩位小數，`history_side_state` 改為做多／做空。

2026-11-13 減碼（依比例部分平倉）與報價子程式：
- `POST /api/broker/positions/{id}/close-draft` 與 `/api/live/positions/{id}/close-draft` 新增可選 `volume_pct`（字串，0<比例≤100；省略或 100 為整筆）。後端依券商最小手數／級距取最接近的手數（同距離時保留較多），平倉量與剩餘量都須 ≥ 最小手數，否則 422；減碼只支援市價。草稿新增 `partial`、`position_lot`、`remaining_lot`、`close_pct`，`lot` 為本次平倉手數。確認時重新核對整個部位的數量與方向；送給 worker 的指令另帶 `position_volume_cents`，worker 只在部位仍是該數量時送 `ProtoOAClosePositionReq`（部分數量）。DEMO 與 LIVE 流程相同，LIVE 仍須本機啟用與持有人確認。
- `POST /api/assistant/interpret` 的 CLOSE `action` 新增 `pct`（「減碼30%」「百分之25」「平三成」「一半」「四分之一」→ 字串百分比；只說「減碼」為 null，確認卡預設 50% 讓使用者改）。問句與過去式（「要不要平三成」「剛剛減碼了」）不產生確認卡。
- cTrader 報價子程式在父程式（後端）結束時自行退出（stdin 收到 EOF 或 stdout 寫入失敗），避免強制關閉後端後殘留舊連線、與新連線搶同一帳戶造成報價中斷。

2026-11-13 到價自動減碼（取代同日「券商端分批掛單」構想）：
- DEMO 實測：綁 positionId 的反向 LIMIT／STOP 被 cTrader 記為開倉單（intent OPEN）。`close-draft` 的 `order_type` 只接受 `MARKET`（可帶 `volume_pct` 減碼）；`LIMIT`／`STOP` 或帶 `limit_price`／`stop_price` 一律 422，worker 也拒絕（`BOUND_PENDING_CLOSE_UNSUPPORTED`），DEMO 與 LIVE 相同。
- 新端點（DEMO 前綴 `/api/broker`，LIVE 前綴 `/api/live`，只限本機）：`POST {p}/positions/{id}/leg-draft` `{kind:'TP'|'SL',trigger_price,volume_pct?}` → 30 秒草稿（`lot`、`pct`、`explanation`）；`POST {p}/legs/drafts/{draft_id}/confirm` `{revision,idempotency_key}` → 條件 `status:'ACTIVE'`（同 key 重送回同一筆）；`POST {p}/legs/drafts/{draft_id}/cancel`；`GET {p}/legs` → `{environment,items}`（本帳戶，進行中在前，最多 40 筆）；`POST {p}/legs/{leg_id}/cancel`（只限 ACTIVE，純本機、不送券商）。
- 條件狀態：ACTIVE（等待到價）→ SENT／DONE／FAILED，或 CANCELLED、VOIDED（部位連續兩次讀取不存在或方向改變）、UNKNOWN（送出中斷，勿重送）。觸發：多單看賣出價、空單看買進價；TP 到價或更好、SL 到價或更差；只用 CONNECTED、CURRENT 且 5 秒內報價。觸發時以 `trigger_close` 建立並確認市價減碼（同既有檢查與防重送 journal），每個條件只送一次；未送出（如報價變動過大）則保持 ACTIVE 並 5 秒後重試。
- 同一部位所有進行中條件合計不得超過持有手數；手動減碼後剩餘若不夠執行既有條件會被擋，整筆平倉不受限（條件隨後作廢）。
- 對話 `interpret` 的 PROTECT `action` 新增 `partial`／`pct`（「空單停利3850平一半」），前端以到價自動減碼確認卡處理；只說價格不說比例時仍是整筆停損停利。

2026-11-13 RQ3 實驗：
- `POST /api/broker/drafts/{id}/confirm` 與 `/api/live/drafts/{id}/confirm` 的 body 新增可選 `prior_side`（BUY／SELL／WAIT／UNDECIDED）、`prior_note`（≤500）、`prior_set_at_utc`：使用者問 AI 前的判斷，只寫入 RQ3 實驗紀錄。
- LIVE confirm 新增 `mirror_demo:boolean`。LIVE 回報 ACCEPTED／PARTIALLY_FILLED／FILLED 後，後端以同一草稿的方向、手數、單型、限價、停損停利建立並確認 DEMO 草稿（DEMO 自己的報價、帳戶、檢查與 journal）；回應多一個 `mirror:{status,order_id?,error_code?,reason?,draft_id}`，status 可為 ACCEPTED／FILLED／REJECTED／UNKNOWN／FAILED（DEMO 未送出，附原因）／SKIPPED（LIVE 未被接受）。同一張 LIVE 草稿重複確認時回傳先前的同步結果，不會再下第二張 DEMO。
- 確認開倉單後寫入 `private/rq3_{demo,live}.sqlite3`（草稿、程式當時 trade_advice 的方向與停損停利、是否依程式建議、問 AI 前判斷、同步對應、券商回報）；status 查詢會補上 order_id／position_id。報表 `python -m scripts.rq3_report`（見 `docs/rq3_experiment_protocol_20261113.md`）讀這兩個檔、券商成交明細與 `history_native` 5 分 K，產出投影片 RQ3 表格。

2026-12-17：新增 `POST /api/assistant/general-chat`（本機限定，body 同 gold-chat：message、llm_enabled、provider／model／effort、conversation_id、conversation），回 `analysis_mode=general_chat`、`market_status=INFORMATION`、`source=gold_general_chat`，不含行情、帳戶或案例。history.aggregate 不再提供 `pool_mean_return`／`pool_return_state`（平均價格報酬不顯示也不供模型引用）；`performance.mean_price_return_pct` 欄位保留但前端不顯示。
