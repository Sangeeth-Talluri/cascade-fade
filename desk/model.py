"""The liquidation map model.

IMPORTANT — HONESTY: Hyperliquid's public API has no global liquidation-events
feed (trades carry no liquidation flag; liquidation events exist only inside
per-user streams). So the clusters here are ESTIMATES, built as follows:

  * Take the coin's real open interest (public `metaAndAssetCtxs`, coin units
    x mark price = OI $).
  * Split it long/short by `long_share` (default 50/50).
  * Distribute each side across leverage tiers by the configured
    `leverage_distribution` (an assumption, documented in config.json).
  * Anchor every tier's average entry at the current mark price (a proxy —
    real entries are spread over history) and compute each tier's liquidation
    price with the isolated-margin formula. Each tier becomes one cluster:
    a price level with an estimated $ amount of leveraged money whose
    liquidation price sits there.
"""
from dataclasses import dataclass, field

from . import hlmath


@dataclass
class Cluster:
    coin: str
    side: str            # 'long' = long positions liquidate here (below mark)
                         # 'short' = short positions liquidate here (above mark)
    leverage: float
    price: float
    amount_usd: float
    built_at: float = 0.0

    @property
    def key(self) -> str:
        return f"{self.coin}:{self.side}:{int(self.leverage)}x"

    def distance_pct(self, mark: float) -> float:
        if mark <= 0:
            return 0.0
        return abs(self.price - mark) / mark * 100.0

    def pull(self, mark: float, depth_usd: float) -> float:
        return hlmath.pull_score(self.amount_usd, self.distance_pct(mark), depth_usd)

    def to_dict(self, mark: float, depth_usd: float) -> dict:
        return {
            "coin": self.coin, "side": self.side, "leverage": self.leverage,
            "price": self.price, "amount_usd": self.amount_usd,
            "distance_pct": self.distance_pct(mark),
            "pull": self.pull(mark, depth_usd), "estimated": True,
        }


def build_clusters(coin: str, mark: float, oi_usd: float, cfg: dict, now: float) -> list:
    """Build the estimated cluster list for one coin from its open interest."""
    m = cfg["model"]
    mmr = float(m["mmr"])
    long_share = float(m["long_share"])
    dist = {float(k): float(v) for k, v in m["leverage_distribution"].items()}
    clusters = []
    for lev, weight in sorted(dist.items()):
        long_amt = oi_usd * long_share * weight
        short_amt = oi_usd * (1.0 - long_share) * weight
        if long_amt > 0:
            clusters.append(Cluster(
                coin=coin, side="long", leverage=lev,
                price=hlmath.liq_price_long(mark, lev, mmr),
                amount_usd=long_amt, built_at=now))
        if short_amt > 0:
            clusters.append(Cluster(
                coin=coin, side="short", leverage=lev,
                price=hlmath.liq_price_short(mark, lev, mmr),
                amount_usd=short_amt, built_at=now))
    return clusters
