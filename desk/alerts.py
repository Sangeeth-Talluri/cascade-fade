"""Outbound alerts — PAPER DESK notifications only.

Sends a short message when the desk does something worth knowing about:

  * cascade_detected — price traded through an estimated cluster level and
    a cascade started (estimated flow, like everything on the map)
  * order_opened     — THE GATE passed and a paper fade was opened
  * position_closed  — a paper position closed (stop / take-profit / time)

Channels (all config-gated, ALL OFF by default):

  * generic webhook — POSTs JSON to `alerts.webhook_url`
  * Telegram        — Bot API sendMessage; token + chat id from env vars
  * Discord         — POSTs {"content": ...} to a channel webhook URL

Secrets are NEVER read from config.json values committed to the repo and
never stored by this module: tokens/URLs come from the environment
variables named in config (`alerts.webhook_url_env` etc.). A URL may also
be set directly in a LOCAL config file, but the committed defaults are
empty placeholders. Alert delivery failures are swallowed (returned as
False) — a dead alert endpoint must never break the desk.
"""
import json
import os
import urllib.request


def _default_post(url: str, body: bytes, timeout: float) -> bool:
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return 200 <= resp.status < 300


class Alerter:
    """Build one with the full config dict; call .notify(event, **fields).

    `poster` is injectable for tests: poster(url, body_bytes, timeout)->bool.
    """

    def __init__(self, cfg: dict, poster=None):
        a = cfg.get("alerts", {}) or {}
        self.enabled = bool(a.get("enabled", False))
        self.events = set(a.get("events", ["cascade_detected", "order_opened",
                                           "position_closed"]))
        self.timeout = float(a.get("timeout_seconds", 5))
        self.poster = poster or _default_post
        # user-set cascade alert thresholds (gap #12): a cascade_detected
        # alert fires only at/above BOTH floors (0 = alert on everything,
        # the original behavior). Other events are never thresholded.
        self.cascade_min_cluster_usd = float(a.get("cascade_min_cluster_usd", 0) or 0)
        self.cascade_min_pull = float(a.get("cascade_min_pull", 0) or 0)

        self.webhook_url = a.get("webhook_url") or os.environ.get(
            a.get("webhook_url_env", "CASCADEFADE_WEBHOOK_URL"), "")
        tg = a.get("telegram", {}) or {}
        self.tg_token = os.environ.get(
            tg.get("bot_token_env", "CASCADEFADE_TELEGRAM_BOT_TOKEN"), "")
        self.tg_chat = os.environ.get(
            tg.get("chat_id_env", "CASCADEFADE_TELEGRAM_CHAT_ID"), "")
        self.discord_url = a.get("discord_webhook_url") or os.environ.get(
            a.get("discord_webhook_url_env", "CASCADEFADE_DISCORD_WEBHOOK_URL"), "")

    def channels(self) -> list:
        """Names of channels that are actually configured (for status)."""
        out = []
        if self.webhook_url:
            out.append("webhook")
        if self.tg_token and self.tg_chat:
            out.append("telegram")
        if self.discord_url:
            out.append("discord")
        return out

    def active(self) -> bool:
        return self.enabled and bool(self.channels())

    # ------------------------------------------------------------------
    def format_message(self, event: str, fields: dict) -> str:
        coin = fields.get("coin", "?")
        if event == "cascade_detected":
            return (f"CascadeFade (PAPER): cascade detected on {coin} — "
                    f"{fields.get('side', '?')} cluster est. "
                    f"${fields.get('cluster_usd', 0):,.0f} @ {fields.get('level', 0):g} "
                    f"traded through. Watching the burn; the gate decides.")
        if event == "order_opened":
            return (f"CascadeFade (PAPER): gate passed on {coin} — opened paper "
                    f"{str(fields.get('direction', '?')).upper()} @ {fields.get('entry', 0):g}, "
                    f"risk ${fields.get('risk_usd', 0):,.2f}, tier {fields.get('tier', '?')}, "
                    f"burn {fields.get('burn', 0):.2f}. Stop {fields.get('stop', 0):g}, "
                    f"TP {fields.get('tp', 0):g}.")
        if event == "position_closed":
            return (f"CascadeFade (PAPER): position closed on {coin} — "
                    f"{fields.get('direction', '?')} {fields.get('entry', 0):g} → "
                    f"{fields.get('exit', 0):g}, PnL ${fields.get('pnl', 0):,.2f} "
                    f"({fields.get('reason', '?')}).")
        return f"CascadeFade (PAPER): {event} on {coin}: {fields}"

    def notify(self, event: str, **fields) -> bool:
        """Deliver one event to every configured channel. Returns True if
        at least one channel accepted it. Never raises."""
        if not self.enabled or event not in self.events:
            return False
        if event == "cascade_detected":
            if fields.get("cluster_usd", 0) < self.cascade_min_cluster_usd:
                return False
            if fields.get("pull", 0) < self.cascade_min_pull:
                return False
        chans = self.channels()
        if not chans:
            return False
        text = self.format_message(event, fields)
        ok = False
        for ch in chans:
            try:
                if ch == "webhook":
                    body = json.dumps({"event": event, "text": text,
                                       "paper": True, **fields}).encode()
                    ok = self.poster(self.webhook_url, body, self.timeout) or ok
                elif ch == "telegram":
                    url = f"https://api.telegram.org/bot{self.tg_token}/sendMessage"
                    body = json.dumps({"chat_id": self.tg_chat, "text": text}).encode()
                    ok = self.poster(url, body, self.timeout) or ok
                elif ch == "discord":
                    body = json.dumps({"content": text}).encode()
                    ok = self.poster(self.discord_url, body, self.timeout) or ok
            except Exception:
                pass  # a broken alert channel must never break the desk
        return ok
