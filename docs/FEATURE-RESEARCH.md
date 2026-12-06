# Feature research — what complete projects in this space have

*Compiled December 2026 from a survey of comparable open-source projects
(general trading bots and terminals, exchange-specific tools, liquidation
trackers, paper-trading and backtesting tools), gathered via GitHub
search and by reading the leading projects' documentation. Features are
described generically; this document names no source projects.*

## What the landscape looks like

- The most-starred projects in the wider space (roughly 5k–40k+ stars)
  are general-purpose trading bots and terminals. Their shared pattern
  is remarkably consistent: **a dry-run / paper mode, backtesting, a web
  UI, Telegram or Discord control/alerts, and Docker as the first
  quickstart path.**
- Exchange-specific tools cluster much smaller (roughly 500–7k stars):
  SDKs, general bots with an exchange connector, AI trading terminals,
  and small single-purpose trackers (for example big-trade alert bots).
- Liquidation-specific tools are the smallest group of all (roughly
  100–600 stars): liquidation-map visualizers built from execution
  data, and a couple of liquidation-hunting counter-trade bots. The
  niche is genuinely under-served — an estimated cluster map + burn/rate
  gate + full decision trace (CascadeFade's angle) is not what the
  popular projects do.
- Live execution is a headline feature of most top general bots. It is
  deliberately **out of scope** here: CascadeFade's identity is
  paper-only, and adding a real-order path is a separate decision, not
  a feature gap to close quietly.

## Presentation patterns in the winners' READMEs

- Logo + badge row at the very top (CI, license, language, chat).
- A dashboard screenshot immediately after the one-paragraph intro.
- An upfront risk disclaimer.
- A checkbox feature list.
- Docker quickstart *before* the native install.
- Community / support links at the bottom.

## Prioritized gap list (the build order this produced)

1. **Demo mode with bundled sample data** — runs with zero network,
   every dashboard panel populated. The single biggest try-ability gap:
   a visitor whose feed is down (or who just wants to look) otherwise
   sees an empty desk. ✅ built
2. **Docker image + one-command run** — every top project leads with
   it. ✅ built
3. **README presentation** — hero screenshot, badges, topics; the
   honest-limits section is a strength and stays, but a screenshot
   should hook the reader first. ✅ built
4. **Backtesting on historical candles with a results report** — the
   canonical feature of the big bots, and the first thing users ask
   for. (Here it is honestly labeled model-on-model: no historical OI
   or depth exists in the public API.) ✅ built
5. **Alerts out** — generic webhook at minimum, Telegram/Discord next;
   comparable projects treat this as table stakes, and a desk you must
   watch in a browser loses to one that pings you. ✅ built
6. **Exportable trade/decision reports** (CSV + standalone HTML) — the
   data already exists as JSONL; it just needed a user-facing export.
   ✅ built
7. **CLI status/health command** — one command that answers "is the
   desk alive, is the feed up, what's the wallet" without opening the
   dashboard. ✅ built
8. **CI workflow** — a GitHub Actions test run; powers the CI badge and
   signals maintenance. ✅ built
9. **Lower priority:** per-coin enable/disable toggles ✅ built ·
   multi-timeframe candles on the chart ✅ built · a historical
   heatmap view of past cluster maps — not built (the desk does not
   yet persist historical maps; noted as future work).
