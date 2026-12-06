"""Two-way Telegram control (gap #2) — the desk can be ASKED, not just
heard from.

Commands (only from the configured chat id — anyone else is ignored):

  /status   feed, equity, open positions, halt state, strategy
  /balance  equity + unrealized, one line
  /wallet   equity plus every open paper position
  /profit   all-time paper PnL      /daily   today's paper PnL
  /stop     halt new entries (operator halt — paper state only)
  /start    clear the operator halt (does NOT clear a risk hard stop;
            that needs the dashboard settings resume, by design)
  /help     the command list

Setup mirrors the alerts: the bot token and chat id come from the SAME
environment variables as Telegram alerts
(CASCADEFADE_TELEGRAM_BOT_TOKEN / CASCADEFADE_TELEGRAM_CHAT_ID), and the
feature is OFF unless `telegram_control.enabled` is true in config.
Polling (getUpdates long-poll in a daemon thread) — no public webhook,
no inbound port. Nothing here can touch real money: the desk is paper
by structure, and /stop//start only flip a paper halt flag.
"""
import json
import os
import time
import urllib.request

API_BASE = "https://api.telegram.org"
HELP = ("CascadeFade (PAPER) commands:\n"
        "/status — feed, equity, positions, halt state\n"
        "/balance — equity one-liner\n"
        "/wallet — open positions in detail\n"
        "/profit — all-time PnL · /daily — today's PnL\n"
        "/stop — halt new entries · /start — resume entries\n"
        "/help — this list")


def _default_api(token: str, method: str, payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        f"{API_BASE}/bot{token}/{method}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout + 10) as resp:
        return json.loads(resp.read().decode())


class TelegramController:
    """`api` is injectable for tests: api(method, payload, timeout)->dict."""

    def __init__(self, cfg: dict, snapshot_provider, broker,
                 api=None, on_change=None):
        a = cfg.get("alerts", {}) or {}
        tg = a.get("telegram", {}) or {}
        self.token = os.environ.get(
            tg.get("bot_token_env", "CASCADEFADE_TELEGRAM_BOT_TOKEN"), "")
        self.chat_id = str(os.environ.get(
            tg.get("chat_id_env", "CASCADEFADE_TELEGRAM_CHAT_ID"), ""))
        ctl = cfg.get("telegram_control", {}) or {}
        self.configured = bool(self.token and self.chat_id)
        self.enabled = bool(ctl.get("enabled", False)) and self.configured
        self.poll_timeout = float(ctl.get("poll_timeout_seconds", 20))
        self.snapshot_provider = snapshot_provider
        self.broker = broker
        self.on_change = on_change
        self.offset = 0
        self._api_raw = api  # (method, payload, timeout) signature-compatible

    # ---- transport -------------------------------------------------------
    def _api(self, method, payload, timeout):
        if self._api_raw is not None:
            return self._api_raw(method, payload, timeout)
        return _default_api(self.token, method, payload, timeout)

    def send(self, text: str):
        try:
            return self._api("sendMessage",
                             {"chat_id": self.chat_id, "text": text}, 10)
        except Exception:
            return None  # a dead chat API must never break the desk

    # ---- commands ----------------------------------------------------------
    def execute(self, cmd: str) -> str:
        snap = self.snapshot_provider() or {}
        w = snap.get("wallet", {}) or {}
        g = self.broker.guard
        if cmd == "/stop":
            g.manual_halt = True
            if self.on_change:
                self.on_change()
            return ("CascadeFade (PAPER): entries HALTED by operator. "
                    "Open positions still exit on their rules. /start resumes.")
        if cmd == "/start":
            if g.halted:
                return ("CascadeFade (PAPER): a risk HARD STOP is active "
                        f"({g.halt_reason}). /start cannot clear it — resume "
                        "from the dashboard settings panel.")
            g.manual_halt = False
            if self.on_change:
                self.on_change()
            return "CascadeFade (PAPER): entries RESUMED."
        if cmd == "/balance":
            return (f"CascadeFade (PAPER) balance: equity ${w.get('equity', 0):,.2f} "
                    f"(unrealized ${w.get('unrealized', 0):,.2f}), "
                    f"{len(w.get('positions', []))} open position(s).")
        if cmd == "/profit":
            return (f"CascadeFade (PAPER) profit: all-time ${w.get('pnl_all', 0):,.2f} "
                    f"over {w.get('trades', 0)} closed trades "
                    f"(W {w.get('wins', 0)} / L {w.get('losses', 0)}).")
        if cmd == "/daily":
            return f"CascadeFade (PAPER) today: ${w.get('pnl_today', 0):,.2f}."
        if cmd == "/wallet":
            lines = [f"CascadeFade (PAPER) wallet: equity ${w.get('equity', 0):,.2f}, "
                     f"all-time PnL ${w.get('pnl_all', 0):,.2f}."]
            for p in w.get("positions", []):
                lines.append(
                    "  {} {} @ {:g} · stop {:g} · tp {:g} · risk ${:,.2f}".format(
                        p.get("coin"), "LONG" if p.get("direction", 0) > 0 else "SHORT",
                        p.get("entry", 0), p.get("stop", 0), p.get("tp", 0),
                        p.get("risk_usd", 0)))
            if not w.get("positions"):
                lines.append("  no open positions.")
            return "\n".join(lines)
        if cmd == "/status":
            feed = snap.get("feed", {}) or {}
            state = ("HARD STOP" if g.halted else
                     "daily-loss halt" if g.daily_halted else
                     "operator halt" if g.manual_halt else "running")
            return (f"CascadeFade (PAPER) status: {state} · strategy "
                    f"{snap.get('strategy', '?')} · feed "
                    f"{'CONNECTED' if feed.get('connected') else 'DOWN'} · "
                    f"equity ${w.get('equity', 0):,.2f} · today "
                    f"${w.get('pnl_today', 0):,.2f} · "
                    f"{len(w.get('positions', []))} open · "
                    f"{(snap.get('outcomes') or {}).get('fades', 0)} fades, "
                    f"{(snap.get('outcomes') or {}).get('skips', 0)} gate skips.")
        return HELP

    def handle_update(self, upd: dict):
        """One getUpdates entry -> reply text or None. Only the configured
        chat may command; everything else is ignored silently."""
        msg = upd.get("message") or {}
        chat = str((msg.get("chat") or {}).get("id", ""))
        text = (msg.get("text") or "").strip()
        if chat != self.chat_id or not text.startswith("/"):
            return None
        cmd = text.split()[0].split("@")[0].lower()
        return self.execute(cmd)

    # ---- polling ------------------------------------------------------------
    def poll_once(self, timeout: float = 0) -> int:
        """Fetch and handle one batch of updates. Returns replies sent."""
        resp = self._api("getUpdates",
                         {"offset": self.offset, "timeout": int(timeout),
                          "allowed_updates": ["message"]}, timeout)
        sent = 0
        for upd in resp.get("result", []) if resp else []:
            self.offset = max(self.offset, int(upd.get("update_id", 0)) + 1)
            reply = self.handle_update(upd)
            if reply:
                self.send(reply)
                sent += 1
        return sent

    def run_forever(self):
        """Daemon-thread long-poll loop (started by the engine when
        telegram_control.enabled). Failures back off and retry."""
        while True:
            try:
                self.poll_once(timeout=self.poll_timeout)
            except Exception:
                time.sleep(5)
