from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
from stock_scanner.data import fetch_candles

_IST = ZoneInfo("Asia/Kolkata")


class FakeSmart:
    def __init__(self, payload):
        self.payload = payload
        self.last_params = None

    def getCandleData(self, params):
        self.last_params = params
        return self.payload


def test_fetch_candles_parses_rows():
    payload = {"status": True, "data": [
        ["2026-07-29T09:15:00+05:30", 100, 105, 99, 104, 1200],
        ["2026-07-29T09:20:00+05:30", 104, 106, 103, 105, 900],
    ]}
    smart = FakeSmart(payload)
    df = fetch_candles(smart, token="2885", exchange="NSE",
                       interval="FIVE_MINUTE", lookback_days=5)
    assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert len(df) == 2
    assert df["close"].iloc[-1] == 105
    assert smart.last_params["symboltoken"] == "2885"
    assert smart.last_params["interval"] == "FIVE_MINUTE"


def test_fetch_candles_empty_returns_empty_df():
    smart = FakeSmart({"status": True, "data": []})
    df = fetch_candles(smart, token="1", exchange="NSE",
                       interval="ONE_HOUR", lookback_days=5)
    assert df.empty


def test_fetch_candles_uses_explicit_window():
    smart = FakeSmart({"status": True, "data": []})
    frm = datetime(2026, 7, 1, 9, 15, tzinfo=_IST)
    to = datetime(2026, 7, 8, 15, 30, tzinfo=_IST)
    fetch_candles(smart, token="1", exchange="NSE",
                  interval="FIVE_MINUTE", from_dt=frm, to_dt=to)
    assert smart.last_params["fromdate"] == "2026-07-01 09:15"
    assert smart.last_params["todate"] == "2026-07-08 15:30"


def test_fetch_candles_falls_back_to_lookback_when_no_window():
    smart = FakeSmart({"status": True, "data": []})
    fetch_candles(smart, token="1", exchange="NSE",
                  interval="ONE_HOUR", lookback_days=5)
    assert smart.last_params["fromdate"]
    assert smart.last_params["todate"]


from stock_scanner.data import make_cached_fetcher


def test_cached_fetcher_fetches_once_per_key():
    calls = []

    def base(smart, token, exchange, interval, lookback_days=10, *, from_dt=None, to_dt=None):
        calls.append((token, interval, from_dt, to_dt))
        return pd.DataFrame({"close": [1.0]})

    cache = {}
    fetcher = make_cached_fetcher(cache, base_fetcher=base)
    frm = datetime(2026, 7, 1, tzinfo=_IST)
    to = datetime(2026, 7, 8, tzinfo=_IST)

    fetcher(object(), "TOK", "NSE", "FIVE_MINUTE", from_dt=frm, to_dt=to)
    fetcher(object(), "TOK", "NSE", "FIVE_MINUTE", from_dt=frm, to_dt=to)  # same key
    fetcher(object(), "TOK", "NSE", "ONE_HOUR", from_dt=frm, to_dt=to)     # new key

    assert len(calls) == 2  # second identical call served from cache
