import pandas as pd
from stock_scanner.scanner import scan


def _good_frame(last_close):
    # 60 rows so EMA50 is valid; rising to keep price above EMA.
    closes = [float(i) for i in range(1, 61)]
    closes[-1] = last_close
    return pd.DataFrame({"close": closes,
                         "open": closes, "high": closes,
                         "low": closes, "volume": [1] * 60})


class Resolver:
    def resolve(self, symbol, exchange="NSE"):
        return None if symbol == "BADSYM" else "TOKEN_" + symbol


def make_fetcher(frame):
    calls = []

    def fetcher(smart, token, exchange, interval, lookback_days):
        calls.append((token, interval))
        return frame

    fetcher.calls = calls
    return fetcher


def test_scan_skips_unresolved_symbol():
    fetcher = make_fetcher(_good_frame(100))
    results = scan(["BADSYM"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert results == []


def test_scan_skips_symbol_with_too_few_candles():
    short = pd.DataFrame({"close": [1.0, 2.0]})
    fetcher = make_fetcher(short)
    results = scan(["TCS"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert results == []


def test_scan_returns_result_per_valid_symbol():
    fetcher = make_fetcher(_good_frame(100))
    results = scan(["TCS", "INFY"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert {r.symbol for r in results} == {"TCS", "INFY"}
    # two timeframes fetched per symbol
    assert len(fetcher.calls) == 4


def test_scan_survives_fetch_exception():
    def boom(*a, **k):
        raise RuntimeError("api down")
    results = scan(["TCS"], smart=object(), resolver=Resolver(),
                   fetcher=boom, sleep=lambda s: None)
    assert results == []
