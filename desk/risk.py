"""Account-level risk guardrails and the ceilings file (gap #4).

Per-trade stops protect one position. These protect the ACCOUNT:

  * equity hard stop — if equity falls `max_drawdown_pct` from its peak,
    the desk closes every open paper position and halts new entries until
    a human resumes it (dashboard settings or Telegram /start does NOT
    clear a hard stop — see `RiskGuard.resume`, called from the settings
    API's explicit resume action);
  * max daily loss — if today's PnL falls past `max_daily_loss_pct` of
    the day-start equity, entries halt until the next day;
  * manual halt — an operator stop (Telegram /stop), cleared by /start.

CEILINGS FILE: `ceilings.json` in the repo root (path set by
`risk.ceilings_file`). Following the pattern the scrape found in
production desks, the file can only TIGHTEN the configured ceilings,
never loosen them: the effective ceiling is min(config, file) for every
cap. A missing file is fine — config values rule.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CEILING_KEYS = ("max_risk_pct", "max_open_positions", "max_sim_leverage",
                "max_daily_loss_pct", "max_drawdown_pct")

DEFAULTS = {
    "max_risk_pct": 0.05,          # per-trade risk cap, fraction of equity
    "max_open_positions": 32,
    "max_sim_leverage": 50.0,
    "max_daily_loss_pct": 0.20,    # of day-start equity
    "max_drawdown_pct": 0.35,      # of peak equity -> hard stop
}


def load_ceilings(cfg: dict, base_dir: str = None) -> dict:
    """Effective ceilings: config values, tightened (never loosened) by
    the ceilings file when one exists."""
    r = cfg.get("risk", {}) or {}
    eff = {k: float(r.get(k, DEFAULTS[k])) for k in CEILING_KEYS}
    eff["max_open_positions"] = int(eff["max_open_positions"])
    eff["hard_stop_closes_positions"] = bool(
        r.get("hard_stop_closes_positions", True))
    fname = r.get("ceilings_file", "ceilings.json")
    path = fname if os.path.isabs(fname) else os.path.join(base_dir or ROOT, fname)
    if os.path.exists(path):
        try:
            with open(path) as f:
                file_vals = json.load(f)
        except Exception:
            file_vals = {}
        for k in CEILING_KEYS:
            if k in file_vals:
                try:
                    eff[k] = min(eff[k], float(file_vals[k]))
                except Exception:
                    pass
        eff["max_open_positions"] = int(eff["max_open_positions"])
    return eff


class RiskGuard:
    """Halt state + ceiling checks. Owned by the paper broker; its state
    persists inside the broker's saved state."""

    def __init__(self, ceilings: dict, state: dict = None):
        self.ceilings = ceilings
        s = state or {}
        self.peak_equity = float(s.get("peak_equity", 0.0))
        self.halted = bool(s.get("halted", False))            # hard stop
        self.halt_reason = s.get("halt_reason", "")
        self.daily_halted = bool(s.get("daily_halted", False))
        self.manual_halt = bool(s.get("manual_halt", False))

    # ---- queries --------------------------------------------------------
    def can_open(self) -> bool:
        return not (self.halted or self.daily_halted or self.manual_halt)

    def block_reason(self) -> str:
        if self.halted:
            return f"risk guardrail: {self.halt_reason or 'equity hard stop'}"
        if self.daily_halted:
            return "risk guardrail: max daily loss reached — entries halted until tomorrow"
        if self.manual_halt:
            return "risk guardrail: entries halted by operator (/stop)"
        return ""

    def clamp_risk(self, risk_usd: float, equity: float) -> float:
        cap = equity * float(self.ceilings["max_risk_pct"])
        return min(risk_usd, cap) if cap > 0 else risk_usd

    def positions_full(self, open_count: int) -> bool:
        return open_count >= int(self.ceilings["max_open_positions"])

    # ---- per-tick update ---------------------------------------------------
    def update(self, equity_total: float, day_start_equity: float) -> list:
        """Feed the current total equity (realized + unrealized). Returns
        event names that fired this tick: 'daily_loss_halt', 'hard_stop'."""
        events = []
        if equity_total > self.peak_equity:
            self.peak_equity = equity_total
        if day_start_equity > 0 and not self.daily_halted:
            loss_pct = (day_start_equity - equity_total) / day_start_equity
            if loss_pct >= float(self.ceilings["max_daily_loss_pct"]):
                self.daily_halted = True
                events.append("daily_loss_halt")
        if self.peak_equity > 0 and not self.halted:
            dd = (self.peak_equity - equity_total) / self.peak_equity
            if dd >= float(self.ceilings["max_drawdown_pct"]):
                self.halted = True
                self.halt_reason = (
                    f"equity hard stop: drawdown {dd * 100:.1f}% from peak "
                    f"${self.peak_equity:,.2f} reached the "
                    f"{float(self.ceilings['max_drawdown_pct']) * 100:.0f}% ceiling")
                events.append("hard_stop")
        return events

    def roll_day(self):
        self.daily_halted = False

    def resume(self):
        """Human resume after a hard stop (settings API action)."""
        self.halted = False
        self.halt_reason = ""

    def to_state(self) -> dict:
        return {"peak_equity": self.peak_equity, "halted": self.halted,
                "halt_reason": self.halt_reason,
                "daily_halted": self.daily_halted,
                "manual_halt": self.manual_halt}
