"""Loads the single config file (config.json) for the whole desk."""
import json
import os

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")


def load_config(path: str = None) -> dict:
    with open(path or DEFAULT_PATH, "r") as f:
        return json.load(f)
