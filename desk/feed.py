"""Public market-data feed for Hyperliquid. READ-ONLY: the REST info endpoint
and the public websocket. No keys, no signing, no exchange endpoint.

Shapes verified against the official Hyperliquid API docs
(docs.hyperliquid.xyz, "For developers / API"):
  * POST https://api.hyperliquid.xyz/info {"type":"metaAndAssetCtxs"}
      -> [ {"universe":[{"name","szDecimals","maxLeverage",...}], ...},
           [ {"funding","openInterest","markPx","midPx","oraclePx",...} ] ]
      openInterest is in COIN units (x markPx = OI $). All numbers are strings.
  * POST /info {"type":"l2Book","coin":"BTC"}
      -> {"coin","time","levels":[[bids],[asks]]}, level = {"px","sz","n"},
         at most 20 levels per side.
  * POST /info {"type":"candleSnapshot","req":{"coin","interval","startTime","endTime"}}
      -> [{"t","T","s","i","o","c","h","l","v","n"}]
  * WS wss://api.hyperliquid.xyz/ws, subscribe:
      {"method":"subscribe","subscription":{"type":"trades","coin":"BTC"}}
      trades data: [{"coin","side"("A"=sell/"B"=buy),"px","sz","time"(ms),
                     "hash","tid","users"}]  -- note: NO liquidation flag.
      {"type":"l2Book","coin":...} -> data {"coin","time","levels"}
      {"type":"candle","coin":...,"interval":"1m"} -> data candle dict
      Send {"method":"ping"} periodically; server answers {"channel":"pong"}
      and drops silent connections (~60s).
"""
import asyncio
import json
import time
import urllib.request

INFO_URL = "https://api.hyperliquid.xyz/info"
WS_URL = "wss://api.hyperliquid.xyz/ws"


class RestClient:
    def __init__(self, url: str = INFO_URL, timeout: float = 60.0, retries: int = 3):
        self.url = url
        self.timeout = timeout
        self.retries = retries

    def post(self, payload: dict):
        last = None
        for attempt in range(self.retries):
            try:
                req = urllib.request.Request(
                    self.url, data=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode())
            except Exception as e:  # transient network slowness — retry
                last = e
                if attempt < self.retries - 1:
                    time.sleep(2 * (attempt + 1))
        raise last

    def meta_and_ctxs(self):
        return self.post({"type": "metaAndAssetCtxs"})

    def l2_book(self, coin: str):
        return self.post({"type": "l2Book", "coin": coin})

    def candles(self, coin: str, interval: str, start_ms: int, end_ms: int):
        return self.post({"type": "candleSnapshot",
                          "req": {"coin": coin, "interval": interval,
                                  "startTime": start_ms, "endTime": end_ms}})


class WsFeed:
    """One websocket connection, all subscriptions, reconnect with backoff."""

    def __init__(self, coins, candle_interval, on_trade, on_book, on_candle):
        self.coins = list(coins)
        self.interval = candle_interval
        self.on_trade = on_trade
        self.on_book = on_book
        self.on_candle = on_candle
        self.connected = False
        self.last_msg_ts = 0.0
        self.msg_counts = {}
        self.reconnects = 0

    async def run(self):
        import websockets
        backoff = 1.0
        while True:
            try:
                async with websockets.connect(WS_URL, ping_interval=None,
                                              max_size=2 ** 24) as ws:
                    self.connected = True
                    backoff = 1.0
                    subs = []
                    for c in self.coins:
                        subs.append({"type": "trades", "coin": c})
                        subs.append({"type": "l2Book", "coin": c})
                        subs.append({"type": "candle", "coin": c, "interval": self.interval})
                    for s in subs:
                        await ws.send(json.dumps({"method": "subscribe", "subscription": s}))
                    ping = asyncio.create_task(self._pinger(ws))
                    try:
                        async for raw in ws:
                            self.last_msg_ts = time.time()
                            self._dispatch(raw)
                    finally:
                        ping.cancel()
            except asyncio.CancelledError:
                self.connected = False
                raise
            except Exception:
                self.connected = False
                self.reconnects += 1
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)

    async def _pinger(self, ws):
        while True:
            await asyncio.sleep(25)
            await ws.send(json.dumps({"method": "ping"}))

    def _dispatch(self, raw):
        try:
            msg = json.loads(raw)
        except Exception:
            return
        ch = msg.get("channel")
        if not ch or ch in ("subscriptionResponse", "pong"):
            return
        self.msg_counts[ch] = self.msg_counts.get(ch, 0) + 1
        data = msg.get("data")
        try:
            if ch == "trades":
                for t in data:
                    self.on_trade(t)
            elif ch == "l2Book":
                self.on_book(data)
            elif ch == "candle":
                self.on_candle(data)
        except Exception:
            pass  # a malformed tick must never kill the feed loop
