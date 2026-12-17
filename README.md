# Gold Desk · 黃金交易工作台

在 Windows 或 macOS 本機執行的黃金（XAUUSD）交易輔助工具，前端 React＋TypeScript＋Lightweight Charts，後端 FastAPI。
下單前先比對歷史上條件相近的交易員操作，再由 AI 解釋盤面與風險；所有委託都要本人核對草稿並確認。

## 主要功能

- **對話式看盤**：直接問「現在該做多還是做空？」，回答附當下 K 線快照、程式算的支撐壓力與 AI 看圖判讀。
- **相似歷史案例**：用 11,902 筆整理後的交易員逐筆案例，找進場前 5 分／1 小時 K 線形狀相近的操作；可開「現在 vs 歷史」K 線對照圖。
- **黃金交易助手**：一般黃金知識（例如黃金 ETF 與實體黃金差在哪）直接由 AI 回答；與黃金交易無關的問題會婉拒。
- **黃金知識與總經事件**：CPI、非農、FOMC 等官方事件時程，附條件式的偏多／偏空說明，詳見[官方事件工具](docs/gold_macro_assistant_20261101.md)。
- **下單與風控**：對話可產生委託草稿，經本人確認、後端重新檢查後才送到 cTrader DEMO／LIVE；支援停損停利、分批減碼與到價自動減碼。
- **聊天保存**：分析、案例與原 K 線可回看，重整或重啟後可還原，詳見[聊天保存](docs/conversation_history_20261031.md)。

沒有 AI 或券商設定時，也能先用明示的合成回放體驗介面。

## 快速開始

先安裝Python3.11與Node.js24 LTS，再clone本repo。
公開repo根目錄就是產品根目錄，不需要再cd product。

本機完整包以 GitHub `main` 分支為準。

不使用Git也可[下載 main 的完整程式 ZIP](https://github.com/kuan35/Gold-Trading-Project/archive/refs/heads/main.zip)，
解壓縮後進入同時含backend、frontend與setup.ps1的資料夾，依下表安裝／啟動。
此包包含相同介面與功能程式、[11,902 筆整理後交易員逐筆案例](frontend/public/data/trader-cases.json)
及候選參考時點。可用自己的 Pepperstone cTrader 帳戶在本機下載歷史 K 線與 tick 量並建索引。
本機完整盤面比對另需參考 K 線與量能資料包；AI 與券商設定各自填寫。

```sh
git clone https://github.com/kuan35/Gold-Trading-Project.git
cd Gold-Trading-Project
```

| 系統 | 安裝 | 啟動 |
|---|---|---|
| Windows PowerShell | `.\setup.ps1` | `.\start-local.ps1` |
| macOS Terminal | `sh setup.sh` | `sh start-local.sh` |

開啟 http://127.0.0.1:8765/ 。沒有AI或券商設定也能先看明示合成回放。
安裝可重跑，不覆蓋已填設定。完整指令、診斷、資料匯入、DEMO授權與更新方式：
[本機安裝指南](docs/LOCAL_INSTALL.md)。

## 交給自己的Codex／Claude Code安裝

把本repo網址與這句話交給**本機**coding agent：

> 請先讀AI_SETUP.md、AGENTS.md與docs/LOCAL_INSTALL.md，沿用現有前後端，
> 依我的作業系統安裝、診斷並啟動；不要重寫介面、公開憑證、消耗模型額度或交易。

詳見 [可直接貼用的完整任務](AI_SETUP.md)。雲端coding agent不能直接替另一台電腦登入。

## 三種設定分開

- AI：可選Codex／Claude Code及個人可用模型／思考程度；本人完成官方CLI登入。
- 案例：整理後逐筆交易紀錄與候選時點已在本 repo；本機盤面比對可依
  [安裝指南](docs/LOCAL_INSTALL.md)用本人 Pepperstone 帳戶重建。歷史覆蓋與配對可能不同。
- 行情／DEMO：使用自己的cTrader帳戶與本機憑證。不同帳戶tick來源可能需要另建索引。

介面相同不代表不同帳戶的即時報價、模型文字及案例來源完全相同。
歷史結果不是預測。券商委託要由本人核對草稿並確認。新版本機介面可切換 DEMO／LIVE；LIVE 預設唯讀，只有使用者在本機明確啟用交易權限、設定正數單筆停損上限且帳戶符合券商條件後，才可建立須本人再次確認的真實資金委託。參見 [Pepperstone LIVE 操作與限制](docs/PEPPERSTONE_LIVE.md)。

## 更多說明

- [交易員工作流程](docs/TRADER_WORKFLOW.md)、[歷史看盤與日期跳轉](docs/HISTORY_BROWSER.md)
- [同學預覽版（8766 前端）](docs/PEER_UI_PREVIEW.md)
- [前後端 API 契約](API_CONTRACT.md)

## 驗證與授權

用專案venv執行 `python -m pytest -q backend/tests`；frontend執行`npm test`與
`npm run build`。Windows本機驗收與macOS CI／實機驗收分開記錄，請看[驗收紀錄](docs/LOCAL_RELEASE_CHECK.md)。
程式碼 [MIT](LICENSE)；[資料使用範圍](DATA_POLICY.md)、
[第三方授權](THIRD_PARTY_NOTICES.md)另列。CLI與訂閱不隨本程式分發。
