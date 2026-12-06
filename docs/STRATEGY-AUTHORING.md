# Writing a strategy

The desk's decision logic is a plug point. A strategy decides *when to
ask the broker for a paper position*; everything else — sizing
ceilings, guardrails, exits, records — belongs to the desk, not the
strategy. Two strategies ship:

- `cascade_fade` (default) — the liquidation-cascade gate.
- `pullback` — a plain rolling-extreme pullback rule, included to
  prove the plug point end-to-end (it shares nothing with the cascade
  model: no clusters, no tracker).

## The contract

Strategies subclass `StrategyBase` (`desk/strategy.py`) and are built
by the registry (`desk/strategies.py`):

```python
class MyStrategy(StrategyBase):
    def __init__(self, cfg, tracker, broker, store, on_event=None):
        super().__init__(cfg, tracker, broker, store, on_event)
        # read your own cfg section here; tracker may be unused

    def evaluate(self, marks, depths, now):
        # called every engine tick with live marks/depths.
        # To open: compute a risk amount and call
        #   self.broker.open_position(coin, direction, mark, risk_usd,
        #                             stop, tp, now=now, meta={...})
        # To pass with a reason: count it in self.skips and record a
        # decision with self._record(rec).
        ...

def build_my(cfg, tracker, broker, store, on_event=None):
    return MyStrategy(cfg, tracker, broker, store, on_event)

# in desk/strategies.py:
BUILDERS["my_strategy"] = build_my
```

Then select it: `"strategy": {"name": "my_strategy"}` in config, or
from the dashboard settings panel (strategy switches rebuild the
strategy live).

## Rules every strategy lives under

1. **The broker is the law.** `open_position` enforces the risk
   ceilings and guardrails (max risk %, max positions, max leverage,
   halts). A refusal returns `None` and sets
   `broker.last_block_reason` — record it as a skip reason; never try
   to route around it.
2. **Exits are not yours.** Stop / take-profit / time-stop are the
   broker's, driven by the position's stop/tp and
   `exits.max_hold_seconds`. Your hooks are notifications:
   `note_closed_trades(closed)` and
   `note_closed_cascades(closed, marks, depths)` — use them for
   cooldowns and bookkeeping, not to re-decide exits.
3. **Record your reasoning.** Every watch/skip/open goes through
   `self._record(rec)` so it lands in the decision trace (JSONL) and
   the dashboard. A strategy that trades silently is a bug.
4. **Paper only.** A strategy gets a `PaperBroker`. There is no real
   order path in this codebase and a strategy must not grow one —
   no wallets, no keys, no signing, no exchange order endpoints.
5. **Deterministic on replay.** The backtester drives the same
   `evaluate` with historical marks. Don't read wall-clock time or
   the network inside `evaluate`; use the `now` you are given.

## Opening a position

```python
pos = self.broker.open_position(
    coin, direction,          # direction: +1 long, -1 short
    mark,                     # entry price (the current mark)
    risk_usd,                 # dollars risked to the stop; clamped by ceilings
    stop, tp,                 # absolute prices
    now=now, meta={"tier": 1.0, "burn": 0.9})   # meta lands on the record
if pos is None:
    reason = self.broker.last_block_reason or "invalid stop distance"
```

Margin/notional are computed by the broker from risk, stop distance
and the (clamped) simulated leverage; the position dict it returns
carries the final `risk_usd` actually used. The cascade strategy
derives `risk_usd` from `paper.risk_pct × equity × tier` via
`hlmath.risk_amount` — mirror that if you want comparable sizing.

## Testing a strategy

Mirror `tests/test_strategies.py`: build the strategy on a temp
`Store` with a real `PaperBroker`, feed it synthetic mark series, and
assert on decisions and positions. If your strategy should work in
backtests, also run it through `run_backtest` on a fixture window —
the backtester builds strategies through the same registry, so a
registered strategy is automatically backtestable and optimizable.

## Honest limits

A new strategy inherits every model caveat of the desk: clusters are
estimates, paper fills are simulated, backtests are model-on-model.
Shipping a strategy here is a claim about *code*, not about profit.
