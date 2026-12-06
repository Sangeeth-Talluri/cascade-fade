#!/usr/bin/env python3
"""Liquidation-hunting desk for Hyperliquid perps — PAPER TRADING ONLY.

Reads public market data, estimates liquidation clusters, and simulates
fade trades against a paper account. It never connects a wallet, never
signs anything, and never touches the exchange endpoint.

Usage:  .venv/bin/python main.py [--config config.json] [--fresh] [--port N]
Dashboard: http://localhost:8787
"""
import argparse
import asyncio
import os
import threading

from desk.config import load_config
from desk.dashboard import serve
from desk.engine import Engine


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--fresh", action="store_true",
                    help="ignore saved paper-wallet state and start over")
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    port = args.port or int(cfg["engine"]["dashboard_port"])
    root = os.path.dirname(os.path.abspath(__file__))
    engine = Engine(cfg, os.path.join(root, "data"), fresh=args.fresh)

    t = threading.Thread(target=serve, args=(lambda: engine.snapshot, port), daemon=True)
    t.start()
    print(f"LIQ DESK (PAPER) dashboard: http://localhost:{port}", flush=True)
    try:
        asyncio.run(engine.run())
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
