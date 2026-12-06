"""Engine: wires feed -> model -> cascade tracker -> strategy -> broker,
and publishes a dashboard snapshot every tick."""
import asyncio
import os
import time
from collections import deque

from . import hlmath, model
from .alerts import Alerter
from .broker import PaperBroker
from .cascade import CascadeTracker
from .feed import RestClient, WsFeed
from .logutil import get_logger, setup_logging
from . import settings as settings_mod
from .store import Store
from .strategies import build_strategy
from .telegram_control import TelegramController


class Engine:
    def __init__(self, cfg: dict, data_dir: str, fresh: bool = False):
        self.cfg = cfg
        setup_logging(cfg)
        self.logger = get_logger("engine")
        _exch = (cfg.get("exchange", {}) or {}).get("name", "hyperliquid")
        if _exch != "hyperliquid":
            self.logger.warning(
                "exchange=%s configures the backtest/data tooling only; the "
                "LIVE desk (websocket + cluster model) is Hyperliquid-only", _exch)
        self.rest = RestClient()
        self.store = Store(data_dir)
        # dashboard-saved settings (data/settings.json) override config.json
        saved = settings_mod.load_saved(data_dir)
        if saved:
            settings_mod.apply_overrides(cfg, saved)
            self._settings_applied_at_boot = saved
        state = None if fresh else self.store.load_state()
        self.broker = PaperBroker(cfg, state)
        self.tracker = CascadeTracker(cfg)
        self.alerter = Alerter(cfg)
        self.strategy = build_strategy(cfg, self.tracker, self.broker, self.store,
                                       on_event=self.alerter.notify)
        self.telegram = TelegramController(
            cfg, lambda: self.snapshot, self.broker,
            on_change=lambda: self.store.save_state(self.broker.to_state()))
        self._known_cascades = set()
        self.coins = []
        self.marks = {}          # coin -> best current price estimate
        self.books = {}          # coin -> levels
        self.depths = {}         # coin -> depth $ within band
        self.ctxs = {}           # coin -> {oi_usd, funding, mark}
        self.clusters = {}       # coin -> [Cluster]
        self.candles = {}        # coin -> deque of [t,o,h,l,c]
        self.last_trade = {}     # coin -> ts
        self.feed = None
        self.snapshot = {}
        self.started_ts = time.time()
        self._last_map_build = 0.0
        self._last_equity_point = 0.0
        self.equity_curve = self.store.load_equity_curve()
        self.log_lines = []
        self.snapshot = self.build_snapshot(time.time())

    def log(self, msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        self.log_lines.append(line)
        self.log_lines = self.log_lines[-50:]
        self.logger.info(msg)
        print(line, flush=True)

    # ---- runtime settings (dashboard) ------------------------------------
    def settings_view(self) -> dict:
        return {"values": settings_mod.current_values(self.cfg),
                "kinds": {k: v[0] for k, v in settings_mod.SCHEMA.items()},
                "guardrails": self.broker.guard_state(),
                "persisted_to": os.path.join(self.store.dir, settings_mod.FILENAME),
                "warning": "Local operator tool: anyone who can open this "
                           "dashboard can change these settings. Keep the "
                           "bind on 127.0.0.1 or set CASCADEFADE_SETTINGS_TOKEN."}

    def apply_settings(self, payload: dict) -> dict:
        """Validate + apply dashboard settings live; persist them.
        Accepts nested or flat payloads. The special flat key
        `_resume_guard: true` clears a risk hard stop (human resume)."""
        flat_in = settings_mod.flatten_payload(payload or {})
        resume = bool(flat_in.pop("_resume_guard", False))
        flat = settings_mod.validate_overrides(flat_in)
        settings_mod.apply_overrides(self.cfg, flat)
        if "strategy.name" in flat:
            self.strategy = build_strategy(self.cfg, self.tracker, self.broker,
                                           self.store, on_event=self.alerter.notify)
            self.log(f"settings: strategy switched to {flat['strategy.name']}")
        merged = settings_mod.load_saved(self.store.dir)
        merged.update(flat)
        settings_mod.save_saved(self.store.dir, merged)
        if resume:
            self.broker.guard.resume()
            self.log("settings: risk hard stop cleared by operator (resume)")
        if flat:
            self.log(f"settings applied live: {flat}")
        self.store.save_state(self.broker.to_state())
        self.snapshot = self.build_snapshot(time.time())
        return {"applied": flat, "resumed": resume}

    def ingest_signal(self, payload: dict) -> dict:
        """Inbound external signal (gap #12): recorded into the decision
        trace as an ANNOTATION ONLY. It never opens a position and never
        bypasses the gate — it is a note in the record saying 'someone's
        external system flagged this coin at this time'."""
        if not isinstance(payload, dict):
            raise ValueError("signal must be a JSON object")
        coin = str(payload.get("coin", "")).upper().strip()
        if not coin:
            raise ValueError("signal requires a 'coin'")
        rec = {
            "type": "external_signal", "coin": coin,
            "signal": str(payload.get("signal", payload.get("action", "")))[:64],
            "source": str(payload.get("source", "webhook"))[:64],
            "note": str(payload.get("note", ""))[:280],
            "annotation_only": True,
            "gate": {"verdict": "annotated",
                     "reason": "external signal recorded only — it does not "
                               "open positions; the gate still decides"},
        }
        self.strategy._record(rec)
        return rec

    # ---- universe ------------------------------------------------------
    def select_universe(self, meta, ctxs):
        u = self.cfg["universe"]
        disabled = set(u.get("disabled", []))
        by_name = {}
        for m, c in zip(meta["universe"], ctxs):
            if m.get("isDelisted") or m["name"] in disabled:
                continue
            by_name[m["name"]] = (m, c)
        picked = []
        for name in u["required"]:
            if name in by_name:
                picked.append(name)
        cands = []
        for name in u["candidates"]:
            if name in by_name and name not in picked:
                _, c = by_name[name]
                cands.append((float(c["openInterest"]) * float(c["markPx"]), name))
        cands.sort(reverse=True)
        for _, name in cands:
            if len(picked) >= int(u["size"]):
                break
            picked.append(name)
        return picked, by_name

    # ---- feed callbacks -------------------------------------------------
    def _on_trade(self, t):
        coin = t["coin"]
        if coin not in self.clusters:
            return
        px, sz, ts = float(t["px"]), float(t["sz"]), t["time"] / 1000.0
        self.last_trade[coin] = ts
        self.tracker.on_trade(coin, px, sz, ts, self.clusters.get(coin, []))
        closed = self.broker.check_exits(coin, px, ts)
        if closed:
            self.strategy.note_closed_trades(closed)
            self.store.save_state(self.broker.to_state())

    def _on_book(self, data):
        coin = data["coin"]
        self.books[coin] = data["levels"]
        bids, asks = data["levels"]
        if bids and asks:
            self.marks[coin] = (float(bids[0]["px"]) + float(asks[0]["px"])) / 2.0

    def _on_candle(self, c):
        coin = c["s"]
        dq = self.candles.setdefault(coin, deque(maxlen=int(self.cfg["engine"]["candles_kept"])))
        row = [int(c["t"]), float(c["o"]), float(c["h"]), float(c["l"]), float(c["c"])]
        if dq and dq[-1][0] == row[0]:
            dq[-1] = row
        elif not dq or dq[-1][0] < row[0]:
            dq.append(row)

    # ---- periodic jobs ---------------------------------------------------
    async def _ctx_poller(self):
        poll = float(self.cfg["model"]["ctx_poll_seconds"])
        refresh = float(self.cfg["model"]["map_refresh_seconds"])
        while True:
            try:
                meta, ctxs = await asyncio.get_event_loop().run_in_executor(
                    None, self.rest.meta_and_ctxs)
                by_name = {m["name"]: c for m, c in zip(meta["universe"], ctxs)
                           if not m.get("isDelisted")}
                now = time.time()
                for coin in self.coins:
                    c = by_name.get(coin)
                    if not c:
                        continue
                    mark = float(c["markPx"])
                    oi_usd = float(c["openInterest"]) * mark
                    self.ctxs[coin] = {"oi_usd": oi_usd, "funding": float(c["funding"]),
                                       "mark": mark}
                    if coin not in self.marks:
                        self.marks[coin] = mark
                if now - self._last_map_build >= refresh or not self.clusters:
                    for coin in self.coins:
                        ctx = self.ctxs.get(coin)
                        if ctx:
                            self.clusters[coin] = model.build_clusters(
                                coin, ctx["mark"], ctx["oi_usd"], self.cfg, now)
                    self._last_map_build = now
                    # watch record: each coin's highest-pull cluster
                    for coin in self.coins:
                        cl = self.clusters.get(coin) or []
                        if cl:
                            best = max(cl, key=lambda k: k.pull(
                                self.marks.get(coin, 0), self.depths.get(coin, 0)))
                            self.strategy.record_watch(
                                coin, best, self.marks.get(coin, 0),
                                self.depths.get(coin, 0), self.ctxs.get(coin, {}).get("oi_usd", 0))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f"ctx poll error: {e}")
            await asyncio.sleep(poll)

    async def _tick_loop(self):
        tick = float(self.cfg["engine"]["tick_seconds"])
        band = float(self.cfg["model"]["depth_band_pct"])
        while True:
            try:
                now = time.time()
                self.broker.roll_day(now)
                for coin in self.coins:
                    if coin in self.books and coin in self.marks:
                        self.depths[coin] = hlmath.book_depth_usd(
                            self.books[coin], self.marks[coin], band)
                # alert on cascades that started since the last tick
                for key, cas in self.tracker.active.items():
                    if key not in self._known_cascades:
                        self._known_cascades.add(key)
                        self.alerter.notify(
                            "cascade_detected", coin=cas.coin,
                            side=cas.cluster.side, level=cas.cluster.price,
                            cluster_usd=cas.cluster.amount_usd,
                            pull=cas.cluster.pull(self.marks.get(cas.coin, 0.0),
                                                  self.depths.get(cas.coin, 0.0)))
                self._known_cascades &= set(self.tracker.active.keys())
                # gate first, then housekeeping (never close under a passing gate)
                self.strategy.evaluate(self.marks, self.depths, now)
                closed_cas = self.tracker.housekeeping(self.marks, now)
                if closed_cas:
                    self.strategy.note_closed_cascades(closed_cas, self.marks, self.depths)
                closed_tr = self.broker.check_time_stops(
                    float(self.cfg["exits"]["max_hold_seconds"]), self.marks, now)
                if closed_tr:
                    self.strategy.note_closed_trades(closed_tr)
                risk = self.broker.risk_events(self.marks, now)
                if risk["events"]:
                    for ev in risk["events"]:
                        self.log(f"RISK GUARDRAIL: {ev} — "
                                 f"{self.broker.guard.halt_reason or 'entries halted'}")
                if risk["closed"]:
                    self.strategy.note_closed_trades(risk["closed"])
                if closed_tr or closed_cas or risk["closed"] or risk["events"]:
                    self.store.save_state(self.broker.to_state())
                if now - self._last_equity_point >= 30:
                    eq = self.broker.equity + self.broker.unrealized(self.marks)
                    self.store.equity_point(now, eq)
                    self.equity_curve.append([now, eq])
                    self.equity_curve = self.equity_curve[-600:]
                    self._last_equity_point = now
                self.snapshot = self.build_snapshot(now)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f"tick error: {e}")
            await asyncio.sleep(tick)

    # ---- snapshot ---------------------------------------------------------
    def build_snapshot(self, now):
        coins_out = {}
        board = []
        top_cluster = None
        for coin in self.coins:
            mark = self.marks.get(coin, 0.0)
            depth = self.depths.get(coin, 0.0)
            cls = [c.to_dict(mark, depth) for c in self.clusters.get(coin, [])]
            cls.sort(key=lambda d: -d["pull"])
            if cls:
                board.append({"coin": coin, **cls[0]})
                if top_cluster is None or cls[0]["pull"] > top_cluster["pull"]:
                    top_cluster = {"coin": coin, **cls[0], "mark": mark, "depth_usd": depth}
            cas = [c for c in self.tracker.active.values() if c.coin == coin]
            mmr = float(self.cfg["model"]["mmr"])
            stack = [{"leverage": lev,
                      "long_liq": hlmath.liq_price_long(mark, lev, mmr),
                      "short_liq": hlmath.liq_price_short(mark, lev, mmr)}
                     for lev in sorted(float(k) for k in self.cfg["model"]["leverage_distribution"])]
            coins_out[coin] = {
                "mark": mark, "oi_usd": self.ctxs.get(coin, {}).get("oi_usd", 0.0),
                "funding": self.ctxs.get(coin, {}).get("funding", 0.0),
                "depth_usd": depth, "clusters": cls,
                "candles": list(self.candles.get(coin, [])),
                "stack": stack,
                "active_cascade": cas[0].to_dict(mark, depth, now, self.tracker.window) if cas else None,
                "last_trade_ts": self.last_trade.get(coin, 0),
            }
        board.sort(key=lambda d: -d["pull"])
        # cascade meter: the active cascade with the highest burn
        meter = None
        for cas in self.tracker.active.values():
            d = cas.to_dict(self.marks.get(cas.coin, 0), self.depths.get(cas.coin, 0),
                            now, self.tracker.window)
            if meter is None or d["burn"] > meter["burn"]:
                meter = d
        b = self.broker
        snap = {
            "ts": now, "mode": "PAPER TRADING — simulated fills only",
            "started_ts": self.started_ts, "uptime_s": now - self.started_ts,
            "feed": {"connected": bool(self.feed and self.feed.connected),
                     "msgs": self.feed.msg_counts if self.feed else {},
                     "reconnects": self.feed.reconnects if self.feed else 0,
                     "last_msg_age_s": (now - self.feed.last_msg_ts) if self.feed and self.feed.last_msg_ts else None},
            "wallet": {"equity": b.equity, "start_equity": b.start_equity,
                       "pnl_all": b.equity - b.start_equity, "pnl_today": b.pnl_today(),
                       "unrealized": b.unrealized(self.marks),
                       "trades": b.stats["trades"], "wins": b.stats["wins"],
                       "losses": b.stats["losses"], "longs": b.stats["longs"],
                       "shorts": b.stats["shorts"], "positions": b.positions},
            "coins": coins_out, "cluster_board": board, "top_cluster": top_cluster,
            "cascade_meter": meter,
            "decisions": list(reversed(self.strategy.recent_decisions[-14:])),
            "outcomes": {"fades": b.stats["fades"], "skips": self.strategy.skips,
                         "pulled": self.strategy.pulled,
                         "cascades_finished": len(self.tracker.finished),
                         "recent_closed": [c.to_dict(0, 0, now, self.tracker.window)
                                           for c in self.tracker.finished[-6:]]},
            "equity_curve": self.equity_curve,
            "log": self.log_lines[-8:],
            "guardrails": b.guard_state(),
            "entries_halted": not b.guard.can_open(),
            "strategy": (self.cfg.get("strategy", {}) or {}).get("name", "cascade_fade"),
        }
        return snap

    # ---- main ---------------------------------------------------------------
    async def run(self):
        # The first fetch must not kill the desk: retry forever with a log
        # line, so the engine comes up by itself when the network recovers.
        while True:
            try:
                meta, ctxs = await asyncio.get_event_loop().run_in_executor(
                    None, self.rest.meta_and_ctxs)
                break
            except Exception as e:
                self.log(f"initial meta fetch failed ({e}); retrying in 15s")
                await asyncio.sleep(15)
        self.coins, _ = self.select_universe(meta, ctxs)
        self.log(f"universe (verified against live meta): {', '.join(self.coins)}")
        # seed ctxs + maps immediately so the desk has a map before WS warms up
        by_name = {m["name"]: c for m, c in zip(meta["universe"], ctxs) if not m.get("isDelisted")}
        now = time.time()
        for coin in self.coins:
            c = by_name[coin]
            mark = float(c["markPx"])
            oi = float(c["openInterest"]) * mark
            self.ctxs[coin] = {"oi_usd": oi, "funding": float(c["funding"]), "mark": mark}
            self.marks[coin] = mark
            self.clusters[coin] = model.build_clusters(coin, mark, oi, self.cfg, now)
            top = max(self.clusters[coin], key=lambda k: k.amount_usd)
            self.log(f"{coin}: mark {mark:g}  OI ${oi/1e6:.1f}M  biggest est. cluster "
                     f"{top.side} {top.leverage:g}x @ {top.price:g} = ${top.amount_usd/1e6:.1f}M (estimated)")
        # seed candles
        end = int(time.time() * 1000)
        start = end - 130 * 60 * 1000
        for coin in self.coins:
            try:
                rows = await asyncio.get_event_loop().run_in_executor(
                    None, self.rest.candles, coin, self.cfg["engine"]["candle_interval"], start, end)
                dq = deque(maxlen=int(self.cfg["engine"]["candles_kept"]))
                for c in rows:
                    dq.append([int(c["t"]), float(c["o"]), float(c["h"]), float(c["l"]), float(c["c"])])
                self.candles[coin] = dq
            except Exception as e:
                self.log(f"candle seed {coin} failed: {e}")
        self.feed = WsFeed(self.coins, self.cfg["engine"]["candle_interval"],
                           self._on_trade, self._on_book, self._on_candle)
        self.snapshot = self.build_snapshot(time.time())
        if self.telegram.enabled:
            import threading
            threading.Thread(target=self.telegram.run_forever, daemon=True,
                             name="telegram-control").start()
            self.log("telegram control: polling for commands from the configured chat")
        await asyncio.gather(self.feed.run(), self._ctx_poller(), self._tick_loop())
