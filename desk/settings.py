"""Runtime settings — the parameters the dashboard may edit live (gap #3).

A strict whitelist with types and ranges. Everything else in config.json
stays file-only. Applied values mutate the live config dict IN PLACE
(the strategy and broker hold references into it, so edits take effect
on the next tick — no restart) and persist to `data/settings.json`,
which the engine re-applies at startup.

This is a LOCAL operator tool. The dashboard binds 127.0.0.1 by
default; anyone who can open the page can change these settings. If
the bind is opened (CASCADEFADE_BIND), set CASCADEFADE_SETTINGS_TOKEN
and the POSTs must carry it — and understand that you have put a
trading-desk control surface on a network.
"""
import json
import os

from .strategies import available as strategy_names

# dotted key -> (kind, min, max); kinds: float, int, list_str, strategy
SCHEMA = {
    "gate.burn_min": ("float", 0.0, 1.0),
    "gate.rate_max_frac": ("float", 0.0, 1.0),
    "gate.tier_burn": ("float", 0.0, 1.0),
    "gate.tier15_cluster_usd": ("float", 0.0, None),
    "paper.risk_pct": ("float", 0.0, 0.10),
    "exits.tp_retrace": ("float", 0.0, 1.0),
    "exits.stop_buffer_pct": ("float", 0.0, 5.0),
    "exits.max_hold_seconds": ("int", 60, 86400),
    "universe.disabled": ("list_str", None, None),
    "alerts.cascade_min_cluster_usd": ("float", 0.0, None),
    "alerts.cascade_min_pull": ("float", 0.0, None),
    "strategy.name": ("strategy", None, None),
}

FILENAME = "settings.json"


def flatten_payload(payload: dict, prefix: str = "") -> dict:
    """Accept nested dicts ({"gate": {"burn_min": 0.8}}) or already-flat
    dotted keys; return flat dotted -> value."""
    out = {}
    for k, v in payload.items():
        key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(flatten_payload(v, key))
        else:
            out[key] = v
    return out


def _get(cfg: dict, dotted: str):
    node = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _set(cfg: dict, dotted: str, value):
    parts = dotted.split(".")
    node = cfg
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def validate_overrides(flat: dict) -> dict:
    """Validate a flat dotted->value dict against the whitelist.
    Returns the cleaned dict; raises ValueError on anything unknown,
    mistyped, or out of range."""
    out = {}
    for key, value in flat.items():
        if key not in SCHEMA:
            raise ValueError(f"unknown setting: {key}")
        kind, lo, hi = SCHEMA[key]
        if kind == "float":
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be a number")
        elif kind == "int":
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be an integer")
        elif kind == "list_str":
            if isinstance(value, str):
                value = [s.strip() for s in value.split(",") if s.strip()]
            if not isinstance(value, list) or not all(isinstance(s, str) for s in value):
                raise ValueError(f"{key} must be a list of coin names")
        elif kind == "strategy":
            if value not in strategy_names():
                raise ValueError(f"{key} must be one of {strategy_names()}")
        if lo is not None and value < lo:
            raise ValueError(f"{key} must be >= {lo}")
        if hi is not None and value > hi:
            raise ValueError(f"{key} must be <= {hi}")
        out[key] = value
    return out


def current_values(cfg: dict) -> dict:
    return {k: _get(cfg, k) for k in SCHEMA}


def apply_overrides(cfg: dict, flat: dict):
    for k, v in flat.items():
        _set(cfg, k, v)


def load_saved(data_dir: str) -> dict:
    path = os.path.join(data_dir, FILENAME)
    if os.path.exists(path):
        try:
            with open(path) as f:
                data = json.load(f)
            return validate_overrides(data)
        except Exception:
            return {}
    return {}


def save_saved(data_dir: str, flat: dict):
    path = os.path.join(data_dir, FILENAME)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(flat, f, indent=2, sort_keys=True)
    os.replace(tmp, path)
