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

from .risk import RiskGuard, load_ceilings


class PaperBroker:
    def __init__(self, cfg: dict, state: dict = None,
                 slippage_bps: float = 0.0, fee_bps: float = 0.0):
        p = cfg["paper"]
        # Fill-model knobs (backtest realism): default 0 = fills at the
        # quoted price, no fees — the live paper desk uses these defaults.
        self.slippage_bps = float(slippage_bps)
        self.fee_bps = float(fee_bps)
        state = state or {}
        self.ceilings = load_ceilings(cfg)
        self.sim_leverage = min(float(p["sim_leverage"]),
                                float(self.ceilings["max_sim_leverage"]))
        self.guard = RiskGuard(self.ceilings, state.get("risk"))
        self.last_block_reason = ""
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
        if self.guard.peak_equity < self.equity:
            self.guard.peak_equity = self.equity

    # ---- day rollover -------------------------------------------------
    def roll_day(self, now: float = None):
        day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
        if day != self.day_key:
            self.day_key = day
            self.day_start_equity = self.equity
            self.guard.roll_day()

    def pnl_today(self) -> float:
        return self.equity - self.day_start_equity

    # ---- trading ------------------------------------------------------
    def open_position(self, coin, direction, entry_px, risk_usd, stop_px, tp_px,
                      now=None, meta=None):
        """direction: +1 long, -1 short. Returns the position dict."""
        now = now or time.time()
        if not self.guard.can_open():
            self.last_block_reason = self.guard.block_reason()
            return None
        if self.guard.positions_full(len(self.positions)):
            self.last_block_reason = (
                f"risk guardrail: max open positions "
                f"({int(self.ceilings['max_open_positions'])}) reached")
            return None
        risk_usd = self.guard.clamp_risk(risk_usd, self.equity)
        self.last_block_reason = ""
        # slippage: you never get the quoted price — longs pay up, shorts
        # get less. (Backtest fill model; 0 on the live paper desk.)
        slip = self.slippage_bps / 10000.0
        eff_entry = entry_px * (1 + direction * slip) if slip else entry_px
        dist = abs(eff_entry - stop_px) / eff_entry
        if dist <= 0 or eff_entry <= 0:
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
            "entry": eff_entry, "quoted_entry": entry_px,
            "stop": stop_px, "tp": tp_px,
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
        slip = self.slippage_bps / 10000.0
        eff_exit = exit_px * (1 - pos["direction"] * slip) if slip else exit_px
        pnl = pos["direction"] * (eff_exit - pos["entry"]) / pos["entry"] * pos["notional"]
        fees = self.fee_bps / 10000.0 * pos["notional"] * 2 if self.fee_bps else 0.0
        pnl -= fees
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
            "entry": pos["entry"], "exit": eff_exit, "quoted_exit": exit_px,
            "fees": fees,
            "reason": reason,
            "notional": pos["notional"], "risk_usd": pos["risk_usd"],
            "pnl": pnl, "opened_ts": pos["opened_ts"], "closed_ts": now,
            "meta": pos.get("meta", {}),
        }

    # ---- account-level guardrails --------------------------------------
    def risk_events(self, marks: dict, now: float = None) -> dict:
        """Per-tick guardrail check. On an equity hard stop (when the
        ceiling says so) every open position is closed at mark. Returns
        {"events": [...], "closed": [trade, ...]}."""
        now = now or time.time()
        total = self.equity + self.unrealized(marks)
        events = self.guard.update(total, self.day_start_equity)
        closed = []
        if "hard_stop" in events and self.ceilings["hard_stop_closes_positions"]:
            for pos in list(self.positions):
                m = marks.get(pos["coin"], pos["entry"])
                closed.append(self._close(pos, m, "risk_hard_stop", now))
        return {"events": events, "closed": closed}

    def guard_state(self) -> dict:
        g = self.guard
        return {"can_open": g.can_open(), "halted": g.halted,
                "daily_halted": g.daily_halted, "manual_halt": g.manual_halt,
                "halt_reason": g.halt_reason, "peak_equity": g.peak_equity,
                "ceilings": {k: self.ceilings[k] for k in
                             ("max_risk_pct", "max_open_positions",
                              "max_sim_leverage", "max_daily_loss_pct",
                              "max_drawdown_pct")}}

    def to_state(self) -> dict:
        return {"equity": self.equity, "positions": self.positions,
                "stats": self.stats, "day_key": self.day_key,
                "day_start_equity": self.day_start_equity,
                "risk": self.guard.to_state()}
