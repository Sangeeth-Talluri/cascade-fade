"""Gap #9: exchange adapters — normalization from recorded payloads.

The OKX payloads below are trimmed copies of REAL responses captured
from the public API on 2026-12-06 (BTC-USDT-SWAP); the suite itself
never touches the network.
"""
import unittest

from desk.exchanges import OKXAdapter, available, get_adapter

TICKERS = {"code": "0", "data": [
    {"instId": "BTC-USDT-SWAP", "last": "91000.5"},
    {"instId": "ETH-USDT-SWAP", "last": "3100.2"},
    {"instId": "BTC-USD-SWAP", "last": "91000.0"},     # coin-margined: excluded
    {"instId": "DOGE-USDT-SWAP", "last": "0.31"},     # no OI entry: excluded
]}
OIS = {"code": "0", "data": [
    {"instId": "BTC-USDT-SWAP", "oi": "3071916.07", "oiCcy": "30719.1607"},
    {"instId": "ETH-USDT-SWAP", "oi": "900000", "oiCcy": "90000.0"},
]}
FUNDING = {"code": "0", "data": [{"instId": "BTC-USDT-SWAP",
                                  "fundingRate": "0.00003252"}]}
# newest first, [ts, o, h, l, c, vol_contracts, vol_ccy, vol_quote, confirm]
CANDLES = {"code": "0", "data": [
    ["1730000060000", "91010", "91060", "90980", "91050", "120", "1.2", "109230", "1"],
    ["1730000000000", "90950", "91020", "90900", "91005", "240", "2.4", "218412", "1"],
]}
BOOKS = {"code": "0", "data": [{
    "bids": [["90990.0", "1.5", "0", "3"], ["90980.0", "2.0", "0", "1"]],
    "asks": [["91010.0", "1.1", "0", "2"]],
}]}


def fake_get(path, params):
    return {"/api/v5/market/tickers": TICKERS,
            "/api/v5/public/open-interest": OIS,
            "/api/v5/public/funding-rate": FUNDING,
            "/api/v5/market/candles": CANDLES,
            "/api/v5/market/books": BOOKS}[path]


class TestOKXAdapter(unittest.TestCase):
    def setUp(self):
        self.a = OKXAdapter(get=fake_get)

    def test_meta_and_ctxs_normalized(self):
        meta, ctxs = self.a.meta_and_ctxs()
        names = [u["name"] for u in meta["universe"]]
        self.assertEqual(names, ["BTC", "ETH"])   # USD-margined + no-OI out
        btc = ctxs[0]
        self.assertEqual(btc["markPx"], "91000.5")
        self.assertEqual(btc["openInterest"], "30719.1607")  # coin units (oiCcy)

    def test_funding_fetched_for_named_subset(self):
        meta, ctxs = self.a.meta_and_ctxs(["BTC"])
        self.assertEqual([u["name"] for u in meta["universe"]], ["BTC"])
        self.assertEqual(ctxs[0]["funding"], "0.00003252")

    def test_candles_ascending_and_coin_volume(self):
        rows = self.a.candles("BTC", "1m", 1730000000000, 1730000120000)
        self.assertEqual([r["t"] for r in rows],
                         [1730000000000, 1730000060000])
        self.assertEqual(rows[0]["v"], "2.4")      # vol_ccy, not contracts
        self.assertEqual(rows[0]["c"], "91005")

    def test_book_normalized_bids_first(self):
        book = self.a.l2_book("BTC")
        bids, asks = book["levels"]
        self.assertEqual(bids[0], {"px": "90990.0", "sz": "1.5", "n": 3})
        self.assertEqual(asks[0]["px"], "91010.0")

    def test_api_error_raises(self):
        a = OKXAdapter(get=lambda p, q: {"code": "50011", "msg": "rate limit"})
        with self.assertRaises(RuntimeError):
            a.candles("BTC", "1m", 0, 1)


class TestRegistry(unittest.TestCase):
    def test_available(self):
        self.assertEqual(available(), ["hyperliquid", "okx"])

    def test_unknown_raises(self):
        with self.assertRaises(ValueError):
            get_adapter("nope")

    def test_hyperliquid_adapter_delegates(self):
        class FakeRest:
            def meta_and_ctxs(self):
                return {"universe": []}, []
        a = get_adapter("hyperliquid", rest=FakeRest())
        self.assertEqual(a.meta_and_ctxs(), ({"universe": []}, []))


if __name__ == "__main__":
    unittest.main()
