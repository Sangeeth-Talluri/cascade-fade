# Operations runbook

## Start / stop

```bash
./run.sh                      # live desk, dashboard on http://localhost:8787
.venv/bin/python main.py demo # sample-data desk (no network); --port to move it
.venv/bin/python main.py --fresh   # wipe the paper store and start over
```

Stop with Ctrl-C. State (equity, positions, guardrail state, decision
trace) lives in `data/` and survives restarts — a restart resumes the
paper account where it left off, including a latched risk hard stop.

Docker: `docker compose up --build` (dashboard on host localhost only;
the paper wallet persists in a named volume). The Docker path was
authored carefully but is not verified on a Docker host — reports
welcome.

## Daily checks

```bash
.venv/bin/python main.py status     # feed up? wallet? positions?
curl -s localhost:8787/health       # machine-readable health
curl -s localhost:8787/metrics      # Prometheus text: equity, counters
.venv/bin/python main.py wallet     # full paper wallet overview
```

`/health` reports feed connected/reconnects, last-message age, uptime,
open positions, equity and whether entries are halted. It returns
HTTP 200 while the process serves — "process up" and "feed live" are
separate fields on purpose: a desk with a dead feed is up but useless,
and the payload says so.

Key metrics: `cascadefade_equity_usd`, `cascadefade_unrealized_usd`,
`cascadefade_open_positions`, `cascadefade_trades_total`,
`cascadefade_fades_total`, `cascadefade_gate_skips_total`,
`cascadefade_feed_messages_total{channel=...}`,
`cascadefade_feed_reconnects_total`, `cascadefade_uptime_seconds`,
`cascadefade_feed_connected`. Guardrail state (halt flags and the
effective ceilings) is on `/health` and in the snapshot.

## The settings panel (dashboard)

The SETTINGS section of the dashboard edits the whitelisted runtime
parameters (gate thresholds, risk %, exit rules, per-coin disable,
cascade alert floors, active strategy) and applies them **live** —
no restart. Saves persist to `data/settings.json` and are re-applied
at boot. If a risk hard stop has latched, the panel shows it and
offers "Resume after hard stop".

**Security, plainly:** the dashboard is a local operator tool. It
binds `127.0.0.1` by default (`CASCADEFADE_BIND` overrides). Anyone
who can reach the dashboard port can read the desk; anyone who can
POST can change paper settings and post signals. If you open the
bind, set `CASCADEFADE_SETTINGS_TOKEN` and treat the port like an
admin interface — because it is one. There is no user system and no
TLS; do not expose it to the internet.

## Telegram control

With `telegram_control.enabled: true` and the Telegram env vars set
(see CONFIGURATION.md), message your bot:

`/status /balance /wallet /profit /daily /stop /start /help`

Only the configured chat id is obeyed; every other chat is ignored.
`/stop` halts new paper entries (positions still exit normally);
`/start` resumes. A risk hard stop cannot be cleared from Telegram.

## MCP (AI-assistant access)

```bash
.venv/bin/python main.py mcp [--port 8787]
```

Stdio MCP server with five read-only tools (`desk_status`,
`desk_positions`, `desk_decisions`, `desk_wallet`,
`desk_export_summary`). Point any MCP client at that command. There
are no write tools — an assistant can look, never trade (there is
nothing real to trade with anyway).

## Backtests, optimization, statistics

```bash
.venv/bin/python main.py backtest --coin SOL --hours 24 [--exchange okx]
.venv/bin/python main.py backtest --coin SOL --hours 24 \
    --latency-ms 250 --queue-usd 50000 --slippage-bps 5 --fee-bps 4.5
.venv/bin/python main.py optimize --coin SOL --hours 24 --method grid
.venv/bin/python main.py montecarlo                 # over the paper record
.venv/bin/python main.py montecarlo --trades-json backtest-report.json
.venv/bin/python main.py export                     # CSV + HTML from the store
```

Read every disclaimer printed by these tools. Backtests are
model-on-model; the optimizer's winner is the most overfit row until
validated out-of-sample; Monte Carlo describes the record you have,
not the future.

## Logs

The `cascadefade.*` logger tree writes timestamped lines to stderr.
Level: `logging.level` in config, or `CASCADEFADE_LOG_LEVEL`
(`DEBUG` is noisy — every gate evaluation neighborhood; `INFO` is the
operating level). Under systemd/nohup, redirect stderr to a file and
rotate it; the desk itself does not manage log files.

## The store

`data/` holds `state.json` (broker + guardrail state), JSONL decision
and trade traces, the equity curve, and `settings.json` (UI overrides).
Back it up by copying the directory while the desk is stopped.
`--fresh` (or deleting the directory) starts a new $250 paper account.
Exports (`main.py export`) are the portable record; the JSONL traces
are the audit trail.
