import pandas as pd
from stock_scanner.data import fetch_candles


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
