"""Memecoin scanner — PAPER simulation only.

Inspired by viral "AI bot scans fresh memecoins while you sleep" posts:
six scoring modules (dev wallet, liquidity, holders, volume quality,
social buzz, sell-test), a composite score gate (>65), spot only, one
position at a time, -14% stop. Rebuilt here as an honest paper desk:

- NO wallet, NO keys, NO signing, NO real orders. There is no code path
  that can buy or sell anything. Inputs are snapshots (synthetic by
  default; a live public-data adapter can fill the same dataclass).
- Fills model fees + slippage, and rugs GAP THROUGH the stop: if the
  pool is drained, a -14% stop does not save you — the paper fill is
  near zero. That is the single most important honesty feature here.
- Every output is labeled PAPER / ESTIMATED.

The point is to measure the strategy, not to promise the screenshot.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

SCORE_THRESHOLD = 65.0
STOP_PCT = -0.14
TAKE_PROFIT_PCT = 0.60
TIME_STOP_STEPS = 30
FEE_PCT = 0.015          # per side, DEX + priority fees are real
SLIPPAGE_PCT = 0.03     # per side on thin fresh pools; often worse


@dataclass
class TokenSnapshot:
    """One fresh token as a scanner would see it. All fields are what a
    public-data feed could plausibly report; none require a wallet."""
    symbol: str
    price: float
    liquidity_usd: float
    lp_burned_pct: float            # 0..100, share of LP burned/locked
    dev_prior_rugs: int
    dev_holding_pct: float          # dev wallet share of supply
    dev_sold_recently: bool
    holders: int
    holder_growth_4m: int           # new holders in last 4 minutes
    top10_pct: float                # top-10 wallets share of supply
    volume_usd_5m: float
    unique_buyers_5m: int
    wash_score: float               # 0..1, share of volume that looks circular
    social_mentions_1h: int
    social_fake_pct: float          # 0..100, bought/bot follower share est.
    sell_test_ok: bool              # simulated sell succeeds (honeypot check)
    sell_tax_pct: float


# --- Six scoring modules, each 0..100 -------------------------------------

def score_dev_wallet(t: TokenSnapshot) -> float:
    s = 100.0
    s -= 45.0 * t.dev_prior_rugs
    s -= max(0.0, t.dev_holding_pct - 5.0) * 3.0
    if t.dev_sold_recently:
        s -= 35.0
    return max(0.0, min(100.0, s))


def score_liquidity(t: TokenSnapshot) -> float:
    # Burned LP is the headline; depth decides whether exit is possible.
    burn = t.lp_burned_pct
    depth = min(100.0, t.liquidity_usd / 500.0)  # $50k pool -> 100
    return 0.6 * burn + 0.4 * depth


def score_holders(t: TokenSnapshot) -> float:
    growth = min(100.0, t.holder_growth_4m / 3.0)     # 300 in 4m -> 100
    conc = max(0.0, 100.0 - max(0.0, t.top10_pct - 20.0) * 2.5)
    base = min(100.0, t.holders / 10.0)               # 1000 holders -> 100
    return 0.4 * growth + 0.4 * conc + 0.2 * base


def score_volume(t: TokenSnapshot) -> float:
    buyers = min(100.0, t.unique_buyers_5m / 2.0)     # 200 buyers -> 100
    clean = (1.0 - t.wash_score) * 100.0
    return 0.5 * buyers + 0.5 * clean


def score_social(t: TokenSnapshot) -> float:
    buzz = min(100.0, t.social_mentions_1h / 5.0)     # 500 mentions -> 100
    real = 100.0 - t.social_fake_pct
    return 0.5 * buzz + 0.5 * real


def score_sell_test(t: TokenSnapshot) -> float:
    if not t.sell_test_ok:
        return 0.0
    return max(0.0, 100.0 - t.sell_tax_pct * 8.0)


MODULES = (
    ("dev_wallet", score_dev_wallet, 0.20),
    ("liquidity", score_liquidity, 0.20),
    ("holders", score_holders, 0.20),
    ("volume", score_volume, 0.15),
    ("social", score_social, 0.10),
    ("sell_test", score_sell_test, 0.15),
)


@dataclass
class ScanDecision:
    symbol: str
    score: float
    module_scores: dict
    verdict: str            # "enter" | "pass"
    reasons: list = field(default_factory=list)


def scan_token(t: TokenSnapshot, threshold: float = SCORE_THRESHOLD) -> ScanDecision:
    scores = {name: fn(t) for name, fn, _ in MODULES}
    composite = sum(scores[name] * w for name, _, w in MODULES)
    reasons = []
    # Hard vetoes: some failures no composite score should override.
    if not t.sell_test_ok:
        reasons.append("VETO honeypot: sell test failed")
    if t.dev_prior_rugs >= 2:
        reasons.append(f"VETO dev wallet rugged {t.dev_prior_rugs}x before")
    if t.lp_burned_pct < 50.0:
        reasons.append("VETO LP mostly unburned: pool can be pulled")
    if t.liquidity_usd < 5_000:
        reasons.append("VETO liquidity under $5k: exit is fiction")
    verdict = "enter" if composite > threshold and not reasons else "pass"
    if verdict == "pass" and not reasons:
        reasons.append(f"score {composite:.1f} <= {threshold:.0f}")
    return ScanDecision(t.symbol, round(composite, 2), scores, verdict, reasons)


# --- Paper desk -------------------------------------------------------------

@dataclass
class PaperPosition:
    symbol: str
    entry_price: float
    size_usd: float
    steps_held: int = 0


@dataclass
class PaperTrade:
    symbol: str
    size_usd: float
    pnl_usd: float
    exit_reason: str        # stop | take_profit | time_stop | rug_gap


class PaperMemecoinDesk:
    """Spot only, one position, -14% stop. Simulated fills only."""

    def __init__(self, equity: float = 250.0, position_pct: float = 0.25,
                 max_position_usd: float = 30.0):
        self.max_position_usd = max_position_usd
        self.equity = equity
        self.start_equity = equity
        self.position_pct = position_pct
        self.position: PaperPosition | None = None
        self.trades: list[PaperTrade] = []
        self.scanned = 0
        self.passed = 0

    def consider(self, t: TokenSnapshot) -> ScanDecision:
        self.scanned += 1
        d = scan_token(t)
        if d.verdict == "enter" and self.position is None:
            size = min(self.equity * self.position_pct, self.equity,
                       self.max_position_usd)
            if size > 1.0:
                fill = t.price * (1 + SLIPPAGE_PCT)
                self.equity -= size + size * FEE_PCT  # cash leaves at entry
                self.position = PaperPosition(t.symbol, fill, size)
            else:
                d.verdict = "pass"
                d.reasons.append("paper equity too small to size")
                self.passed += 1
        else:
            if d.verdict == "enter":
                d.reasons.append("already in a position (one at a time)")
            self.passed += 1
        return d

    def step(self, price: float, rugged: bool = False) -> PaperTrade | None:
        """Advance the open position one tick. A rug gaps through the stop."""
        p = self.position
        if p is None:
            return None
        p.steps_held += 1
        change = price / p.entry_price - 1.0
        reason = None
        exit_price = price
        if rugged:
            # Pool drained: the stop is a price nobody will pay you.
            exit_price = p.entry_price * 0.02
            reason = "rug_gap"
        elif change <= STOP_PCT:
            reason = "stop"
        elif change >= TAKE_PROFIT_PCT:
            reason = "take_profit"
        elif p.steps_held >= TIME_STOP_STEPS:
            reason = "time_stop"
        if reason is None:
            return None
        proceeds = p.size_usd * (exit_price / p.entry_price)
        proceeds *= (1 - SLIPPAGE_PCT) * (1 - FEE_PCT)
        pnl = proceeds - p.size_usd - p.size_usd * FEE_PCT
        self.equity += p.size_usd + pnl
        trade = PaperTrade(p.symbol, p.size_usd, round(pnl, 2), reason)
        self.trades.append(trade)
        self.position = None
        return trade

    def report(self) -> dict:
        wins = sum(1 for t in self.trades if t.pnl_usd > 0)
        return {
            "label": "PAPER / ESTIMATED — simulated, no real orders",
            "start_equity": self.start_equity,
            "equity": round(self.equity, 2),
            "pnl": round(self.equity - self.start_equity, 2),
            "scanned": self.scanned,
            "passed": self.passed,
            "trades": len(self.trades),
            "wins": wins,
            "exit_reasons": {r: sum(1 for t in self.trades if t.exit_reason == r)
                             for r in ("stop", "take_profit", "time_stop", "rug_gap")},
        }


# --- Synthetic universe (honest base rates, seeded) -------------------------

def synthetic_token(rng: random.Random, i: int) -> tuple[TokenSnapshot, list, bool]:
    """Generate one fresh token + its future price path.

    Base rates are deliberately unflattering, matching published studies
    of fresh memecoins: most die, a meaningful share rug, a small tail
    pumps. If your scanner only wins on friendly base rates, it doesn't
    win."""
    roll = rng.random()
    if roll < 0.12:
        kind = "rug"
    elif roll < 0.20:
        kind = "honeypot"
    elif roll < 0.30:
        kind = "pump"
    else:
        kind = "fade"          # the silent majority: slow bleed to zero-ish
    # Features are NOISY signals, not oracles: some pumps look mediocre,
    # some fades/rugs look clean. A scanner that perfectly separates in
    # simulation is measuring its own assumptions.
    good = (kind == "pump" and rng.random() < 0.6) or \
           (kind != "pump" and rng.random() < 0.25)
    t = TokenSnapshot(
        symbol=f"TOK{i}",
        price=0.001,
        liquidity_usd=rng.uniform(20_000, 120_000) if good else rng.uniform(2_000, 80_000),
        lp_burned_pct=rng.uniform(80, 100) if kind != "rug" else rng.uniform(0, 95),
        dev_prior_rugs=0 if good else rng.choice([0, 0, 0, 1, 2, 3]),
        dev_holding_pct=rng.uniform(0, 6) if good else rng.uniform(0, 30),
        dev_sold_recently=rng.random() < (0.05 if good else 0.3),
        holders=rng.randint(300, 1500) if good else rng.randint(20, 900),
        holder_growth_4m=rng.randint(150, 450) if good else rng.randint(0, 250),
        top10_pct=rng.uniform(15, 35) if good else rng.uniform(25, 80),
        volume_usd_5m=rng.uniform(20_000, 200_000),
        unique_buyers_5m=rng.randint(100, 400) if good else rng.randint(5, 200),
        wash_score=rng.uniform(0, 0.3) if good else rng.uniform(0.2, 0.95),
        social_mentions_1h=rng.randint(200, 900) if good else rng.randint(0, 600),
        social_fake_pct=rng.uniform(5, 40) if good else rng.uniform(30, 95),
        sell_test_ok=kind != "honeypot",
        sell_tax_pct=rng.uniform(0, 3) if good else rng.uniform(0, 25),
    )
    # Future path: 40 ticks of relative price.
    path, price = [], 1.0
    rug_step = rng.randint(3, 25) if kind == "rug" else -1
    for s in range(40):
        if s == rug_step:
            path.append((0.02, True))
            price = 0.02
            continue
        if kind == "pump":
            drift = rng.uniform(-0.05, 0.06)
        elif kind == "fade":
            drift = rng.uniform(-0.09, 0.03)
        else:
            drift = rng.uniform(-0.06, 0.05)
        price = max(0.001, price * (1 + drift))
        path.append((price, False))
    return t, path, kind == "rug"


def run_simulation(tokens: int = 1938, equity: float = 40.0,
                   seed: int = 42, minutes: int = 360) -> dict:
    """Replay the viral post's shape: scan N fresh tokens, score>65,
    one position, -14% stop — on honest synthetic base rates.
    Time is finite: 6 hours = 360 one-minute ticks, and holding a
    position consumes them. That alone caps trade count hard."""
    rng = random.Random(seed)
    desk = PaperMemecoinDesk(equity=equity)
    clock = 0
    for i in range(tokens):
        if clock >= minutes:
            break
        t, path, _ = synthetic_token(rng, i)
        d = desk.consider(t)
        if desk.position is not None and desk.position.symbol == t.symbol:
            for rel, rugged in path:
                clock += 1
                if desk.step(t.price * rel, rugged=rugged) is not None:
                    break
                if clock >= minutes:
                    break
            if desk.position is not None:   # path ended still open
                desk.step(t.price * path[-1][0])
                if desk.position is not None:
                    desk.position.steps_held = TIME_STOP_STEPS
                    desk.step(t.price * path[-1][0])
    return desk.report()


def main(args) -> None:
    import json
    rep = run_simulation(tokens=args.tokens, equity=args.equity, seed=args.seed)
    print(json.dumps(rep, indent=2))
    print("PAPER ONLY: no wallet, no keys, no real orders. Synthetic base "
          "rates (12% rug, 8% honeypot, 10% pump, 70% fade) — ESTIMATED.")
