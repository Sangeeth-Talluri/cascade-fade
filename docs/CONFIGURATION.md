# Configuration reference

Every knob lives in `config.json` (one file, repo root). Two override
layers sit on top of it, both deliberate:

1. **Dashboard settings** — the settings panel (see OPERATIONS.md)
   edits a whitelisted subset live and persists it to
   `data/settings.json`; those values are applied over `config.json`
   at boot. Delete `data/settings.json` to return to file values.
2. **`ceilings.json`** — operator hard ceilings for risk (see `risk`
   below). It can only *tighten* the `risk` values in `config.json`,
   never loosen them.

Secrets are never read from config files — only from the environment
variables named below.

## paper
| Key | Default | Meaning |
|---|---|---|
| `starting_equity` | 250.0 | Simulated account size ($) |
| `risk_pct` | 0.02 | Fraction of equity risked per fade, before tier multiplier (settings-editable, capped at 0.10) |
| `sim_leverage` | 10 | Simulated leverage for margin math; clamped by risk ceilings |

## universe
| Key | Default | Meaning |
|---|---|---|
| `size` | 8 | Coins watched |
| `required` | BTC, ETH, SOL, HYPE | Always in the universe |
| `candidates` | XRP, DOGE, … | Remaining slots filled by open-interest $ ranking |
| `disabled` | [] | Coins switched off (settings-editable) |

## model — the liquidation map (all assumptions, labeled ESTIMATED)
| Key | Default | Meaning |
|---|---|---|
| `mmr` | 0.005 | Maintenance margin rate in the liq-price formulas |
| `long_share` | 0.5 | Fraction of OI assumed long |
| `leverage_distribution` | 5x 15%, 10x 25%, 20x 30%, 25x 15%, 50x 15% | How OI is split across leverage tiers |
| `depth_band_pct` | 2.0 | Book-depth band around mark for pull scores |
| `map_refresh_seconds` | 60 | Cluster map rebuild cadence |
| `ctx_poll_seconds` | 20 | REST poll cadence for OI/funding |

## cascade
| Key | Default | Meaning |
|---|---|---|
| `band_width_pct` | 1.0 | Price band that ties prints to a cluster |
| `rate_window_seconds` | 60 | Flow-rate window |
| `timeout_seconds` | 900 | Cascade gives up after this long |
| `recovery_confirm_seconds` | 30 | Quiet period that confirms a cascade finished |

## gate — THE GATE (settings-editable)
| Key | Default | Meaning |
|---|---|---|
| `burn_min` | 0.80 | Minimum burn (liquidated $ ÷ cluster $) to fade |
| `rate_max_frac` | 0.25 | Flow must have fallen to ≤ this fraction of peak |
| `tier_burn` | 0.85 | Burn at/above which tier can exceed 0.5 |
| `tier15_cluster_usd` | 20000000 | Cluster size ($) needed for the 1.5 tier |

## exits (settings-editable)
| Key | Default | Meaning |
|---|---|---|
| `tp_retrace` | 0.5 | Take-profit at this fraction of the cascade move retraced |
| `stop_buffer_pct` | 0.15 | Stop placed this % beyond the cascade extreme |
| `max_hold_seconds` | 1800 | Time stop |

## strategy
| Key | Default | Meaning |
|---|---|---|
| `name` | `cascade_fade` | `cascade_fade` or `pullback` (settings-editable; see STRATEGY-AUTHORING.md) |

## pullback — the second built-in strategy
| Key | Default | Meaning |
|---|---|---|
| `drop_pct` / `pump_pct` | 2.5 / 2.5 | Fall/rise from the rolling extreme that arms an entry |
| `rebound_pct` | 0.4 | Bounce off the extreme that confirms entry |
| `window_evals` | 30 | Rolling window, in strategy evaluations |
| `cooldown_evals` | 20 | Evaluations to sit out after a trade on a coin |
| `allow_shorts` | true | Whether pump-fades (shorts) are taken |

## risk — account guardrails, enforced in the broker
| Key | Default | Meaning |
|---|---|---|
| `max_risk_pct` | 0.05 | Ceiling: per-trade risk can never exceed this fraction of equity |
| `max_open_positions` | 32 | Ceiling on simultaneous positions |
| `max_sim_leverage` | 50 | Ceiling on simulated leverage |
| `max_daily_loss_pct` | 0.20 | Realized PnL at/below −20% of start-of-day equity halts entries until the next day |
| `max_drawdown_pct` | 0.35 | Equity (incl. unrealized) 35% below its peak = hard stop |
| `hard_stop_closes_positions` | true | The hard stop also closes all positions at mark |
| `ceilings_file` | `ceilings.json` | Optional tighten-only overrides (see `ceilings.example.json`) |

A hard stop stays in force until an operator clears it (dashboard
settings panel → "Resume after hard stop", or a restart reviews it —
the halt state is persisted in the store). `/stop` on Telegram sets a
softer manual halt; `/start` clears that but never a hard stop.

## engine / dashboard
| Key | Default | Meaning |
|---|---|---|
| `tick_seconds` | 2.0 | Engine tick cadence |
| `candle_interval` | `1m` | Candle feed interval |
| `candles_kept` | 120 | Candles retained per coin |
| `dashboard_port` | 8787 | Default dashboard port (`--port` wins) |

Environment: `CASCADEFADE_BIND` (default `127.0.0.1`; see the security
note in OPERATIONS.md), `CASCADEFADE_SETTINGS_TOKEN` (if set, the
dashboard requires it for settings POSTs), `CASCADEFADE_LOG_LEVEL`.

## logging
| Key | Default | Meaning |
|---|---|---|
| `level` | `INFO` | `DEBUG`/`INFO`/`WARNING`/`ERROR`; env `CASCADEFADE_LOG_LEVEL` wins |

## backtest
| Key | Default | Meaning |
|---|---|---|
| `assumed_depth_usd` | 6000000 | Constant book depth used by the model in replays |
| `candles_per_request` | 1400 | REST page size when fetching candles |
| `fill_model.latency_ms` | 0 | Entry delay; fills at the first print at/after the delay |
| `fill_model.queue_ahead_usd` | 0 | $ that must trade through the entry level before a fill counts (else the fill is MISSED) |
| `fill_model.slippage_bps` | 0 | Slippage charged against every fill |
| `fill_model.fee_bps` | 0 | Fee per side, bps of notional |

All four fill-model values default to 0, which reproduces the original
at-print fills exactly. CLI flags (`--latency-ms` etc.) override per run.
Still a model — see the backtest disclaimer in any report.

## alerts
| Key | Default | Meaning |
|---|---|---|
| `enabled` | false | Master switch |
| `events` | cascade_detected, order_opened, position_closed | Which events send |
| `cascade_min_cluster_usd` | 0 | `cascade_detected` fires only for clusters at/above this $ (settings-editable) |
| `cascade_min_pull` | 0 | `cascade_detected` fires only at/above this pull score (settings-editable) |
| `timeout_seconds` | 5 | Per-delivery timeout; failures never break the desk |
| `webhook_url` / `webhook_url_env` | "" / `CASCADEFADE_WEBHOOK_URL` | Generic webhook |
| `telegram.bot_token_env` | `CASCADEFADE_TELEGRAM_BOT_TOKEN` | Telegram bot token source |
| `telegram.chat_id_env` | `CASCADEFADE_TELEGRAM_CHAT_ID` | Telegram chat source |
| `discord_webhook_url` / `discord_webhook_url_env` | "" / `CASCADEFADE_DISCORD_WEBHOOK_URL` | Discord |

## telegram_control — two-way bot commands
| Key | Default | Meaning |
|---|---|---|
| `enabled` | false | Master switch (independent of alerts) |
| `poll_timeout_seconds` | 20 | Long-poll timeout |

Uses the same bot token / chat id env vars as Telegram alerts. Only
that one chat id may command. Commands: `/status /balance /wallet
/profit /daily /stop /start /help` — all paper; `/stop` halts new
entries, `/start` resumes (it cannot clear a risk hard stop).

## exchange — data adapters (backtest/tooling)
| Key | Default | Meaning |
|---|---|---|
| `name` | `hyperliquid` | `hyperliquid` or `okx` |

Drives where `backtest --exchange` (default: this value) reads candles
and OI. The LIVE desk is Hyperliquid-only: its websocket feed and the
cluster model are Hyperliquid's; configuring `okx` makes the engine
log a warning and stay on Hyperliquid. The OKX adapter is public REST
(universe/context/candles/books), verified live 2026-12-06.

## demo
| Key | Default | Meaning |
|---|---|---|
| `seed` | 42 | Sample-data seed |
| `tick_seconds` | 1.0 | Demo tick cadence |

## Signal webhook (no config keys)
`POST /signal` on the dashboard accepts TradingView-style JSON
(`{"coin": "SOL", "action": "long", "price": 123.4, "source": "tv"}`).
It records an `external_signal` entry in the decision trace — an
annotation only. It can never open a position or bypass the gate.
