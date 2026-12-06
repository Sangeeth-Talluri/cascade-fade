# RUN EVIDENCE — 2026-12-05

## Unit tests (offline, deterministic)
`.venv/bin/python -m unittest discover -s tests` → **29 tests, all passing**,
including every worked example from the spec as a test vector:

- 20x long entry 241.24 → liq **230.38** ✓
- 20x short entry 39.506 → liq **41.284** ✓
- Pull: 41.7 ÷ (3.44 × 6.02) = **2.01** ✓
- Burn: 36.9 ÷ 41.7 = **0.88** ✓
- Size: equity $2,094.82, burn 0.88, cluster $41.7M → tier 1.5 → **$62.84** ✓
  (also exercised end-to-end through the strategy: a paper LONG opens with
  risk_usd = 62.84)
- Gate boundaries: burn 0.79 → skip; rate 26% → skip; burn 0.80 + rate 25% →
  enter; a running cascade (burn 0.30, rate at peak) → skip, no position ✓

## Live API — what was verified against the real feed
**2026-12-05 16:25 UTC** — `POST https://api.hyperliquid.xyz/info
{"type":"metaAndAssetCtxs"}` succeeded from this machine (72,733 bytes).
Real values from that response:

- Universe: 235 listed perps, 179 active. BTC, ETH, SOL, HYPE all listed.
- `openInterest` confirmed to be in **coin units** (BTC: 50,747 BTC ×
  $42,365 ≈ $2.15B — the only sane reading).
- Desk universe selected from live OI: **BTC, ETH, SOL, HYPE, ZEC, NEAR,
  XRP, LINK**.

Maps built by the desk's own model code from that real snapshot
(all clusters ESTIMATED, per the model):

| coin | mark | OI $ | nearest est. cluster | biggest est. cluster |
|---|---|---|---|---|
| BTC | 42,365 | $2,149.9M | long 50x @ 41,729.5 = $161.2M | long 20x @ 40,458.6 = $322.5M |
| ETH | 1,286.56 | $966.2M | long 50x @ 1,267.26 = $72.5M | long 20x @ 1,228.66 = $144.9M |
| SOL | 54.161 | $225.7M | long 50x @ 53.3486 = $16.9M | long 20x @ 51.7238 = $33.9M |
| HYPE | 56.7084 | $1,079.2M | long 50x @ 55.8578 = $80.9M | long 20x @ 54.1565 = $161.9M |
| ZEC | 755.737 | $218.4M | long 50x @ 744.401 = $16.4M | long 20x @ 721.729 = $32.8M |
| NEAR | 2.56165 | $75.5M | long 50x @ 2.52323 = $5.7M | long 20x @ 2.44638 = $11.3M |
| XRP | 0.70945 | $45.0M | long 50x @ 0.698808 = $3.4M | long 20x @ 0.677525 = $6.8M |
| LINK | 6.94317 | $22.6M | long 50x @ 6.83902 = $1.7M | long 20x @ 6.63073 = $3.4M |

## Dashboard — verified serving
The dashboard server was run with a snapshot built from the real 16:25 UTC
API response: page served at http://localhost:8787 (12,865 bytes), all
panels present (WALLET, LIQ MATH, CASCADE METER, CLUSTER BOARD, LIQUIDATION
MAP, DECISION TRACE, CHART, LEVERAGE STACK, OUTCOMES, EQUITY TODAY, PAPER
MODE banner), and `/api/state` returned the full structure: 8 coins,
10 clusters per coin (5 leverage tiers × 2 sides), leverage stack,
paper wallet at $250.00. Pull scores read 0.0 in this offline check because
book depth needs the live l2Book stream — expected, not a defect.

## What could NOT be completed in this environment
After the successful 16:25 UTC fetch, this sandbox's route to
`api.hyperliquid.xyz` began timing out at the HTTP/TLS level (REST and
websocket handshake alike), while general internet egress stayed healthy
(example.com: 200 in 0.47s). Two full engine starts died on the initial meta
fetch; the REST client now retries (60s timeout × 3) and the engine retries
its first fetch indefinitely with log lines, so on a healthy network the
desk comes up by itself. **A multi-minute live streaming smoke run (trades
flowing, cascades tracking) still needs to be done on a working connection**
— run `./run.sh`, open http://localhost:8787, and confirm the feed indicator
shows LIVE and trade/book counters climb. Everything downstream of the feed
(map, pull with live depth, gate, paper fills, dashboard) is covered by the
unit/integration tests above.
