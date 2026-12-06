"""Persistence: JSONL decision/trade/equity logs + a wallet state snapshot,
so the record survives restarts."""
import json
import os


class Store:
    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.decisions_path = os.path.join(data_dir, "decisions.jsonl")
        self.trades_path = os.path.join(data_dir, "trades.jsonl")
        self.equity_path = os.path.join(data_dir, "equity.jsonl")
        self.state_path = os.path.join(data_dir, "state.json")

    def _append(self, path, obj):
        with open(path, "a") as f:
            f.write(json.dumps(obj) + "\n")

    def decision(self, rec: dict):
        self._append(self.decisions_path, rec)

    def trade(self, rec: dict):
        self._append(self.trades_path, rec)

    def equity_point(self, ts: float, equity: float):
        self._append(self.equity_path, {"ts": ts, "equity": equity})

    def load_equity_curve(self, limit: int = 600) -> list:
        pts = []
        if os.path.exists(self.equity_path):
            with open(self.equity_path) as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        pts.append([d["ts"], d["equity"]])
                    except Exception:
                        pass
        return pts[-limit:]

    def load_state(self):
        if os.path.exists(self.state_path):
            try:
                with open(self.state_path) as f:
                    return json.load(f)
            except Exception:
                return None
        return None

    def save_state(self, state: dict):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, self.state_path)
