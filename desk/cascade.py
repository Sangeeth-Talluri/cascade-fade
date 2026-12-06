"""Cascade tracker.

A cascade starts when live trades print through an estimated cluster level.
Because there is no public liquidation feed, the liquidated $ amount is an
ESTIMATE: while a cascade is active, every trade that prints at or beyond the
cluster level in the cascade's direction (at/below the level for a long
cluster, at/above for a short cluster) counts its full notional toward the
estimated liquidated total, capped at the cluster's estimated size.

  burn = estimated liquidated $ / cluster $
  rate = estimated liquidated $ in the trailing rate window (per minute)
  rate_frac = rate / peak rate seen during this cascade
"""
import time
from dataclasses import dataclass, field

from . import hlmath


@dataclass
class Cascade:
    cluster: object                     # model.Cluster
    start_ts: float
    pre_price: float                    # last price before the level broke
    extreme: float                      # furthest price reached in cascade direction
    liquidated_usd: float = 0.0
    events: list = field(default_factory=list)   # (ts, usd) increments for the rate window
    peak_rate: float = 0.0
    traded: bool = False                # a fade was taken on this cascade ("pulled")
    closed: bool = False
    close_reason: str = ""

    @property
    def coin(self):
        return self.cluster.coin

    def burn(self) -> float:
        return hlmath.burn(self.liquidated_usd, self.cluster.amount_usd)

    def rate(self, now: float, window: float) -> float:
        """Estimated liquidated $ per window (window is in seconds; the desk
        uses 60s, i.e. liquidations per minute)."""
        lo = now - window
        return sum(u for ts, u in self.events if ts >= lo)

    def rate_frac(self, now: float, window: float) -> float:
        if self.peak_rate <= 0:
            return 0.0
        return self.rate(now, window) / self.peak_rate

    def to_dict(self, mark: float, depth_usd: float, now: float, window: float) -> dict:
        r = self.rate(now, window)
        return {
            "coin": self.coin, "side": self.cluster.side,
            "leverage": self.cluster.leverage, "level": self.cluster.price,
            "cluster_usd": self.cluster.amount_usd,
            "liquidated_usd": self.liquidated_usd, "burn": self.burn(),
            "rate_per_min": r, "peak_rate_per_min": self.peak_rate,
            "rate_frac": self.rate_frac(now, window),
            "pull": self.cluster.pull(mark, depth_usd),
            "pre_price": self.pre_price, "extreme": self.extreme,
            "age_s": now - self.start_ts, "traded": self.traded,
            "estimated": True,
        }


class CascadeTracker:
    def __init__(self, cfg: dict):
        self.cfg = cfg["cascade"]
        self.window = float(self.cfg["rate_window_seconds"])
        self.active = {}      # cluster.key -> Cascade
        self.finished = []    # closed cascades (for outcomes), newest last
        self._last_px = {}    # coin -> last trade price

    def on_trade(self, coin: str, px: float, sz: float, ts: float, clusters: list):
        """Feed one live trade. `clusters` is the coin's current estimated map."""
        prev = self._last_px.get(coin)
        self._last_px[coin] = px
        if prev is None:
            return
        notional = px * sz
        for cl in clusters:
            key = cl.key
            if key in self.active:
                cas = self.active[key]
                self._accumulate(cas, px, notional, ts)
            else:
                # Trigger: price crosses the cluster level.
                if cl.side == "long" and prev > cl.price and px <= cl.price:
                    self.active[key] = Cascade(cluster=cl, start_ts=ts, pre_price=prev, extreme=px)
                    self._accumulate(self.active[key], px, notional, ts)
                elif cl.side == "short" and prev < cl.price and px >= cl.price:
                    self.active[key] = Cascade(cluster=cl, start_ts=ts, pre_price=prev, extreme=px)
                    self._accumulate(self.active[key], px, notional, ts)

    def _accumulate(self, cas: Cascade, px: float, notional: float, ts: float):
        cl = cas.cluster
        beyond = (px <= cl.price) if cl.side == "long" else (px >= cl.price)
        if beyond:
            add = min(notional, cl.amount_usd - cas.liquidated_usd)
            if add > 0:
                cas.liquidated_usd += add
                cas.events.append((ts, add))
        if cl.side == "long":
            cas.extreme = min(cas.extreme, px)
        else:
            cas.extreme = max(cas.extreme, px)
        # prune old rate events, then refresh the peak
        lo = ts - self.window
        cas.events = [e for e in cas.events if e[0] >= lo - self.window]
        cas.peak_rate = max(cas.peak_rate, cas.rate(ts, self.window))

    def housekeeping(self, marks: dict, now: float = None):
        """Close cascades that dissipated or expired. Returns closed cascades.
        The strategy evaluates the gate BEFORE this runs each tick, so a
        cascade whose gate passes is traded first, never closed under it."""
        now = now or time.time()
        timeout = float(self.cfg["timeout_seconds"])
        recovery_s = float(self.cfg["recovery_confirm_seconds"])
        closed = []
        for key, cas in list(self.active.items()):
            mark = marks.get(cas.coin)
            reason = None
            if now - cas.start_ts > timeout:
                reason = "expired"
            elif mark is not None and not cas.traded:
                # price back on the safe side of the level and flow dried up
                back = (mark > cas.cluster.price) if cas.cluster.side == "long" else (mark < cas.cluster.price)
                if back and cas.rate_frac(now, self.window) <= 0.25:
                    if now - cas.start_ts > recovery_s and cas.burn() < float(0.80):
                        reason = "dissipated"
            if reason:
                cas.closed = True
                cas.close_reason = reason
                closed.append(cas)
                del self.active[key]
        self.finished.extend(closed)
        self.finished = self.finished[-200:]
        return closed
