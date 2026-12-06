"""Gap #6: backtest fill model — latency, queue position, slippage, fees."""
import unittest

from desk.backtest import run_backtest
from desk.broker import PaperBroker
from desk.config import load_config

CFG = load_config()
T0 = 1_730_000_000_000


def candle(i, o, h, l, c, v):
    return {"t": T0 + i * 60_000, "o": o, "h": h, "l": l, "c": c, "v": v}


def crash_series():
    rows = []
    for i in range(20):
        rows.append(candle(i, 150, 150.6, 149.4, 150, 2_000))
    px = 150.0
    for j in range(6):
        nxt = px - 2.1
        rows.append(candle(20 + j, px, px + 0.3, nxt - 0.4, nxt, 500_000))
        px = nxt
    for j in range(8):
        rows.append(candle(26 + j, px, px + 0.3, px - 0.3, px, 300))
    for j in range(10):
        nxt = px + 0.8
        rows.append(candle(34 + j, px, nxt + 0.2, px - 0.2, nxt, 5_000))
        px = nxt
    return rows


class TestBrokerFillCosts(unittest.TestCase):
    def test_slippage_worsens_entry_and_exit(self):
        b = PaperBroker(CFG, None, slippage_bps=100.0, fee_bps=0.0)
        pos = b.open_position("SOL", 1, 100.0, 5.0, 90.0, 130.0)
        self.assertAlmostEqual(pos["entry"], 101.0)       # long pays up 1%
        self.assertAlmostEqual(pos["quoted_entry"], 100.0)
        trade = b._close(pos, 110.0, "take_profit", 0)
        self.assertAlmostEqual(trade["exit"], 108.9)      # long sells down 1%
        self.assertLess(trade["pnl"], (110.0 - 100.0) / 100.0 * pos["notional"])

    def test_fees_reduce_pnl(self):
        b = PaperBroker(CFG, None, slippage_bps=0.0, fee_bps=50.0)
        pos = b.open_position("SOL", 1, 100.0, 5.0, 90.0, 130.0)
        trade = b._close(pos, 110.0, "take_profit", 0)
        self.assertAlmostEqual(trade["fees"], 0.005 * pos["notional"] * 2)
        gross = (110.0 - 100.0) / 100.0 * pos["notional"]
        self.assertAlmostEqual(trade["pnl"], gross - trade["fees"])

    def test_zero_model_is_identity(self):
        b = PaperBroker(CFG, None)
        pos = b.open_position("SOL", 1, 100.0, 5.0, 90.0, 130.0)
        self.assertEqual(pos["entry"], 100.0)
        trade = b._close(pos, 110.0, "take_profit", 0)
        self.assertEqual(trade["fees"], 0.0)
        self.assertEqual(trade["exit"], 110.0)


class TestBacktestFillModel(unittest.TestCase):
    def test_defaults_reproduce_legacy(self):
        r = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6)
        self.assertGreaterEqual(r["results"]["trades"], 1)
        self.assertEqual(r["results"]["fills_missed"], 0)
        self.assertEqual(r["assumptions"]["fill_model"]["slippage_bps"], 0.0)

    def test_slippage_and_fees_wired_through_backtest(self):
        base = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6)
        costly = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6,
                              depth_usd=6e6,
                              fill_model={"slippage_bps": 25.0, "fee_bps": 10.0})
        self.assertTrue(costly["trades_list"])
        # every costly trade paid fees and was filled off the quoted price;
        # the base run paid none
        self.assertTrue(all(t["fees"] > 0 for t in costly["trades_list"]))
        self.assertTrue(all(t["fees"] == 0 for t in base["trades_list"]))
        self.assertNotAlmostEqual(costly["results"]["gross_pnl"],
                                  base["results"]["gross_pnl"])

    def test_huge_queue_means_missed_fills(self):
        r = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6,
                         fill_model={"queue_ahead_usd": 1e12})
        self.assertGreaterEqual(r["results"]["fills_missed"], 1)
        self.assertEqual(r["results"]["trades"], 0)
        self.assertAlmostEqual(r["results"]["final_equity"], 250.0)

    def test_latency_reprices_entries(self):
        base = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6)
        slow = run_backtest(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6,
                            fill_model={"latency_ms": 60_000.0})
        self.assertGreaterEqual(slow["results"]["fills_filled"], 1)
        base_entries = [t["entry"] for t in base["trades_list"]]
        slow_entries = [t["entry"] for t in slow["trades_list"]]
        self.assertTrue(slow_entries)
        self.assertNotEqual(base_entries[:len(slow_entries)], slow_entries)


if __name__ == "__main__":
    unittest.main()
