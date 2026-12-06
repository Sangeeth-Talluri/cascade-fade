# CascadeFade

A paper-trading desk that hunts liquidation cascades on Hyperliquid perpetuals — and fades them only after the burn.

**PAPER TRADING ONLY.** This desk reads *public* Hyperliquid market data,
estimates where liquidation clusters sit, waits for a cascade to burn itself
out, and simulates "fade" trades against a paper account that starts at
**$250**. It never connects a wallet, never holds a private key, never signs
anything, and never calls the exchange (order) endpoint. There is no code
path in this project that can place a real order.

It is a model of the desk described in a social-media post the user shared
(a "FABLE // HYPERLIQUID" liquidation-hunting desk). That post's returns
($250 → $5,291 in 13.5 hours, +$141,262 all-time) are **unverified claims by
the poster, not a promise and not evidence**. Most short-term traders lose
money. Treat this project as an instrument for studying cascade mechanics,
not as a money machine.

---

## The honest limits (read this first)

1. **There is no public liquidation feed.** Hyperliquid's public API does not
   publish liquidation events: the public trades stream carries no
   liquidation flag, and liquidation events exist only inside per-user
   streams (for that user's own account). Anyone who tells you their bot
   reads "the liquidation feed" from the public API is estimating, whether
   they say so or not.
2. **Clusters are ESTIMATES.** The map is built from real open interest, but
   the split of that OI across leverage tiers and the "average entry = mark
   price" anchor are assumptions (see below). The dashboard labels every
   cluster **(ESTIMATED)**.
3. **Liquidated $ is an ESTIMATE.** During a cascade, the desk counts trade
   volume printing at/beyond the cluster level as estimated liquidation
   flow. Real cascades also include liquidations executed through the book
   in ways this estimator cannot separate from ordinary aggressive flow.
4. **Paper fills are simulated at mark price** — no slippage, no fees, no
   partial fills, no latency. Real fills would be worse.

## How it works

### Data (public, no account)
- REST `POST https://api.hyperliquid.xyz/info`
  `{"type":"metaAndAssetCtxs"}` → universe + per-coin funding, open interest
  (in coin units), mark price. Polled on a cadence for OI/map rebuilds.
  `{"type":"candleSnapshot"}` seeds the 1m candles.
- Websocket `wss://api.hyperliquid.xyz/ws` → `trades`, `l2Book`, and
  `candle` (1m) subscriptions for the 8-coin universe, with app-level ping
  and reconnect/backoff. (Shapes verified against the official docs at
  docs.hyperliquid.xyz and against the live API.)

### Universe
8 perps: BTC, ETH, SOL, HYPE are required; the remaining slots are filled
by open-interest $ ranking from a candidate list of liquid majors in
`config.json`. On 2026-12-05 the live pick was
BTC, ETH, SOL, HYPE, ZEC, NEAR, XRP, LINK.

### The liquidation map (the model)
For each coin: `OI $ = openInterest (coins) × markPx`. Split 50/50 long/short
(`model.long_share`), distribute each side across leverage tiers
(`model.leverage_distribution`: 5x 15%, 10x 25%, 20x 30%, 25x 15%, 50x 15% —
an assumption, configurable), anchor each tier's average entry at the current
mark, and compute its liquidation price:

- long liq  = entry × (1 − 1/lev + mmr)
- short liq = entry × (1 + 1/lev − mmr),  mmr = 0.50% (isolated margin)

Each tier is one **cluster**: a price level with an estimated $ amount.
The map rebuilds every `model.map_refresh_seconds` (60s).

### Pull score
`Pull = cluster $M ÷ (distance % from mark × book depth $M)`
Book depth = $ value of all l2Book levels within ±2% of mark, both sides
(`model.depth_band_pct`). Higher pull = a bigger pile of leveraged money,
closer, over a thinner book.

### Cascades, burn, rate
A cascade starts when trades print through a cluster level. While it runs,
trade notional at/beyond the level accumulates as estimated liquidated $
(capped at the cluster size).

- `burn = liquidated $ ÷ cluster $`
- `rate = liquidated $ in the trailing 60s`, `rate_frac = rate ÷ peak rate`

### THE GATE — the one check before any order
Enter a fade **only** when `burn ≥ 0.80` **and** `rate ≤ 25% of peak` — the
cascade must be finished, not still eating stops. Otherwise the evaluation
is written to the decision trace as a **skip** with the numbers. Direction:
fade the liquidated side (long liquidations → go LONG; short liquidations →
go SHORT).

### Size
`risk $ = equity × 2% × tier`, tier = 0.5 if burn < 0.85; 1.0 if burn ≥ 0.85;
1.5 if burn ≥ 0.85 and cluster ≥ $20M.
"At risk" = the $ lost if price reaches the stop. The stop sits just beyond
the cascade extreme (`exits.stop_buffer_pct` = 0.15%), so
`notional = risk $ ÷ (|entry − stop| / entry)`; margin = notional ÷ 10x
(simulated leverage, informational).

### Exits (the spec left these open; chosen simple + configurable)
- **Take profit:** 50% retrace (`exits.tp_retrace`) from the cascade extreme
  back toward the pre-cascade price.
- **Stop:** price crosses the stop beyond the cascade extreme.
- **Time stop:** `exits.max_hold_seconds` (1800s).

### Records
Every evaluation (map watch, cascade eval with gate verdict, order, close,
cascade close) is appended to `data/decisions.jsonl`; opens/closes to
`data/trades.jsonl`; equity points to `data/equity.jsonl`; the paper wallet
persists in `data/state.json` across restarts.

## Run it

```bash
cd hyperliquid-liq-desk
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh            # or: .venv/bin/python main.py [--fresh] [--port 8787]
```

Dashboard: **http://localhost:8787** — WALLET, LIQ MATH, CASCADE METER,
CLUSTER BOARD, LIQUIDATION MAP, CHART (1m candles + estimated liq levels),
LEVERAGE STACK, DECISION TRACE, OUTCOMES, EQUITY TODAY. Dark, self-contained,
no external assets.

Tests: `.venv/bin/python -m unittest discover -s tests` — 29 tests,
including the spec's worked examples as vectors (liq prices 230.38 / 41.284,
pull 2.01, burn 0.88, size $62.84) and gate boundary tests.

## Config (`config.json`)
Every knob lives in one file: starting equity, risk %, simulated leverage,
universe, mmr, leverage distribution, long/short split, depth band, map
refresh cadence, cascade band/rate window/timeout, gate thresholds, tier
thresholds, exit rules, tick rate, dashboard port.

## What real trading WOULD require (not built, deliberately)
- A Hyperliquid account and an **agent/API wallet** whose key can sign
  orders, plus the `/exchange` endpoint with EIP-712 signing.
- The user's explicit decision to risk real money, position/margin controls,
  and a kill switch.
None of that exists here. Adding it is a separate project with a separate
decision — this desk's job is to prove the model in paper first.
