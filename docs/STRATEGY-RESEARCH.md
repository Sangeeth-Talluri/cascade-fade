# Strategy research — candidate edges, ranked by retail feasibility

PAPER ONLY. Nothing here is financial advice. An "edge" is only real
when the proof pipeline (`main.py proof`) shows positive out-of-sample
expectancy after fees and slippage, over enough trades, with drawdown
inside the kill limits. Until then every row below is a hypothesis.

Costs assumed throughout: 4.5 bps taker fee + 3 bps slippage per side
(Hyperliquid-ish retail). At 2 trades/day that is ~11% of notional per
year in friction — the silent killer of most retail strategies.

## Ranked candidates

### 1. Funding-rate arbitrage (cash-and-carry) — MOST FEASIBLE
Long spot + short perp (or reverse) collects hourly funding while price
risk is hedged. Data: public funding history (real, in proof pipeline).
Capital: works small; return is on notional, so leverage temptation is
the risk. Failure modes: funding flips negative for weeks; basis
wobble on entry/exit; exchange/counterparty risk; churn — entering and
exiting on every sign flip pays both legs' fees each time and dies
(measured: naive churn -$87.26 fees OOS vs +$1.24 total PnL with
hysteresis). The only survivable form is slow: enter, hold through
noise, exit on sustained adverse funding.
**Measured (real BTC, 180d): in-sample +1.06%, out-of-sample +0.12% on
$1,000 at 50% notional, max DD 0.4%. Verdict UNPROVEN** — only 3
episodes; expectancy-per-episode is meaningless at this frequency, the
honest metric is APR vs drawdown over years, not weeks. Expected
magnitude if real: low-single-digit % APR, bond-like, not a salary.

### 2. Liquidation-cascade fade — the original CascadeFade thesis
Fade forced selling after a cascade burns out (gate: burn ≥ 0.80, flow
≤ 25% of peak). Data problem: Hyperliquid publishes no liquidation
feed, so clusters are ESTIMATED from open interest — model-on-model.
Capital: small. Failure modes: cascade continues (catching knives),
estimated clusters are wrong, fills gap through stops in real
cascades. **Measured: live paper desk 520 checks, 0 trades taken,
$250.00 — the gate almost never passes, which is either discipline or
a strategy that does not exist.** Needs forward paper time, not tuning.

### 3. Volatility breakout (Donchian) — TESTED, DEAD
Enter on 48h high/low break, ATR stop, 2R target. Data: real candles.
**Measured (real BTC 1h, 180d): in-sample -11.81%, out-of-sample
-7.58%, 43 OOS trades, expectancy -$1.24/trade, Sharpe -1.97.
Verdict DEAD by kill criteria.** Crypto majors chop; breakouts pay
fees to learn that. Do not revive by parameter-tuning on the same data
(that is overfitting, and the walk-forward split exists to catch it).

### 4. Basis / calendar spreads — feasible, thin
Perp-vs-spot basis beyond funding, or cross-exchange basis. Needs
accounts and capital parked on 2+ venues, transfer delays eat the
spread, and the spread is usually smaller than retail fees. Revisit
only if funding harvest proves out and capital grows.

### 5. Market-making-lite — NOT retail-feasible
Quoting both sides earns spread but loses to adverse selection and
latency; professionals colocate. A retail bot quoting on public data
is the liquidity everyone else profits from. Skip.

### Explicitly rejected
Memecoin sniping / "sleep bots" (simulated 0/30 profitable, median
$40 → $5.31; rugs gap through stops), signal copying, leverage
directional guessing. See `desk/memecoin.py`.

## What would change the ranking
- A public liquidation feed (cascade fade becomes testable for real).
- Funding regimes staying rich for months (harvest APR rises).
- Maker-fee tiers / rebates at scale (market-making math changes).
