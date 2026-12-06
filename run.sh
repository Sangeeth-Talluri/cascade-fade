#!/bin/sh
# Start the paper liquidation desk. Dashboard: http://localhost:8787
cd "$(dirname "$0")"
exec .venv/bin/python main.py "$@"
