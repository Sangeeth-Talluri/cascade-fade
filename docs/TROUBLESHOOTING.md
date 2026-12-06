# Troubleshooting

## The dashboard loads but the feed shows disconnected / no trades move

The desk retries the REST universe fetch forever at startup and the
websocket reconnects with backoff — transient network loss heals by
itself. Check, in order:

1. `curl -s localhost:8787/health` — `feed.last_msg_age_s` growing
   means the socket is up but silent; `feed_connected: false` means
   it is down/reconnecting.
2. Can this machine reach the API at all?
   `curl -s -X POST https://api.hyperliquid.xyz/info -H 'Content-Type: application/json' -d '{"type":"metaAndAssetCtxs"}' | head -c 200`
3. Read the log (stderr) — look for `engine` warnings about the
   universe fetch and `feed` reconnect lines.

A quiet market and a dead feed look identical on the price panels.
They do not look identical on `/health`. Believe `/health`.

## No cascades, no fades, for hours

Usually the market, not the desk: cascades need a cluster level to be
traded through with real flow. Confirm the desk is seeing flow
(`/metrics`: the `cascadefade_feed_messages_total` trade-channel
series rising)
and check the decision trace — watches and skips mean the model is
working and the gate is (correctly) refusing. Zero *decisions* plus
zero trade messages means feed trouble (above), not a quiet market.

## Entries halted and nothing opens

The snapshot's `entries_halted` + `guardrails.halt_reason` say why:

- **daily loss** — realized PnL hit `risk.max_daily_loss_pct`; clears
  by itself at the next UTC day roll.
- **hard stop (drawdown)** — equity fell `risk.max_drawdown_pct` from
  its peak; positions were closed if `hard_stop_closes_positions`.
  Clear it deliberately: dashboard settings panel → "Resume after
  hard stop". Telegram `/start` will *not* clear it.
- **operator halt** — someone sent `/stop` (Telegram) — `/start`
  clears it.
- **ceiling blocks** — skips carry reasons like "risk ceiling: max
  open positions reached" or "risk 5.00% above ceiling 5.00%" — the
  broker refused at the ceiling. Loosening requires editing
  `config.json` (and `ceilings.json` can only tighten, never loosen).

## Settings panel: save fails with 403

`CASCADEFADE_SETTINGS_TOKEN` is set for this process and the browser
didn't send it. Enter the token in the panel's token field (it is
kept in the page, not stored server-side). If you didn't set a token,
a 403 means something else is proxying the port — check what is
actually listening.

## Settings panel: save "worked" but a value didn't change

Only whitelisted keys are editable from the UI, and numeric fields are
range-checked (e.g. `paper.risk_pct` ≤ 0.10, probabilities in (0, 1]).
Out-of-range or unknown keys are rejected with the reason in the
response — the panel shows it. Everything else is `config.json` +
restart.

## Telegram bot never answers

- `telegram_control.enabled` must be `true` — it is independent of
  `alerts.enabled`.
- Both env vars must be set **in the desk process's environment**
  (`CASCADEFADE_TELEGRAM_BOT_TOKEN`, `CASCADEFADE_TELEGRAM_CHAT_ID`).
- Commands from any other chat id are silently ignored — verify you
  are messaging from the configured chat (message the bot, then read
  your chat id from the bot API's `getUpdates` if unsure).
- The bot polls; allow one poll interval (`poll_timeout_seconds`,
  default 20s) for a reply.

## Backtest shows 0 trades

- The window may genuinely contain no gate-passing cascade — check
  `cascades_seen` in the report; 0 cascades = the model found nothing
  to fade in that window.
- With a fill model on, check `fills_missed`: a large
  `--queue-usd` can legitimately eat every fill (that's the point of
  the model). The report prints filled vs missed.
- `--candles-json` files must be Hyperliquid-shaped candle dicts
  (`t/o/h/l/c/v`); OKX-shaped rows need the OKX adapter path
  (`--exchange okx`) instead.

## Optimizer: every combo has 0 trades / best is null

Same window problem as the backtest — no combo can rank on a window
with no cascades. Pick a window with action (check with a plain
backtest first), or lower `min_trades` expectations and treat the
output as noise. And read the overfitting warning printed on every
report before believing any "best" row.

## OKX adapter errors

- The adapter uses bulk tickers + open-interest endpoints. OKX's
  `/market/instruments` endpoint is not used (it 404s from some
  egress regions); if tickers/OI calls fail with HTTP errors, the
  venue is likely geo-blocking this machine — the error says which
  call failed. Hyperliquid remains the default and the live desk.
- OKX candles are fetched one page (300) per call — long windows at
  fine intervals return the most recent 300 candles only.

## Port already in use

Another desk (or the demo) holds the port. `main.py --port 8789`
moves the dashboard; the engine itself is unaffected. Note that two
desks sharing one `data/` directory will corrupt each other's state —
the live commands always use the checkout's `data/`, so run
experiments from a separate copy of the tree (the demo is safe: it
uses a throwaway temp store).

## Docker: dashboard unreachable

The compose file binds the dashboard to host localhost. If the desk
logs show it listening inside the container but the host can't reach
it, check `docker compose ps` for the port mapping. (The Docker path
is not verified on a Docker host — reports welcome.)
