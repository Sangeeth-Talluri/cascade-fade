# Roadmap — proof first, money maybe some day

PAPER ONLY. This codebase contains no wallet, no keys, no signing, no
order endpoint, and never will without a separate owner decision
outside this repo. "Some day" is earned through gates, not hope.

## Phase 0 — now: measure (in progress)
- Proof pipeline: `main.py proof --coin BTC --days 180`
  walk-forward (60% in-sample / 40% out-of-sample), full journal of
  every signal, fill assumption, fee and slippage (`--journal`),
  metrics: Sharpe, max drawdown, win rate, expectancy after costs.
- Kill criteria, applied without sentiment:
  - OOS expectancy ≤ 0 after costs over ≥ 30 trades → DEAD.
  - OOS max drawdown > 25% → DEAD.
  - < 30 OOS trades → UNPROVEN (not alive, not dead).
- Current record (2026-12-12, real Hyperliquid data, 180d):
  funding harvest +1.06% IS / +0.12% OOS, UNPROVEN (3 episodes);
  vol breakout DEAD (-7.58% OOS); cascade fade 0 trades in 520 live
  paper checks; memecoin scanner 0/30 profitable in simulation.

## Phase 1 — forward paper proof (next milestone)
- Run the surviving candidate(s) forward on live public data for
  **≥ 90 days** with the journal on. No parameter changes mid-run;
  a change restarts the clock.
- Milestone to pass: ≥ 30 closed paper trades (or ≥ 90 days for
  funding harvest), positive expectancy after modeled costs,
  max drawdown < 15%, and results consistent with backtest sign.
- Fail = strategy is buried in STRATEGY-RESEARCH.md with its numbers.
  No zombie tuning.

## Phase 2 — tiny real capital gate (OWNER DECISION ONLY)
Only if Phase 1 passes, and only the owner can open this gate:
- Capital = an amount whose total loss changes nothing (suggested
  ceiling: $100–250), no leverage beyond the paper model, hard
  daily-loss and total-loss stops enforced outside the strategy.
- This repo still does not gain order code by default; any live
  execution is a separate, reviewed decision with its own risk doc.
- Records from day one: every fill, fee, funding payment exported
  for taxes (US: crypto trades are taxable events; funding income is
  ordinary income; keep lot-level records, consult a CPA).

## Phase 3 — scale gates
- Scale only on live proof: ≥ 3 months live, expectancy still
  positive after real fees/slippage/taxes, drawdown inside limits.
- Each scale step ≤ 2x capital, with a fresh kill review.
- Any kill-criteria breach at any phase: stop, journal why, done.

## Risk limits that never move
- No money needed for living expenses. No borrowed money. No
  martingale, no averaging into cascades, no "one more trade".
- Counterparty risk is real: exchange failure can zero an account
  regardless of strategy quality; size for that.
- Taxes and record-keeping are part of the strategy's cost; a
  strategy that only works pre-tax does not work.
