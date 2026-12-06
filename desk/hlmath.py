"""Pure math for the desk. Every formula here is taken from the desk spec and
is covered by unit tests using the spec's own worked examples as vectors.
"""

DEFAULT_MMR = 0.005  # maintenance margin rate 0.50%


def liq_price_long(entry: float, lev: float, mmr: float = DEFAULT_MMR) -> float:
    """Liquidation price of an isolated-margin LONG.

    long = entry * (1 - 1/lev + mmr)
    Vector: 20x long, entry 241.24 -> 230.38
    """
    return entry * (1.0 - 1.0 / lev + mmr)


def liq_price_short(entry: float, lev: float, mmr: float = DEFAULT_MMR) -> float:
    """Liquidation price of an isolated-margin SHORT.

    short = entry * (1 + 1/lev - mmr)
    Vector: 20x short, entry 39.506 -> 41.284
    """
    return entry * (1.0 + 1.0 / lev - mmr)


def pull_score(cluster_usd: float, distance_pct: float, depth_usd: float) -> float:
    """Pull = cluster $M / (distance % x book depth $M).

    Vector: 41.7 / (3.44 * 6.02) = 2.01
    distance_pct is in percentage points (3.44 means 3.44%).
    """
    if distance_pct <= 0 or depth_usd <= 0:
        return 0.0
    return (cluster_usd / 1e6) / (distance_pct * (depth_usd / 1e6))


def burn(liquidated_usd: float, cluster_usd: float) -> float:
    """Burn = liquidated $ / cluster $. Vector: 36.9 / 41.7 = 0.88."""
    if cluster_usd <= 0:
        return 0.0
    return liquidated_usd / cluster_usd


def size_tier(burn_value: float, cluster_usd: float,
              tier_burn: float = 0.85, tier15_cluster_usd: float = 20_000_000.0) -> float:
    """Size tier: 0.5 under burn 0.85, 1.0 above it, 1.5 above it on $20M+ clusters."""
    if burn_value < tier_burn:
        return 0.5
    if cluster_usd >= tier15_cluster_usd:
        return 1.5
    return 1.0


def risk_amount(equity: float, tier: float, risk_pct: float = 0.02) -> float:
    """Size = equity x 2% x tier. Vector: 2094.82 x 2% x 1.5 = 62.84."""
    return equity * risk_pct * tier


def gate_pass(burn_value: float, rate_frac: float,
              burn_min: float = 0.80, rate_max_frac: float = 0.25) -> bool:
    """THE GATE: enter a fade only when the cascade is finished —
    burn >= 0.80 AND liquidation rate <= 25% of its peak."""
    return burn_value >= burn_min and rate_frac <= rate_max_frac


def book_depth_usd(levels, mark: float, band_pct: float) -> float:
    """Book depth $: sum of px*sz over all levels (both sides) whose price is
    within +/- band_pct percent of mark. `levels` is the Hyperliquid l2Book
    shape: [bids, asks], each a list of {"px","sz","n"} dicts (strings)."""
    if not levels or mark <= 0:
        return 0.0
    total = 0.0
    for side in levels:
        for lvl in side:
            px = float(lvl["px"])
            if abs(px - mark) / mark * 100.0 <= band_pct:
                total += px * float(lvl["sz"])
    return total
