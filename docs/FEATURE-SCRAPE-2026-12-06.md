# Feature scrape — what the top open-source trading bots advertise, and what CascadeFade lacks

*Compiled 2026-12-06 by running the user's own **OpenScrapeAgent**
(`open-scrape` CLI, selector mode, no LLM) against GitHub. Every feature
named below comes out of the scrape output saved with this research —
nothing is listed from memory or from the projects' reputations.
CascadeFade code was not changed by this run; this is research only.*

## How the scrape was run

Tool: `~/workspace/open-scrape-agent`, CLI `.venv/bin/open-scrape`
(version `open-scrape 0.1.0`), selector mode throughout (deterministic,
no LLM key involved).

Verification before the real run:

- Test suite: `.venv/bin/python -m pytest tests/ -q` → **59 passed**.
- Live smoke test per the tool's README: `open-scrape run
  examples/books-job.json` against https://books.toscrape.com →
  20 items extracted via `scrapling-http/selectors`, first item
  "A Light in the Attic — £51.77", matching the README.

Job files (saved in the scrape output directory, see below):

1. `jobs/gh-search.json` — GitHub repository search pages, sorted by
   stars descending, one page per query:
   `liquidation trading bot`, `hyperliquid bot`, `paper trading bot`,
   `crypto trading bot`, `awesome trading bots`.
   Item selector `[data-testid="results-list"] > div`; fields
   `repo_path` (`h3 a::attr(href)`), `stars`
   (`a[href$="/stargazers"] span::text`), `description`
   (`div[class^="Content__"] span::text`).
   Result: **50 records, 47 unique repos, zero failures.**
2. `jobs/gh-repo-pages.json` — the home pages of the 12 most relevant
   repos (top of the search results, the four best-known bots, the
   awesome list, and the two liquidation-niche projects). One field:
   `article_html` = the page's `article.markdown-body` element (the
   rendered README). Result: **12 records, all HTTP 200, zero
   failures.** Feature bullets were then derived mechanically from
   that extracted HTML (every `li`'s full text, de-duplicated) into
   `derived-features.json` — the derivation is a text cleanup of the
   scrape output, not new data.

Selector notes (honest limits of the extraction):

- GitHub search-result descriptions are split by search-term highlight
  markup, and the tool's selector mode returns the first text segment,
  so descriptions in the raw search output are **partial first
  segments**. The competitor table below therefore characterizes each
  project from its own scraped README, not from the snippet.
- Star counts are GitHub's own abbreviated display values as scraped
  from the search pages (e.g. `57.6k`), not exact counts.
- One project (LickHunterPRO) has a README with no bullet lists at
  all — headings and links only — so no feature bullets could be
  extracted from it; its row says so.

Outputs saved under `~/workspace/open-scrape-agent/out/cascadefade-feature-scrape/`:

- `jobs/gh-search.json`, `jobs/gh-repo-pages.json` — the job files
- `search/gh-search.json` / `.csv` / `.md` + `search/report.md` — raw search results
- `repos/gh-repo-pages.json` / `.csv` / `.md` + `repos/report.md` — raw README extractions
- `derived-features.json` — per-repo headings + feature bullets derived from the above

## Competitor table — the 12 projects read in full

Stars are the scraped search-display values. "Top advertised features"
are the project's own README bullets, condensed; the full bullet lists
are in `derived-features.json`.

| Project | Stars | Top advertised features (from its README) | URL |
|---|---|---|---|
| freqtrade/freqtrade | 57.6k | Dry-run (paper) mode; backtesting; **ML strategy optimization** and FreqAI adaptive prediction models; **built-in WebUI to manage the bot**; **full Telegram control** (`/start`, `/stop`, `/status`, `/profit`, `/forceexit`, `/balance`, `/daily`); whitelist/blacklist coin selection; P&L in fiat; sqlite persistence; many supported exchanges, Hyperliquid among them | https://github.com/freqtrade/freqtrade |
| hummingbot/hummingbot | 21.5k | **Single-file Python strategies (Scripts)**; reusable **Controllers whose configs can be backtested, deployed, and tuned live while running**; Executors (position, DCA, grid, arbitrage, TWAP, LP building blocks); large connector taxonomy (CLOB CEX/DEX, AMM); **Condor AI harness** for agentic strategies; Hummingbot API; Docker install; interactive TUI client | https://github.com/hummingbot/hummingbot |
| jesse-ai/jesse | 8.9k | Simple strategy syntax + full indicator library; **Optimize Mode (parameter search with Optuna + Ray)**; **Monte Carlo analysis** and **rule significance testing**; metrics system; debug mode; **Jesse MCP — connect AI assistants (Claude, Cursor, VS Code…) directly to the project**; built-in code editor; interactive trading charts across backtest/paper/live; ML pipeline; research API + Jupyter | https://github.com/jesse-ai/jesse |
| Drakkar-Software/OctoBot | 7k | Configurable strategies (grids, DCA, baskets); **control from desktop, mobile, web, or Telegram**; visual UI to configure strategy details, markets, exchanges; backtesting, then paper live-test, then live; **TradingView connectors**; AI connectors (OpenAI/Ollama); social indicators; 15+ exchange integrations incl. Hyperliquid; multi-portfolio analysis | https://github.com/Drakkar-Software/OctoBot |
| Superalgos/Superalgos | 5.8k | Visual platform with **community plugins**; **online demo** (try without installing); **interactive searchable documentation, 1500+ pages**, in-app and web; documented headless-server daemon operation | https://github.com/Superalgos/Superalgos |
| CryptoSignal/Crypto-Signal | 5.7k | Technical-analysis signal engine (RSI, Ichimoku, SMA, EMA…); alerts incl. **SMS via Twilio**; modular code for strategy implementation; Docker install; `config.yml` configuration | https://github.com/CryptoSignal/Crypto-Signal |
| nkaz001/hftbacktest | 5.2k | **Tick-by-tick backtesting with full order-book reconstruction (Level-2 and Level-3 feeds)**; **feed/order latency models**; **order-queue-position fill simulation**; multi-asset and multi-exchange backtests; same code deployable to a live bot (Binance Futures, Bybit) | https://github.com/nkaz001/hftbacktest |
| botcrypto-io/awesome-crypto-trading-bots | 2.6k | Curated list — its categories are the ecosystem's table of contents: open-source bots, technical-analysis libraries, market-data libraries, API/data providers, charting libraries, development communities | https://github.com/botcrypto-io/awesome-crypto-trading-bots |
| enarjord/passivbot | 2.2k | **Configurable log levels** (`--log-level` 0–3, persistable in config, inherited by all subsystems); **documented metrics reference and monitor output**; **Equity Hard Stop Loss**; "unstucking" mechanism; trailing orders; separate live vs backtesting/optimization installs | https://github.com/enarjord/passivbot |
| galleonlabs/hypergrok-trading-desk | 673 | Hyperliquid trading desk: **human approval for every trade, by ticket id**, enforced outside the chat; trade-only API wallet (cannot withdraw); **limits file whose ceilings can only tighten, never loosen**; sizing on a stressed stop incl. slippage/fees; **testnet-first rehearsal** for each new action type; process and outcome graded separately in a journal | https://github.com/galleonlabs/hypergrok-trading-desk |
| CryptoGnome/LickHunterPRO | 145 | Liquidation-hunting bot (Bybit line; a v4 is advertised). README is headings/wiki links only — **no feature bullet list could be extracted**; headings show exchange support via ccxt | https://github.com/CryptoGnome/LickHunterPRO |
| BotsOnBlock/HyperLiquidation-Bot | 8 | Telegram bot for Hyperliquid liquidation notifications. Its own README "Improvement ideas" list: **let users choose the notification threshold**, **a command to show a wallet's overview**, use a database, monitor market-wide liquidations (not only backstop liquidations) | https://github.com/BotsOnBlock/HyperLiquidation-Bot |

The wider search (47 unique repos) also surfaced ccxt/ccxt at 45.1k —
a unified exchange **library**, not a bot, so it is excluded from the
feature comparison — and a long tail of small Hyperliquid bots
(market-maker bots at 176/174 stars, a template bot at 86). Full raw
results are in `search/gh-search.csv`.

## CascadeFade's current set (from its README, 2026-12-06)

Estimated liquidation map (labeled ESTIMATED), cascade tracking with
burn + rate, the gate (burn ≥ 0.80 and rate ≤ 25% of peak) with every
refusal recorded as a skip, tiered paper sizing with stop / 50%-retrace
TP / time stop, live dashboard (wallet, liq math, cascade meter,
cluster board, liquidation map, multi-timeframe chart, leverage stack,
decision trace, equity curve), demo mode on bundled sample data,
candle-based backtesting with a labeled model-on-model report, one-way
alerts (webhook / Telegram / Discord), CSV + HTML exports, status CLI,
full JSONL decision trace, Docker + compose, CI, MIT license,
paper-only by structure.

## Ranked gap list — features the scraped projects advertise that CascadeFade lacks

Ranked by (a) how many of the scraped top projects advertise the
feature, then (b) value to many users / production-grade quality.
Where (a) and (b) disagree, the note says why the rank moved.

### 1. A pluggable strategy framework — evidence: 4 of 12
freqtrade (user strategies + ML optimization), hummingbot (Scripts /
Controllers / Executors), jesse (strategy syntax is the product),
OctoBot (grids, DCA, baskets, all configurable). CascadeFade ships
exactly one hard-coded strategy (the cascade fade). Every large
project in the scrape is a *framework other people's strategies run
on*; that is the single biggest structural difference, and the
biggest lever for "useful to many people."

### 2. Two-way chat control (Telegram bot commands) — evidence: 2 of 12, incl. the 57.6k leader
freqtrade: "Manageable via Telegram" with `/start`, `/stop`,
`/status`, `/profit`, `/forceexit`, `/balance`, `/daily`. OctoBot:
"Control OctoBot from desktop, mobile, web, or Telegram."
CascadeFade's Telegram support is one-way alerts only — the desk
cannot be asked for status, paused, or queried from the phone it
already pings.

### 3. Manage the desk from the Web UI, not only view it — evidence: 3 of 12
freqtrade: "Builtin WebUI to manage your bot." OctoBot: configure
"the details of their strategy and its traded markets and
exchange(s)" in the UI. hummingbot: controller configs "tuned live
while running." CascadeFade's dashboard is read-only; every
parameter change means editing `config.json` and restarting.

### 4. Account-level risk guardrails — evidence: 2 of 12, one of them the closest niche analog
passivbot: "Equity Hard Stop Loss." hypergrok-trading-desk:
"Ceilings you cannot trade through. Your limits file can tighten
the desk's caps, never loosen them." CascadeFade has per-trade
stops and tiered sizing, but no account-level halt: no max daily
loss, no drawdown kill switch, no ceilings file. Cheap to add,
and it is what "production-grade" means for anything that runs
unattended — in paper today, and doubly if real money is ever
decided on separately.

### 5. Strategy parameter optimization — evidence: 2 of 12
freqtrade: "Strategy Optimization by machine learning… optimize
your buy/sell strategy parameters with real exchange data." jesse:
"Optimize Mode: Search strategy parameters efficiently with Optuna
and parallel processing." CascadeFade's gate thresholds
(0.80 burn, 25% rate, tier cut-offs) are hand-set constants in
config; the backtester runs one configuration at a time, so there
is no way to ask "which gate settings would have done best?" —
the first question a research user asks.

### 6. Backtest realism: order-book replay with latency and fill models — evidence: 1 of 12 (the specialist)
hftbacktest (5.2k): tick-by-tick simulation, full order-book
reconstruction from Level-2/Level-3 feeds, feed and order latency
models, queue-position fill simulation. CascadeFade's own honest
limits #4–#5 concede the gap: paper fills at mark with no
slippage, fees, or latency, and backtests expand candles into
synthetic prints. Recording the live book/trades the desk already
receives and replaying *that* is the evidenced path out of
model-on-model.

### 7. Backtest statistics: Monte Carlo + significance testing — evidence: 1 of 12
jesse: "Monte Carlo Analysis: Stress-test your strategies with
trade-order shuffling and candles-based simulations to distinguish
skill from luck," plus "Rule Significance Testing" and a "Metrics
System." CascadeFade's backtest report stops at trades / win rate /
PnL / equity curve. For a project whose whole identity is an
honest paper record, luck-vs-skill statistics are on-brand and
evidenced.

### 8. Operator observability: configurable logging + a metrics surface — evidence: 1 of 12
passivbot documents `--log-level {0–3}`, a config-persisted
logging level inherited by all subsystems, a "Metrics reference,"
and monitor output. CascadeFade's own code (checked for this
report) uses no logging framework and no log levels, and the
dashboard exposes `/api/state` JSON but no metrics endpoint and
no documented monitoring contract. Ranked on one project's
evidence, but it is the standard production-ops pack, and this
desk already runs unattended 24/7.

### 9. Multi-exchange support — evidence: 4 of 12 (ranked below its count, deliberately)
freqtrade (long exchange list, Hyperliquid included), OctoBot
("15+ exchange integrations"), hummingbot (a whole connector
taxonomy), Crypto-Signal (500+ coins across many exchanges).
By evidence count this ties for #1 — but CascadeFade's model is
Hyperliquid-specific (its OI/cluster estimator is built on
Hyperliquid's public data shapes), so for *this* desk it is a
long-term direction, not the next feature. Listed because the
evidence is overwhelming, ranked where its value-to-this-project
actually sits.

### 10. Dedicated documentation: config reference, troubleshooting, searchable docs — evidence: 4 of 12
freqtrade has a full Documentation section; hummingbot maintains
a docs site with FAQ, Troubleshooting Guide, and Glossary;
passivbot documents a Configuration reference, Troubleshooting,
and Metrics reference; Superalgos advertises "interactive and
searchable documentation counting over 1500 pages." CascadeFade
has one (good) README and no config reference beyond it — as the
config grows, this becomes the adoption bottleneck.

### 11. AI-assistant access to the desk (MCP) — evidence: 2 of 12
jesse: "Jesse MCP: Connect Claude, Codex, Cursor, VS Code, Zed,
and other MCP-compatible AI assistants directly to your local
Jesse project." hummingbot: "Condor: AI harness for building and
running agentic strategies." CascadeFade's state is reachable
only through its dashboard JSON; an MCP read surface over the
decision trace and wallet would let users interrogate the desk
from the assistants they already use.

### 12. Niche items from the liquidation niche itself — evidence: 1–2 of 12, small but direct
- **User-set alert thresholds + a wallet-overview command** —
  BotsOnBlock/HyperLiquidation-Bot's own "Improvement ideas"
  list, i.e. the direct niche competitor's published roadmap:
  "Allow users to choose the threshold to be notified for,"
  "Add a command to show a wallet's overview." CascadeFade's
  alert events are fixed, and its wallet overview lives only in
  the dashboard/status CLI.
- **Inbound signal webhooks (TradingView-style)** — OctoBot's
  "TradingView connectors to automate trades from TradingView
  indicators or strategies." CascadeFade has outbound webhooks
  only; nothing external can signal the desk.

## Deliberately NOT listed as gaps

- **Live trading.** Most top bots headline it (freqtrade dry-run
  exists because live is the default; OctoBot's flow ends at
  "Execute it on a real exchange account"). CascadeFade is
  paper-only **by the user's explicit decision**, and its README
  already documents what live trading would require as a separate
  project. The scrape does not change that decision.
- **Coin whitelist/blacklist and per-coin toggles** — freqtrade
  advertises them; CascadeFade already has them
  (`universe.disabled`, candidate ranking).
- **A historical heatmap of past cluster maps** — carried in
  `docs/FEATURE-RESEARCH.md` as future work; this scrape found
  no competitor evidence for or against it, so it stays where
  it was tracked.

## Method caveats

- Only features evidenced in the saved scrape output are listed.
  Anything a project offers but does not advertise in its README
  is invisible to this method.
- The awesome list (`botcrypto-io/awesome-crypto-trading-bots`)
  was used as landscape evidence (its categories), not as a
  feature source.
- Star counts are GitHub's abbreviated display values at scrape
  time (2026-12-06 ~18:34 UTC).

## Built — addendum, 2026-12-06

All 12 gaps above were built the same day they were scraped. The
paper-only structure is unchanged: nothing below adds a wallet, keys,
signing, or a real order path. Test suite: 49 → 132 tests, all green.

| # | Gap | Closed by | Notes |
|---|---|---|---|
| 1 | Pluggable strategy framework | `f737e16` | `StrategyBase` + registry; `cascade_fade` default, `pullback` ships as the second strategy; `strategy.name` selects, switchable live from the UI |
| 2 | Two-way Telegram control | `5746fde` | Long-poll commands `/status /balance /wallet /profit /daily /stop /start`, configured chat only, off by default |
| 3 | Manage from the Web UI | `fdf637a` | Whitelisted settings applied live, persisted to `data/settings.json`, optional `CASCADEFADE_SETTINGS_TOKEN`; local-only risk stated in UI copy and docs |
| 4 | Account-level risk guardrails | `9c3b6c3` | Equity hard stop (closes positions), max daily loss, operator halt, tighten-only `ceilings.json` — all enforced in the broker |
| 5 | Parameter optimization | `aef0880` | `main.py optimize` grid/random over gate + exit params, scored by the backtester, overfitting warning printed on every report |
| 6 | Backtest realism | `9643843` | Fill model: latency (later-print fills), queue position (fills can MISS), slippage, fees — configurable, defaults reproduce legacy fills; assumptions printed |
| 7 | Monte Carlo + significance | `7afb3d7` | `main.py montecarlo`: bootstrap distributions, order-shuffle drawdown, sign-flip p-value, plain-language read |
| 8 | Operator observability | `dba916f` | `cascadefade.*` leveled logging (config/env), `/health`, `/metrics` (Prometheus) |
| 9 | Multi-exchange support | `795a3ff` | Adapter interface + Hyperliquid production adapter + **OKX public-REST adapter, verified live from the build machine 2026-12-06** (universe/ctx/candles/books; 544-instrument universe). Bybit and Binance public APIs are geo-blocked from that machine, so OKX is the second venue. REST data only — the live desk stays Hyperliquid |
| 10 | Dedicated docs | `1bf5dfe` | `docs/CONFIGURATION.md`, `docs/OPERATIONS.md`, `docs/TROUBLESHOOTING.md`, `docs/STRATEGY-AUTHORING.md` |
| 11 | MCP / AI-assistant access | `02e09c8` | `main.py mcp` — stdio MCP, five read-only tools; no trade controls exist |
| 12 | Niche items | `fdf637a`, `4885823`, `02e09c8` | `POST /signal` webhook (annotation only, never bypasses the gate), user-set cascade alert floors (`cascade_min_cluster_usd` / `cascade_min_pull`), wallet overview (`main.py wallet`, Telegram `/wallet`, MCP `desk_wallet`) |

Honest remainders: the OKX adapter is REST-only (no OKX websocket
desk; the cluster model stays calibrated to Hyperliquid data), the
backtest fill model is still a model (limit #4/#5 in the README), and
the settings UI's security model is "localhost + optional token" —
all stated where a user will meet them.
