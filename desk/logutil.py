"""Operator logging for the desk.

One logger tree (`cascadefade.*`) for the whole process, configured once
from config (`logging.level`) with an environment override
(`CASCADEFADE_LOG_LEVEL`). Levels: DEBUG / INFO / WARNING / ERROR —
the standard production knob (the scrape's gap #8: the desk previously
used bare print() with no levels at all).

The engine's dashboard log lines still go through `Engine.log()` (they
are part of the UI); this module is the operator-facing stream an
attendant can grep, ship, or silence by level.
"""
import logging
import os

ROOT_NAME = "cascadefade"
_configured = False


def _level_from(cfg) -> int:
    name = os.environ.get("CASCADEFADE_LOG_LEVEL", "")
    if not name and cfg:
        name = (cfg.get("logging", {}) or {}).get("level", "INFO")
    return getattr(logging, str(name).upper(), logging.INFO)


def setup_logging(cfg: dict = None) -> logging.Logger:
    """Configure (once) and return the root desk logger."""
    global _configured
    root = logging.getLogger(ROOT_NAME)
    root.setLevel(_level_from(cfg))
    if not _configured:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S"))
        root.addHandler(handler)
        root.propagate = False
        _configured = True
    return root


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"{ROOT_NAME}.{name}")


def level_name() -> str:
    return logging.getLevelName(logging.getLogger(ROOT_NAME).level)
