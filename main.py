#!/usr/bin/env python3
"""CascadeFade — liquidation-hunting desk for Hyperliquid perps.
PAPER TRADING ONLY.

Reads public market data, estimates liquidation clusters, and simulates
fade trades against a paper account. It never connects a wallet, never
signs anything, and never touches the exchange endpoint.

Commands:
  run       (default) live desk on public data   main.py [--fresh] [--port N]
  demo      full desk on bundled sample data     main.py demo [--port N]
  backtest  gate/burn model over history         main.py backtest --coin SOL --hours 24
  optimize  parameter search over backtests      main.py optimize --coin SOL --hours 24
  montecarlo luck-vs-skill stats on a trade record  main.py montecarlo [--data-dir data]
  wallet    paper wallet overview                main.py wallet
  mcp       read-only MCP server (stdio)         main.py mcp
  export    CSV + HTML reports from the store    main.py export [--out-dir exports]
  status    one-shot health / wallet summary     main.py status
  proof     walk-forward proof pipeline          main.py proof --coin BTC --days 180

Dashboard: http://localhost:8787
"""
import argparse
import asyncio
import os
import threading

from desk.config import load_config
from desk.dashboard import serve

ROOT = os.path.dirname(os.path.abspath(__file__))
COMMANDS = ("demo", "backtest", "export", "status", "optimize",
            "montecarlo", "wallet", "mcp", "memecoin", "proof")


def _serve_dashboard(snapshot_provider, port, engine=None):
    kwargs = {"data_dir": os.path.join(ROOT, "data")}
    if engine is not None:
        kwargs["settings_api"] = {"get": engine.settings_view,
                                  "apply": engine.apply_settings}
        kwargs["signal_sink"] = engine.ingest_signal
    t = threading.Thread(target=serve,
                         args=(snapshot_provider, port),
                         kwargs=kwargs,
                         daemon=True)
    t.start()
    print(f"CascadeFade (PAPER) dashboard: http://localhost:{port}", flush=True)


def cmd_run(args):
    from desk.engine import Engine
    cfg = load_config(args.config)
    port = args.port or int(cfg["engine"]["dashboard_port"])
    engine = Engine(cfg, os.path.join(ROOT, "data"), fresh=args.fresh)
    _serve_dashboard(lambda: engine.snapshot, port, engine=engine)
    try:
        asyncio.run(engine.run())
    except KeyboardInterrupt:
        print("stopped")


def cmd_demo(args):
    from desk.demo import DemoEngine
    cfg = load_config(args.config)
    port = args.port or int(cfg["engine"]["dashboard_port"])
    demo = DemoEngine(cfg)
    _serve_dashboard(lambda: demo.snapshot, port, engine=demo.engine)
    print("DEMO MODE — sample data only, no live feed.", flush=True)
    try:
        demo.run()
    except KeyboardInterrupt:
        print("stopped")


def cmd_backtest(args):
    from desk.backtest import main as backtest_main
    backtest_main(args)


def cmd_export(args):
    from desk.exports import main as export_main
    export_main(args)


def cmd_status(args):
    from desk.status import main as status_main
    status_main(args)


def cmd_optimize(args):
    from desk.optimize import main as optimize_main
    optimize_main(args)


def cmd_montecarlo(args):
    from desk.montecarlo import main as montecarlo_main
    montecarlo_main(args)


def cmd_wallet(args):
    from desk.wallet import main as wallet_main
    wallet_main(args)


def cmd_memecoin(args):
    from desk.memecoin import main as memecoin_main
    memecoin_main(args)


def cmd_proof(args):
    from desk.proof import main as proof_main
    proof_main(args)


def cmd_mcp(args):
    from desk.mcp_server import main as mcp_main
    mcp_main(args)


def main():
    import sys
    argv = sys.argv[1:]
    cmd = "run"
    if argv and argv[0] in COMMANDS:
        cmd, argv = argv[0], argv[1:]
    elif argv and argv[0] == "run":
        argv = argv[1:]

    ap = argparse.ArgumentParser(prog=f"main.py {cmd}")
    ap.add_argument("--config", default=None)
    if cmd in ("run", "demo"):
        ap.add_argument("--port", type=int, default=None)
    if cmd == "run":
        ap.add_argument("--fresh", action="store_true",
                        help="ignore saved paper-wallet state and start over")
        ap.add_argument("--demo", action="store_true",
                        help="alias for the demo command")
    if cmd == "backtest":
        ap.add_argument("--coin", default="SOL")
        ap.add_argument("--hours", type=float, default=24.0)
        ap.add_argument("--interval", default="1m")
        ap.add_argument("--oi-usd", type=float, default=None,
                        help="assumed open interest $ (default: live ctx, else $100M)")
        ap.add_argument("--depth-usd", type=float, default=None,
                        help="assumed book depth $ within the band")
        ap.add_argument("--out", default=None, help="write the JSON report here")
        ap.add_argument("--candles-json", default=None,
                        help="read candles from a local JSON file instead of the API")
        ap.add_argument("--exchange", default=None,
                        help="data adapter for candles/OI: hyperliquid (default) or okx")
        ap.add_argument("--latency-ms", type=float, default=None,
                        help="fill model: entry latency in ms (fills at a later print)")
        ap.add_argument("--slippage-bps", type=float, default=None,
                        help="fill model: slippage charged on every fill, in bps")
        ap.add_argument("--fee-bps", type=float, default=None,
                        help="fill model: fee per side, in bps of notional")
        ap.add_argument("--queue-usd", type=float, default=None,
                        help="fill model: $ that must trade through the entry "
                             "level before the fill counts (queue position)")
    if cmd == "export":
        ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
        ap.add_argument("--out-dir", default=os.path.join(ROOT, "exports"))
    if cmd == "optimize":
        ap.add_argument("--coin", default="SOL")
        ap.add_argument("--hours", type=float, default=24.0)
        ap.add_argument("--interval", default="1m")
        ap.add_argument("--oi-usd", type=float, default=None)
        ap.add_argument("--depth-usd", type=float, default=None)
        ap.add_argument("--candles-json", default=None)
        ap.add_argument("--method", choices=("grid", "random"), default="grid")
        ap.add_argument("--trials", type=int, default=24,
                        help="random search: number of combos to try")
        ap.add_argument("--seed", type=int, default=42)
        ap.add_argument("--space", default=None,
                        help='JSON param space, e.g. {"gate.burn_min": [0.7, 0.8]}')
        ap.add_argument("--out", default=None)
        ap.add_argument("--latency-ms", type=float, default=None)
        ap.add_argument("--slippage-bps", type=float, default=None)
        ap.add_argument("--fee-bps", type=float, default=None)
        ap.add_argument("--queue-usd", type=float, default=None)
    if cmd == "montecarlo":
        ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
        ap.add_argument("--trades-json", default=None,
                        help="backtest report JSON (uses its trades_list) "
                             "instead of the store")
        ap.add_argument("--runs", type=int, default=1000)
        ap.add_argument("--seed", type=int, default=42)
        ap.add_argument("--out", default=None)
    if cmd == "wallet":
        ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
        ap.add_argument("--port", type=int, default=None)
    if cmd == "mcp":
        ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
        ap.add_argument("--port", type=int, default=None)
    if cmd == "memecoin":
        ap.add_argument("--tokens", type=int, default=1938)
        ap.add_argument("--equity", type=float, default=40.0)
        ap.add_argument("--seed", type=int, default=42)
    if cmd == "proof":
        ap.add_argument("--coin", default="BTC")
        ap.add_argument("--days", type=int, default=90)
        ap.add_argument("--seed", type=int, default=42)
        ap.add_argument("--offline", action="store_true",
                        help="seeded synthetic data instead of public API")
        ap.add_argument("--journal", default=None,
                        help="append every signal/fill/fee to this JSONL")
        ap.add_argument("--out", default=None)
    if cmd == "status":
        ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
        ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args(argv)
    if cmd == "run" and getattr(args, "demo", False):
        cmd = "demo"
    {"run": cmd_run, "demo": cmd_demo, "backtest": cmd_backtest,
     "export": cmd_export, "status": cmd_status, "optimize": cmd_optimize,
     "montecarlo": cmd_montecarlo, "wallet": cmd_wallet, "mcp": cmd_mcp,
     "memecoin": cmd_memecoin, "proof": cmd_proof}[cmd](args)


if __name__ == "__main__":
    main()
