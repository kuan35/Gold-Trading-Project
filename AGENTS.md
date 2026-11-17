# Gold Desk local application

Before installation, read AI_SETUP.md and docs/LOCAL_INSTALL.md. This repository
root is the product root. In the original research workspace only, these files
live under product/. Do not add another product/ level after cloning.

Keep the existing frontend/ React/TypeScript interface and backend/ FastAPI.
Windows setup.ps1/start-local.ps1 and macOS setup.sh/start-local.sh share
scripts/local_app.py. Use the project virtual environment. Build frontend with
npm ci then npm run build; build:pages is a separate static demonstration.

For development, run python -m pytest -q backend/tests and frontend npm test /
npm run build. Keep changes small, use codex/ branches, record commands/results
in HANDOFF.md. Do not report macOS runtime success based only on a Windows test.

For provider changes, preserve per-request provider/model/effort, redaction,
fact-token checks and fixed snapshots. Official Codex/Claude local auth stays in
the official tool; do not read, copy or export its auth files. Setup/CI must not
perform paid inference. Never attach broker credentials or raw datasets to LLMs.

For case changes, keep context_contract_v1 and the native tick gate: BUY/SELL,
mature/nonoverlap/closed5m60+1h20, event/tail/paths/volatility and source-compatible
relative tick activity; stable group dedupe, at most5 and allow0. Do not remove
the source check to make another account appear ready. Outcomes do not rank.

For broker changes, keep DEMO and LIVE processes, drafts, journals, trade plans,
reminders, risk sizing and account keys separate. LIVE defaults to read-only; local YES plus a positive per-order stop-loss cap (the gross-lots cap was removed at the owner's request 2026-11-13)
enable manually confirmed orders with a required stop. Revalidate account,
version, quote and risk at confirmation; preserve idempotency and durable UNKNOWN
protection. Since 2026-11-13 (owner decision) DEMO and LIVE share %-based market 減碼
and 到價自動減碼: a user-confirmed local condition (price, share) that the backend fires
once as the native market close on a fresh quote. Broker-held position-tied LIMIT/STOP
closes stay disabled: cTrader recorded them as opening orders. RQ3 (2026-11-13): a LIVE confirm
may mirror the same user inputs once to DEMO after LIVE is accepted (DEMO keeps its own checks
and journal); confirmed opening orders go to the private RQ3 log (docs/rq3_experiment_protocol_20261113.md). Read docs/PEPPERSTONE_LIVE.md for
LIVE work. Only the account owner confirms actual orders; setup/tests use mocks.
Chat may turn close/cancel/protection/order requests into confirmation cards for
DEMO and LIVE; the user's click runs the existing confirm path, never the model.
Models may receive de-identified position numbers (no account id/key). History
may be called 「歷史勝率」 only with its sample count; never a guarantee or a
probability for this trade. News questions may use the CLIs' web search only;
cited numbers must be re-checked against the fetched source by the backend.
Since 2026-11-17 (owner decision) market/draft/plan chats may attach the same snapshot's candle
PNG (5m x60, 1h x20, averages, program S/R, no account data; official Claude/Codex CLIs only,
Groq gets the raw bars as text) plus raw OHLC. A paragraph citing the `chart` fact may quote a
price only when it is an exact OHLC value of one of those bars; other numbers stay fact tokens.
The UI labels it 「AI 看圖判讀」 with the matched bars. Since 2026-11-18 a trade plan's first
paragraph (綜合建議) must cite `chart` too; one retry, then it is shown with a plain note. Case entry/exit markers sit on the fill price.

For publication, read DATA_POLICY.md and use scripts/package_local.py. Do not
git add the entire research workspace. Preserve .env*, private/, auth stores,
SQLite journals, original statements and logs locally. Existing public data is
not a license for additional private data. No cloud hosting is needed to demo.
