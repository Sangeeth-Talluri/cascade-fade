"""Demo mode — the full desk, zero network.

Runs the REAL tracker / strategy / broker / snapshot machinery on a
synthetic, seeded market so every dashboard panel is populated without a
live feed: prices walk, books are synthesized, and one coin runs a
scripted liquidation cascade — price trades through its estimated 20x
long cluster, heavy flow burns the cluster, the flow dries up, THE GATE
passes, a paper fade opens, and price retraces into the take-profit.

Everything is labeled DEMO in the snapshot (`"demo": true`) and in the
dashboard banner. The paper store lives in a throwaway temp dir — demo
mode never touches the live desk's data.
"""
import random
import tempfile
import time
from collections import deque

from . import hlmath, model
from .engine import Engine

# coin -> (start mark, assumed open interest $)
DEMO_UNIVERSE = {
    "BTC": (97_000.0, 2_100_000_000.0),
    "ETH": (3_400.0, 900_000_000.0),
    "SOL": (150.0, 240_000_000.0),
    "HYPE": (28.0, 260_000_000.0),
    "ZEC": (52.0, 90_000_000.0),
    "NEAR": (5.2, 110_000_000.0),
    "XRP": (2.35, 300_000_000.0),
    "LINK": (22.0, 140_000_000.0),
}
CASCADE_COIN = "SOL"
SIM_SECONDS_PER_TICK = 5.0     # market time is compressed: 5 sim-s per tick


class DemoEngine:
    def __init__(self, cfg: dict, data_dir: str = None, seed: int = None):
        self.cfg = cfg
        self.rng = random.Random(
            seed if seed is not None else int(cfg.get("demo", {}).get("seed", 42)))
        self.engine = Engine(cfg, data_dir or tempfile.mkdtemp(prefix="cascadefade-demo-"),
                             fresh=True)
        e = self.engine
        e.coins = list(DEMO_UNIVERSE)
        self.sim_now = time.time()
        self.tick_count = 0
        self.cycle = 0
        self.phase_t = 0.0                       # sim seconds into the cascade script
        self.script_level = None                 # pinned at each cycle start
        self.script_pre = None
        self.prices = {}
        self.candle_open = {}
        for coin, (mark, oi) in DEMO_UNIVERSE.items():
            self.prices[coin] = mark
            e.marks[coin] = mark
            e.ctxs[coin] = {"oi_usd": oi, "funding": 0.0001, "mark": mark}
            e.clusters[coin] = model.build_clusters(coin, mark, oi, cfg, self.sim_now)
            e.candles[coin] = deque(maxlen=int(cfg["engine"]["candles_kept"]))
            self._push_candle(coin, mark)
            self._push_book(coin, mark)
        e.log("DEMO MODE — sample data only, no live feed. Every panel is simulated.")
        top = max(e.clusters[CASCADE_COIN], key=lambda k: k.amount_usd)
        e.log(f"scripted cascade armed on {CASCADE_COIN}: watch the "
              f"{top.side} {top.leverage:g}x est. cluster @ {top.price:g}")
        self.snapshot = self._snap()

    # ---- synthetic market pieces ---------------------------------------
    def _push_book(self, coin, mark):
        rng = self.rng
        bids, asks = [], []
        for i in range(1, 21):
            off = mark * 0.0004 * i
            bids.append({"px": str(mark - off), "sz": str(rng.uniform(0.5, 6) * (100 if coin == "BTC" else 1) / max(mark, 1) * 1000), "n": 3})
            asks.append({"px": str(mark + off), "sz": str(rng.uniform(0.5, 6) * (100 if coin == "BTC" else 1) / max(mark, 1) * 1000), "n": 3})
        self.engine.books[coin] = [bids, asks]
        band = float(self.cfg["model"]["depth_band_pct"])
        self.engine.depths[coin] = hlmath.book_depth_usd([bids, asks], mark, band)

    def _push_candle(self, coin, px):
        e = self.engine
        t_ms = int(self.sim_now * 1000) // 60000 * 60000
        dq = e.candles[coin]
        if dq and dq[-1][0] == t_ms:
            row = dq[-1]
            row[2] = max(row[2], px); row[3] = min(row[3], px); row[4] = px
        else:
            dq.append([t_ms, px, px, px, px])

    def _trade(self, coin, px, notional):
        e = self.engine
        sz = notional / px
        e._on_trade({"coin": coin, "px": str(px), "sz": str(sz),
                     "time": int(self.sim_now * 1000)})
        e.last_trade[coin] = self.sim_now

    # ---- the cascade script (SOL) ---------------------------------------
    def _sol_target(self):
        """Scripted SOL path: calm -> plunge through the pinned 20x long
        level with heavy flow -> flow dries up at the lows -> retrace."""
        level = self.script_level
        pre = self.script_pre
        t = self.phase_t
        if t < 30:                                   # calm
            return pre * (1 + 0.001 * self.rng.uniform(-1, 1)), 20_000.0
        if t < 90:                                   # plunge through the level
            frac = (t - 30) / 60.0
            px = pre + (level * 0.965 - pre) * frac
            return px, 6_000_000.0                   # heavy prints -> burn builds
        if t < 180:                                  # lows, flow dries up
            return level * 0.965 * (1 + 0.0012 * self.rng.uniform(-1, 1)), 15_000.0
        if t < 255:                                  # retrace toward pre-cascade
            frac = (t - 180) / 75.0
            px = level * 0.965 + (level * 1.012 - level * 0.965) * frac
            return px, 60_000.0
        return pre * (1 + 0.001 * self.rng.uniform(-1, 1)), 20_000.0

    # ---- one simulation tick ---------------------------------------------
    def step(self):
        e = self.engine
        rng = self.rng
        self.sim_now += SIM_SECONDS_PER_TICK
        self.phase_t += SIM_SECONDS_PER_TICK
        self.tick_count += 1
        if self.phase_t > 420 or self.script_level is None:   # (re)start the show
            self.phase_t = 0.0
            self.cycle += 1
            cl20 = [c for c in e.clusters[CASCADE_COIN]
                    if c.side == "long" and c.leverage == 20][0]
            self.script_level = cl20.price
            self.script_pre = self.prices[CASCADE_COIN]
        for coin in e.coins:
            if coin == CASCADE_COIN:
                px, notional = self._sol_target()
            else:
                px = self.prices[coin] * (1 + rng.uniform(-0.0012, 0.0012))
                notional = rng.uniform(2_000.0, 40_000.0)
            self.prices[coin] = px
            e.marks[coin] = px
            self._push_book(coin, px)
            self._push_candle(coin, px)
            # a few prints per tick so the tracker sees a trade stream
            for _ in range(3):
                self._trade(coin, px * (1 + rng.uniform(-0.0004, 0.0004)), notional / 3)
        # periodic map rebuild + watch records, like the live engine
        if self.tick_count % 12 == 0:
            for coin in e.coins:
                oi = e.ctxs[coin]["oi_usd"]
                e.clusters[coin] = model.build_clusters(coin, e.marks[coin], oi,
                                                        self.cfg, self.sim_now)
                cl = e.clusters[coin]
                if cl:
                    best = max(cl, key=lambda k: k.pull(e.marks[coin], e.depths[coin]))
                    e.strategy.record_watch(coin, best, e.marks[coin],
                                            e.depths[coin], oi)
        e.broker.roll_day(self.sim_now)
        e.strategy.evaluate(e.marks, e.depths, self.sim_now)
        closed_cas = e.tracker.housekeeping(e.marks, self.sim_now)
        if closed_cas:
            e.strategy.note_closed_cascades(closed_cas, e.marks, e.depths)
        closed_tr = e.broker.check_time_stops(
            float(self.cfg["exits"]["max_hold_seconds"]), e.marks, self.sim_now)
        if closed_tr:
            e.strategy.note_closed_trades(closed_tr)
        risk = e.broker.risk_events(e.marks, self.sim_now)
        if risk["closed"]:
            e.strategy.note_closed_trades(risk["closed"])
        eq = e.broker.equity + e.broker.unrealized(e.marks)
        e.equity_curve.append([self.sim_now, eq])
        e.equity_curve = e.equity_curve[-600:]
        self.snapshot = self._snap()

    def _snap(self):
        snap = self.engine.build_snapshot(self.sim_now)
        snap["demo"] = True
        snap["mode"] = "DEMO — sample data only · PAPER TRADING — simulated fills"
        snap["feed"] = {"connected": True, "demo": True,
                        "msgs": {"trades": self.tick_count * 24,
                                 "l2Book": self.tick_count * 8,
                                 "candle": self.tick_count * 8},
                        "reconnects": 0, "last_msg_age_s": 0.0}
        return snap

    def run(self):
        tick = float(self.cfg.get("demo", {}).get("tick_seconds", 1.0))
        while True:
            self.step()
            time.sleep(tick)
