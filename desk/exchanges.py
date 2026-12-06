"""Exchange adapters (gap #9): one interface, normalized to the shapes
the desk already consumes (the Hyperliquid REST shapes documented in
desk/feed.py), so the model/backtest layers never see exchange quirks.

  * HyperliquidAdapter — the production adapter; delegates to the
    verified RestClient in desk/feed.py. The LIVE websocket desk runs
    on Hyperliquid, full stop.
  * OKXAdapter — public REST for OKX USDT perpetual swaps: instruments,
    tickers, open interest, funding, candles, books. Verified live from
    the build machine on 2026-12-06 (real ticker/candle/OI responses).
    REST-only: universe/context data and backtest candles. There is no
    OKX websocket desk here, and the cluster model remains calibrated
    to Hyperliquid's data — treat OKX numbers as a second data source,
    not a second live desk.

Select with config "exchange": {"name": "hyperliquid" | "okx"} — the
setting drives the backtest/data tooling; the live engine logs a
warning and stays on Hyperliquid if another name is configured.
"""
import json
import urllib.parse
import urllib.request

from .feed import INFO_URL, RestClient

OKX_BASE = "https://www.okx.com"
OKX_BAR = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H"}


class ExchangeAdapter:
    name = "base"

    def meta_and_ctxs(self, coins=None):
        """-> (meta, ctxs) in Hyperliquid shapes:
        meta = {"universe": [{"name": ...}, ...]}
        ctxs = [{"openInterest": coin-units str, "markPx": str,
                 "funding": str}, ...] aligned with meta["universe"]."""
        raise NotImplementedError

    def candles(self, coin: str, interval: str, start_ms: int, end_ms: int) -> list:
        """-> [{"t","o","h","l","c","v","s"}...] ascending, v in coin units."""
        raise NotImplementedError

    def l2_book(self, coin: str) -> dict:
        """-> {"coin": ..., "levels": [[bids], [asks]]} of {"px","sz","n"}."""
        raise NotImplementedError


class HyperliquidAdapter(ExchangeAdapter):
    name = "hyperliquid"

    def __init__(self, rest: RestClient = None):
        self.rest = rest or RestClient(INFO_URL)

    def meta_and_ctxs(self, coins=None):
        return self.rest.meta_and_ctxs()

    def candles(self, coin, interval, start_ms, end_ms):
        return self.rest.candles(coin, interval, start_ms, end_ms)

    def l2_book(self, coin):
        return self.rest.l2_book(coin)


def _okx_default_get(path: str, params: dict, timeout: float = 30.0) -> dict:
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{OKX_BASE}{path}?{qs}",
                                 headers={"User-Agent": "cascadefade/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


class OKXAdapter(ExchangeAdapter):
    """OKX public REST (no account, no keys). `get` is injectable for
    tests: get(path, params) -> parsed JSON dict."""
    name = "okx"

    def __init__(self, get=None):
        self.get = get or _okx_default_get

    @staticmethod
    def inst_id(coin: str) -> str:
        return f"{coin.upper()}-USDT-SWAP"

    def _data(self, path, params):
        resp = self.get(path, params)
        if str(resp.get("code")) != "0":
            raise RuntimeError(f"OKX {path}: {resp.get('msg') or resp.get('code')}")
        return resp.get("data", [])

    def meta_and_ctxs(self, coins=None):
        # Universe = USDT swaps present in BOTH bulk feeds (tickers and
        # open interest). The /market/instruments endpoint 404s from
        # some egress regions, so it is deliberately not used; an
        # instrument with live quotes AND open interest is a live
        # market for this desk's purposes.
        tickers = {t["instId"]: t for t in
                   self._data("/api/v5/market/tickers", {"instType": "SWAP"})}
        ois = {o["instId"]: o for o in
               self._data("/api/v5/public/open-interest", {"instType": "SWAP"})}
        universe, ctxs = [], []
        wanted = {self.inst_id(c) for c in coins} if coins else None
        for inst_id in sorted(tickers):
            if not inst_id.endswith("-USDT-SWAP"):
                continue
            if wanted and inst_id not in wanted:
                continue
            t, o = tickers.get(inst_id), ois.get(inst_id)
            if not t or not o:
                continue
            funding = "0"
            if wanted:  # per-coin endpoint — only fetched for a named subset
                try:
                    fr = self._data("/api/v5/public/funding-rate",
                                    {"instId": inst_id})
                    if fr:
                        funding = fr[0].get("fundingRate", "0")
                except Exception:
                    pass
            universe.append({"name": inst_id.split("-")[0]})
            ctxs.append({"openInterest": o.get("oiCcy", "0"),
                         "markPx": t.get("last", "0"),
                         "funding": funding})
        return {"universe": universe}, ctxs

    def candles(self, coin, interval, start_ms, end_ms):
        rows = self._data("/api/v5/market/candles",
                          {"instId": self.inst_id(coin),
                           "bar": OKX_BAR.get(interval, "1m"),
                           "after": str(end_ms + 1), "limit": "300"})
        out = []
        for r in rows:  # OKX returns newest first; v = index 6 (coin units)
            t = int(r[0])
            if t < start_ms or t > end_ms:
                continue
            out.append({"t": t, "o": r[1], "h": r[2], "l": r[3], "c": r[4],
                        "v": r[6], "s": coin})
        out.sort(key=lambda c: c["t"])
        return out

    def l2_book(self, coin):
        data = self._data("/api/v5/market/books",
                          {"instId": self.inst_id(coin), "sz": "20"})
        book = data[0] if data else {"bids": [], "asks": []}

        def lvl(row):
            return {"px": row[0], "sz": row[1],
                    "n": int(row[3]) if len(row) > 3 else 0}
        return {"coin": coin,
                "levels": [[lvl(r) for r in book.get("bids", [])],
                           [lvl(r) for r in book.get("asks", [])]]}


ADAPTERS = {"hyperliquid": HyperliquidAdapter, "okx": OKXAdapter}


def available() -> list:
    return sorted(ADAPTERS)


def get_adapter(name: str = "hyperliquid", **kwargs) -> ExchangeAdapter:
    cls = ADAPTERS.get((name or "hyperliquid").lower())
    if cls is None:
        raise ValueError(f"unknown exchange adapter {name!r}; available: {available()}")
    return cls(**kwargs)
