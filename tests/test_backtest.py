"""Backtest: a scripted crash in synthetic candles must produce a gated
fade and a coherent report; a flat series must produce no trades."""
import unittest

from desk.backtest import run_backtest
from desk.config import load_config

CFG = load_config()
T0 = 1_730_000_000_000  # ms


def candle(i, o, h, l, c, v):
    return {"t": T0 + i * 60_000, "o": o, "h": h, "l": l, "c": c, "v": v}


def crash_series():
    rows = []
    # 20 calm candles at 150, small volume
    for i in range(20):
        rows.append(candle(i, 150, 150.6, 149.4, 150, 2_000))
    # 6 crash candles: 150 -> 137.5, huge volume (prints burn the clusters)
    px = 150.0
    for j in range(6):
        nxt = px - 2.1
        rows.append(candle(20 + j, px, px + 0.3, nxt - 0.4, nxt, 500_000))
        px = nxt
    # 8 flat candles at the lows, tiny volume (rate decays, gate can pass)
    for j in range(8):
        rows.append(candle(26 + j, px, px + 0.3, px - 0.3, px, 300))
    # 10 recovery candles back up through the take-profit zone
    for j in range(10):
        nxt = px + 0.8
        rows.append(candle(34 + j, px, nxt + 0.2, px - 0.2, nxt, 5_000))
        px = nxt
    return rows


class TestBacktest(unittest.TestCase):
    def test_crash_produces_gated_fade_and_report(self):
        r = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6,
                         depth_usd=6e6, interval="1m")
        res = r["results"]
        self.assertEqual(r["candles"], 44)
        self.assertGreaterEqual(res["cascades_seen"], 1)
        self.assertGreaterEqual(res["fades"], 1)
        self.assertGreaterEqual(res["trades"], 1)
        self.assertAlmostEqual(res["final_equity"],
                               res["start_equity"] + res["gross_pnl"], places=6)
        self.assertEqual(len(r["trades_list"]), res["trades"])
        self.assertIn("MODEL-ON-MODEL", r["disclaimer"])
        self.assertEqual(r["assumptions"]["oi_usd_constant"], 240e6)

    def test_flat_series_no_trades(self):
        rows = [candle(i, 100, 100.2, 99.8, 100, 1_000) for i in range(30)]
        r = run_backtest(CFG, "SOL", rows, oi_usd=100e6, depth_usd=6e6)
        self.assertEqual(r["results"]["trades"], 0)
        self.assertEqual(r["results"]["fades"], 0)
        self.assertAlmostEqual(r["results"]["final_equity"], 250.0)

    def test_list_shaped_candles_accepted(self):
        rows = [[T0 + i * 60_000, 100, 100.2, 99.8, 100, 1_000] for i in range(5)]
        r = run_backtest(CFG, "SOL", rows, oi_usd=100e6, depth_usd=6e6)
        self.assertEqual(r["candles"], 5)


if __name__ == "__main__":
    unittest.main()
