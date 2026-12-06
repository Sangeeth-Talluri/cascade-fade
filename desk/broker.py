"""Paper broker. Simulates fills at mark price against a paper equity account.
No real orders exist anywhere in this project.

"At risk" definition (used consistently everywhere): the dollar amount lost
if price moves from entry to the position's stop. The stop is placed just
beyond the cascade extreme, so:

    risk_usd  = size from the spec formula (equity x 2% x tier)
    stop distance fraction = |entry - stop| / entry
    notional  = risk_usd / stop distance fraction
    margin    = notional / sim_leverage   (informational; capped by equity)
    PnL       = direction x (exit - entry) / entry x notional
"""
import time
import uuid


class PaperBroker:
    def __init__(self, cfg: dict, state: dict = None):
        p = cfg["paper"]
        self.sim_leverage = float(p["sim_leverage"])
        state = state or {}
        self.equity = float(state.get("equity", p["starting_equity"]))
        self.start_equity = float(p["starting_equity"])
        self.positions = state.get("positions", [])
        s = state.get("stats", {})
        self.stats = {
            "trades": int(s.get("trades", 0)), "wins": int(s.get("wins", 0)),
            "losses": int(s.get("losses", 0)), "longs": int(s.get("longs", 0)),
            "shorts": int(s.get("shorts", 0)), "gross_pnl": float(s.get("gross_pnl", 0.0)),
            "fades": int(s.get("fades", 0)),
        }
        self.day_key = state.get("day_key", "")
        self.day_start_equity = float(state.get("day_start_equity", self.equity))

    # ---- day rollover -------------------------------------------------
    def roll_day(self, now: float = None):
        day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        if day != self.day_key:
            self.day_key = day
            self.day_start_equity = self.equity

    def pnl_today(self) -> float:
        return self.equity - self.day_start_equity

    # ---- trading ------------------------------------------------------
    def open_position(self, coin, direction, entry_px, risk_usd, stop_px, tp_px,
                      now=None, meta=None):
        """direction: +1 long, -1 short. Returns the position dict."""
        now = now or time.time()
        dist = abs(entry_px - stop_px) / entry_px
        if dist <= 0 or entry_px <= 0:
            return None
        notional = risk_usd / dist
        margin = notional / self.sim_leverage
        if margin > self.equity and self.equity > 0:
            scale = self.equity / margin
            notional *= scale
            risk_usd *= scale
            margin = self.equity
        pos = {
            "id": uuid.uuid4().hex[:10], "coin": coin, "direction": direction,
            "entry": entry_px, "stop": stop_px, "tp": tp_px,
            "notional": notional, "risk_usd": risk_usd, "margin": margin,
            "opened_ts": now, "meta": meta or {},
        }
        self.positions.append(pos)
        self.stats["fades"] += 1
        if direction > 0:
            self.stats["longs"] += 1
        else:
            self.stats["shorts"] += 1
        return pos

    def unrealized(self, marks: dict) -> float:
        total = 0.0
        for pos in self.positions:
            m = marks.get(pos["coin"])
            if m:
                total += pos["direction"] * (m - pos["entry"]) / pos["entry"] * pos["notional"]
        return total

    def check_exits(self, coin: str, px: float, now=None):
        """Price-driven exits for one coin. Returns list of closed trades."""
        now = now or time.time()
        closed = []
        for pos in list(self.positions):
            if pos["coin"] != coin:
                continue
            reason = None
            if pos["direction"] > 0:
                if px <= pos["stop"]:
                    reason = "stop"
                elif px >= pos["tp"]:
                    reason = "take_profit"
            else:
                if px >= pos["stop"]:
                    reason = "stop"
                elif px <= pos["tp"]:
                    reason = "take_profit"
            if reason:
                closed.append(self._close(pos, px, reason, now))
        return closed

    def check_time_stops(self, max_hold_seconds: float, marks: dict, now=None):
        now = now or time.time()
        closed = []
        for pos in list(self.positions):
            if now - pos["opened_ts"] > max_hold_seconds:
                m = marks.get(pos["coin"], pos["entry"])
                closed.append(self._close(pos, m, "time_stop", now))
        return closed

    def _close(self, pos, exit_px, reason, now):
        pnl = pos["direction"] * (exit_px - pos["entry"]) / pos["entry"] * pos["notional"]
        self.equity += pnl
        self.positions.remove(pos)
        self.stats["trades"] += 1
        self.stats["gross_pnl"] += pnl
        if pnl > 0:
            self.stats["wins"] += 1
        elif pnl < 0:
            self.stats["losses"] += 1
        return {
            "id": pos["id"], "coin": pos["coin"],
            "direction": "long" if pos["direction"] > 0 else "short",
            "entry": pos["entry"], "exit": exit_px, "reason": reason,
            "notional": pos["notional"], "risk_usd": pos["risk_usd"],
            "pnl": pnl, "opened_ts": pos["opened_ts"], "closed_ts": now,
            "meta": pos.get("meta", {}),
        }

    def to_state(self) -> dict:
        return {"equity": self.equity, "positions": self.positions,
                "stats": self.stats, "day_key": self.day_key,
                "day_start_equity": self.day_start_equity}
