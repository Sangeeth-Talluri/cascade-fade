<p align="center">
  <img src="assets/logo.png" alt="CascadeFade logo" width="150">
</p>

<h1 align="center">CascadeFade</h1>

<p align="center">
  A paper-trading desk that hunts liquidation cascades on Hyperliquid perpetuals — and fades them only after the burn.
</p>

<p align="center">
  <a href="https://github.com/Sangeeth-Talluri/cascade-fade/actions/workflows/ci.yml"><img src="https://github.com/Sangeeth-Talluri/cascade-fade/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.12-blue" alt="Python 3.12">
  <img src="https://img.shields.io/badge/mode-PAPER%20ONLY-yellow" alt="Paper trading only">
</p>

CascadeFade reads **public** Hyperliquid market data, estimates where
liquidation clusters sit, waits for a cascade to burn itself out, and
simulates "fade" trades against a paper account that starts at **$250**.
It never connects a wallet, never holds a private key, never signs
anything, and never calls the exchange (order) endpoint. There is no code
path in this project that can place a real order.

![CascadeFade dashboard in demo mode — paper wallet, estimated cluster board, cascade meter at burn 1.00, and a decision trace showing the closed take-profit fade](assets/dashboard.png)

*The dashboard in demo mode: the scripted SOL cascade burned out, passed the gate, and the paper fade closed at take-profit (+$71 on the $250 paper account, all simulated). Run `main.py demo` to see the desk fully populated on bundled sample data — every panel live, no network needed. Demo data is labeled DEMO in the UI.*

> **Risk disclaimer.** This is a research and education tool for studying
> liquidation-cascade mechanics, not financial advice and not a money
> machine. Most short-term traders lose money. The strategy model here is
> unproven; the clusters it trades on are estimates (see the honest
> limits below). Do not risk money you cannot afford to lose, here or
> anywhere else.

## Features

- [x] **Estimated liquidation map** — clusters built from real open interest, split across leverage tiers, labeled (ESTIMATED) everywhere
- [x] **Cascade tracking** — burn (liquidated $ ÷ cluster $) and flow rate vs. peak, per cascade, in real time
- [x] **THE GATE** — a fade is taken only when burn ≥ 0.80 *and* flow has fallen to ≤ 25% of peak; every refusal is recorded as a skip with its numbers
- [x] **Tiered paper sizing** — risk = equity × 2% × tier (0.5 / 1.0 / 1.5), stop just beyond the cascade extreme, 50%-retrace take-profit, time stop
- [x] **Live dashboard** — wallet, liq math, cascade meter, cluster board, liquidation map, multi-timeframe chart, leverage stack, decision trace, equity curve
- [x] **Demo mode** — the full desk on bundled sample data, zero network, every panel populated
- [x] **Backtesting** — the gate/burn model replayed over historical candles, with an honestly-labeled results report
- [x] **Alerts** — webhook, Telegram, and Discord notifications on cascade detection, gate passes, and position closes (off by default, secrets from env only)
- [x] **Exports** — trade/decision CSVs and a standalone HTML report, from the CLI or the dashboard
- [x] **Status CLI** — one command answers: feed up? wallet? open positions?
- [x] **Full decision trace** — every watch, evaluation, skip, order, and close is written to JSONL and survives restarts
- [x] **Pluggable strategies** — the gate is one strategy in a registry; a second, pullback strategy ships to prove the plug point (`strategy.name`)
- [x] **Risk guardrails** — equity hard stop, max daily loss, and a tighten-only `ceilings.json` the strategy cannot exceed, enforced in the broker
- [x] **Dashboard settings panel** — edit gate thresholds, risk %, exits, per-coin toggles and the active strategy live; persisted, local-only, token-gateable
- [x] **Two-way Telegram control** — `/status /balance /wallet /profit /daily /stop /start` from the configured chat only (off by default)
- [x] **Backtest fill model** — optional latency, queue-position (fills can miss), slippage and fees on backtest fills; assumptions printed on every report
- [x] **Optimizer + Monte Carlo** — grid/random parameter search with an overfitting warning, and bootstrap/significance statistics that separate the record from the luck
- [x] **Observability** — leveled logging, `/health`, and Prometheus-format `/metrics`
- [x] **Exchange adapters** — Hyperliquid in production; an OKX public-REST adapter (verified live) for backtest data via `--exchange okx`
- [x] **MCP server** — read-only desk tools (`main.py mcp`) so an AI assistant can query status, positions, decisions and the wallet
- [x] **Signal webhook** — `POST /signal` records external (e.g. TradingView-style) signals into the decision trace — annotation only, never an order
- [x] **Proof pipeline** — `main.py proof`: walk-forward backtest + journal + kill criteria on real funding/candle data; funding harvest UNPROVEN (+0.12% OOS), vol breakout DEAD (-7.58% OOS) — see [strategy research](docs/STRATEGY-RESEARCH.md) and [proof roadmap](docs/ROADMAP-PROOF.md)
- [x] **Docs set** — [configuration reference](docs/CONFIGURATION.md), [operations runbook](docs/OPERATIONS.md), [troubleshooting](docs/TROUBLESHOOTING.md), [strategy authoring](docs/STRATEGY-AUTHORING.md)

## Quickstart — Docker

```bash
git clone https://github.com/Sangeeth-Talluri/cascade-fade.git
cd cascade-fade
docker compose up --build
```

Dashboard: **http://localhost:8787** (host localhost only; the paper
wallet persists in a named volume).

Just want to look? The demo needs no network at all:

```bash
docker compose --profile demo up demo     # dashboard on http://localhost:8788
```

> Note: the Docker path was authored carefully but not yet verified on a
> Docker host — reports welcome.

## Quickstart — native

```bash
git clone https://github.com/Sangeeth-Talluri/cascade-fade.git
cd cascade-fade
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh            # or: .venv/bin/python main.py [--fresh] [--port 8787]
```

## Commands

| Command | What it does |
|---|---|
| `main.py` / `main.py run` | Live desk on public Hyperliquid data |
| `main.py demo` | Full desk on bundled sample data (no network) |
| `main.py backtest --coin SOL --hours 24` | Replay the model over historical candles (`--exchange okx` for OKX data) |
| `main.py optimize --coin SOL --hours 24` | Grid/random parameter search over backtests |
| `main.py montecarlo` | Bootstrap + significance statistics over the trade record |
| `main.py wallet` | Paper wallet overview (equity, margin, positions) |
| `main.py mcp` | Read-only MCP server on stdio for AI assistants |
| `main.py export` | Write `trades.csv`, `decisions.csv`, `summary.html` from the store |
| `main.py status` | One-shot feed / wallet / positions summary |
| `main.py memecoin` | Paper memecoin scanner simulation (six-module score, >65 gate, -14% stop) |

The dashboard also serves the exports at `/export/trades.csv`,
`/export/decisions.csv`, and `/export/summary.html`.

## Memecoin scanner (paper simulation)

`main.py memecoin` rebuilds the viral "AI bot scans fresh memecoins while
you sleep" recipe as a paper desk: six scoring modules (dev wallet,
liquidity/LP burn, holders, volume quality, social buzz, sell-test),
composite score > 65, spot only, one position, -14% stop, hard vetoes
(honeypot, repeat rugger, unburned LP). Fills model fees + slippage, and
**rugs gap through the stop** — a drained pool pays you near zero, not
-14%. On honest synthetic base rates (12% rug, 8% honeypot, 10% pump,
70% fade; noisy features), 30 seeded 6-hour runs turned a $40 paper
account into a **median $5.31, profitable 0/30**. That is the expected
outcome of this strategy shape; screenshots claiming $40 -> $1,328
overnight are survivorship, not a system. PAPER / ESTIMATED only — no
wallet, no keys, no real orders, ever.

## The honest limits (read this before believing any number)

1. **There is no public liquidation feed.** Hyperliquid's public API does
   not publish liquidation events: the public trades stream carries no
   liquidation flag, and liquidation events exist only inside per-user
   streams (for that user's own account). Anyone who tells you their bot
   reads "the liquidation feed" from the public API is estimating,
   whether they say so or not.
2. **Clusters are ESTIMATES.** The map is built from real open interest,
   but the split of that OI across leverage tiers and the "average
   entry = mark price" anchor are assumptions. The dashboard labels
   every cluster **(ESTIMATED)**.
3. **Liquidated $ is an ESTIMATE.** During a cascade, the desk counts
   trade volume printing at/beyond the cluster level as estimated
   liquidation flow. Real cascades also include liquidations executed
   through the book in ways this estimator cannot separate from ordinary
   aggressive flow.
4. **Live paper fills are simulated at mark price** — no slippage, no
   fees, no partial fills, no latency. Real fills would be worse.
   Backtests can *model* those costs (latency, queue position,
   slippage, fees — all configurable, all zero by default), but a
   fill model is still a model, not the book.
5. **Backtests are model-on-model.** The public API has no historical
   open interest or book depth, so backtests assume constant OI and
   depth and expand candles into synthetic prints. Results show how the
   gate behaves on historical price paths — they are indicative only,
   never a promise.
6. **The optimizer's winner is the most overfit row** until it is
   validated on windows that were not searched. The tool prints this
   warning on every report; believe it.
7. **Monte Carlo describes the record, not the future.** It resamples
   the trades that already happened (paper or backtest) — statistics
   do not launder the assumptions those trades were made under.
8. **The settings UI is a local operator tool.** It binds localhost by
   default; opening the bind without `CASCADEFADE_SETTINGS_TOKEN`
   hands desk settings to anyone who can reach the port. The MCP
   server is read-only by design, and Telegram control can halt paper
   entries but can never touch real money — there is none here.
9. **Multi-exchange means data, not a second live desk.** The OKX
   adapter is public REST (universe/context/candles/books, verified
   live 2026-12-06) feeding the backtester; the live websocket desk
   and the cluster model are Hyperliquid-only.

This project models a desk design described in a social-media post (a
liquidation-hunting desk said to have turned $250 into $5,291 in 13.5
hours, +$141,262 all-time). Those returns are **unverified claims by the
poster, not evidence** — and nothing in this repo reproduces or endorses
them.

## How it works

### Data (public, no account)
- REST `POST https://api.hyperliquid.xyz/info`
  `{"type":"metaAndAssetCtxs"}` → universe + per-coin funding, open
  interest (in coin units), mark price. Polled on a cadence for OI/map
  rebuilds. `{"type":"candleSnapshot"}` seeds the candles.
- Websocket `wss://api.hyperliquid.xyz/ws` → `trades`, `l2Book`, and
  `candle` subscriptions for the 8-coin universe, with app-level ping
  and reconnect/backoff. (Shapes verified against the official
  Hyperliquid API documentation and against the live API.)

### Universe
8 perps: BTC, ETH, SOL, HYPE are required; the remaining slots are
filled by open-interest $ ranking from a candidate list of liquid majors
in `config.json`. Any coin can be switched off with `universe.disabled`.
On 2026-12-05 the live pick was BTC, ETH, SOL, HYPE, ZEC, NEAR, XRP,
LINK.

### The liquidation map (the model)
For each coin: `OI $ = openInterest (coins) × markPx`. Split 50/50
long/short (`model.long_share`), distribute each side across leverage
tiers (`model.leverage_distribution`: 5x 15%, 10x 25%, 20x 30%, 25x 15%,
50x 15% — an assumption, configurable), anchor each tier's average entry
at the current mark, and compute its liquidation price:

- long liq  = entry × (1 − 1/lev + mmr)
- short liq = entry × (1 + 1/lev − mmr),  mmr = 0.50% (isolated margin)

Each tier is one **cluster**: a price level with an estimated $ amount.
The map rebuilds every `model.map_refresh_seconds` (60s).

### Pull score
`Pull = cluster $M ÷ (distance % from mark × book depth $M)`
Book depth = $ value of all l2Book levels within ±2% of mark, both sides
(`model.depth_band_pct`). Higher pull = a bigger pile of leveraged
money, closer, over a thinner book.

### Cascades, burn, rate
A cascade starts when trades print through a cluster level. While it
runs, trade notional at/beyond the level accumulates as estimated
liquidated $ (capped at the cluster size).

- `burn = liquidated $ ÷ cluster $`
- `rate = liquidated $ in the trailing 60s`, `rate_frac = rate ÷ peak rate`

### THE GATE — the one check before any order
Enter a fade **only** when `burn ≥ 0.80` **and** `rate ≤ 25% of peak` —
the cascade must be finished, not still eating stops. Otherwise the
evaluation is written to the decision trace as a **skip** with the
numbers. Direction: fade the liquidated side (long liquidations → go
LONG; short liquidations → go SHORT).

### Size
`risk $ = equity × 2% × tier`, tier = 0.5 if burn < 0.85; 1.0 if
burn ≥ 0.85; 1.5 if burn ≥ 0.85 and cluster ≥ $20M.
"At risk" = the $ lost if price reaches the stop. The stop sits just
beyond the cascade extreme (`exits.stop_buffer_pct` = 0.15%), so
`notional = risk $ ÷ (|entry − stop| / entry)`; margin = notional ÷ 10x
(simulated leverage, informational).

### Exits
- **Take profit:** 50% retrace (`exits.tp_retrace`) from the cascade
  extreme back toward the pre-cascade price.
- **Stop:** price crosses the stop beyond the cascade extreme.
- **Time stop:** `exits.max_hold_seconds` (1800s).

### Records
Every evaluation (map watch, cascade eval with gate verdict, order,
close, cascade close) is appended to `data/decisions.jsonl`;
opens/closes to `data/trades.jsonl`; equity points to
`data/equity.jsonl`; the paper wallet persists in `data/state.json`
across restarts.

## Demo mode

```bash
.venv/bin/python main.py demo
```

The real tracker, strategy, broker, and dashboard run on a synthetic,
seeded market: prices walk, books are synthesized, and one coin runs a
scripted cascade — through its estimated cluster, burn, gate pass, fade,
take-profit. The UI carries a DEMO banner, the snapshot is flagged
`"demo": true`, and the paper store is a throwaway temp dir. It's the
fastest way to see every panel working.

## Backtesting

```bash
.venv/bin/python main.py backtest --coin SOL --hours 24 --out report.json
.venv/bin/python main.py backtest --coin SOL --candles-json candles.json
```

Replays the gate/burn model over historical candles and prints trades,
win rate, PnL, skips vs. fades, and the equity curve. Read the labeling:
constant assumed OI and depth, synthetic prints expanded from candles —
**model-on-model, indicative only** (see honest limit #5). A fill
model is available when you want the fills to hurt more realistically:

```bash
.venv/bin/python main.py backtest --coin SOL --hours 24 \
    --latency-ms 250 --queue-usd 50000 --slippage-bps 5 --fee-bps 4.5
.venv/bin/python main.py backtest --coin SOL --hours 5 --exchange okx
```

Latency delays entries to later prints; the queue model requires a
configurable $ amount to trade through the entry level before a fill
counts — otherwise the fill is reported MISSED. Every report prints
its fill assumptions and filled/missed counts.

## Alerts

Off by default. Enable in `config.json` (`alerts.enabled`) and provide
destinations through the environment — never in committed config:

| Channel | Environment variables |
|---|---|
| Generic webhook | `CASCADEFADE_WEBHOOK_URL` |
| Telegram | `CASCADEFADE_TELEGRAM_BOT_TOKEN`, `CASCADEFADE_TELEGRAM_CHAT_ID` |
| Discord | `CASCADEFADE_DISCORD_WEBHOOK_URL` |

Events: `cascade_detected`, `order_opened` (gate pass), `position_closed`.
A dead alert endpoint never breaks the desk — delivery failures are
swallowed by design. Cascade alerts can be floored with
`alerts.cascade_min_cluster_usd` / `alerts.cascade_min_pull` so only
large, high-pull cascades page you.

Two-way control is separate: with `telegram_control.enabled`, the
same bot also *answers* — `/status /balance /wallet /profit /daily
/stop /start` — from the configured chat id only.

## Config (`config.json`)
Every knob lives in one file: starting equity, risk %, simulated
leverage, universe (required / candidates / disabled), mmr, leverage
distribution, long/short split, depth band, map refresh cadence, cascade
band/rate window/timeout, gate thresholds, tier thresholds, exit rules,
tick rate, dashboard port, demo seed, backtest assumptions, alerts.
The full reference — including risk ceilings, the strategy registry,
Telegram control, and the dashboard's live-editable subset — is in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

The suite covers the spec's worked examples as vectors (liq prices
230.38 / 41.284, pull 2.01, burn 0.88, size $62.84), gate boundaries,
the cascade tracker, the paper broker, demo mode, alerts, exports,
status, and the backtester — plus the strategy registry, risk
guardrails and ceilings, dashboard settings, Telegram control, the
backtest fill model, the optimizer, Monte Carlo statistics, the
exchange adapters, the MCP server, and the signal webhook. CI runs it
on every push.

## What real trading WOULD require (not built, deliberately)
- A Hyperliquid account and an **agent/API wallet** whose key can sign
  orders, plus the `/exchange` endpoint with EIP-712 signing.
- A separate, explicit decision to risk real money, position/margin
  controls, and a kill switch.

None of that exists here. Adding it is a separate project with a
separate decision — this desk's job is to prove the model in paper
first.

## Contributing

Issues and pull requests are welcome — especially reports from Docker
hosts, new exchange-data sanity checks, and improvements to the cluster
estimator. Please keep the honesty rules: estimates labeled, no
performance claims without reproducible evidence, paper mode only.

## License

MIT — see [LICENSE](LICENSE).
