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


# ---------------------------------------------------------------------------
# Task 4: scan_range tests
# ---------------------------------------------------------------------------
from datetime import datetime
from zoneinfo import ZoneInfo
from stock_scanner.scanner import scan_range
from stock_scanner.strategy import ConditionConfig

_IST = ZoneInfo("Asia/Kolkata")


def _ts_good_frame(n=60):
    idx = pd.date_range("2026-07-01 09:15", periods=n, freq="5min")
    closes = [float(i) for i in range(1, n + 1)]
    return pd.DataFrame({
        "timestamp": idx.astype(str), "close": closes,
        "open": closes, "high": closes, "low": closes, "volume": [1] * n,
    })


def make_range_fetcher(frame):
    calls = []

    def fetcher(smart, token, exchange, interval, lookback_days=10, *, from_dt=None, to_dt=None):
        calls.append((token, interval, from_dt, to_dt))
        return frame

    fetcher.calls = calls
    return fetcher


def _window():
    return (datetime(2026, 7, 1, tzinfo=_IST), datetime(2026, 7, 8, tzinfo=_IST))


def test_scan_range_skips_unresolved_symbol():
    frm, to = _window()
    results = scan_range(["BADSYM"], smart=object(), resolver=Resolver(),
                         from_dt=frm, to_dt=to, config=ConditionConfig(),
                         fetcher=make_range_fetcher(_ts_good_frame()),
                         sleep=lambda s: None)
    assert results == []


def test_scan_range_reports_progress_for_every_symbol():
    seen = []
    scan_range(["TCS", "INFY"], smart=object(), resolver=Resolver(),
               from_dt=_window()[0], to_dt=_window()[1], config=ConditionConfig(),
               fetcher=make_range_fetcher(_ts_good_frame()),
               progress_cb=lambda i, total: seen.append((i, total)),
               sleep=lambda s: None)
    assert seen == [(1, 2), (2, 2)]


def test_scan_range_survives_fetch_exception():
    def boom(*a, **k):
        raise RuntimeError("api down")
    results = scan_range(["TCS"], smart=object(), resolver=Resolver(),
                         from_dt=_window()[0], to_dt=_window()[1],
                         config=ConditionConfig(), fetcher=boom, sleep=lambda s: None)
    assert results == []


def test_scan_range_fetches_with_warmup_before_from_dt():
    fetcher = make_range_fetcher(_ts_good_frame())
    frm, to = _window()
    scan_range(["TCS"], smart=object(), resolver=Resolver(),
               from_dt=frm, to_dt=to, config=ConditionConfig(),
               fetcher=fetcher, sleep=lambda s: None)
    fetched_from = fetcher.calls[0][2]
    assert fetched_from < frm


def test_scan_range_populates_stats():
    stats = {}
    frm, to = _window()
    scan_range(["TCS", "BADSYM"], smart=object(), resolver=Resolver(),
               from_dt=frm, to_dt=to, config=ConditionConfig(),
               fetcher=make_range_fetcher(_ts_good_frame()),
               sleep=lambda s: None, stats=stats)
    assert stats["scanned"] == 2
    assert stats["skipped"] == 1  # BADSYM had no token
    assert stats["errored"] == 0


# ---------------------------------------------------------------------------
# Reporting non-matching symbols so the UI can explain the rejection
# ---------------------------------------------------------------------------
def _ts_falling_frame(n=60):
    """Steadily falling closes: price stays below EMA, so nothing matches."""
    idx = pd.date_range("2026-07-01 09:15", periods=n, freq="5min")
    closes = [float(n - i) for i in range(n)]
    return pd.DataFrame({
        "timestamp": idx.astype(str), "close": closes,
        "open": closes, "high": closes, "low": closes, "volume": [1] * n,
    })


def test_scan_range_omits_non_matching_by_default():
    frm, to = _window()
    results = scan_range(["TCS"], smart=object(), resolver=Resolver(),
                         from_dt=frm, to_dt=to, config=ConditionConfig(),
                         fetcher=make_range_fetcher(_ts_falling_frame()),
                         sleep=lambda s: None)
    assert results == []


def test_scan_range_can_return_non_matching_with_condition_detail():
    frm, to = _window()
    stats = {}
    results = scan_range(["TCS"], smart=object(), resolver=Resolver(),
                         from_dt=frm, to_dt=to, config=ConditionConfig(),
                         fetcher=make_range_fetcher(_ts_falling_frame()),
                         sleep=lambda s: None, stats=stats,
                         include_non_matching=True)
    assert len(results) == 1
    miss = results[0]
    assert miss.symbol == "TCS" and miss.matched is False
    assert miss.condition_states["5m_price"] is False  # the reason it failed
    # A non-match must never be counted as a match in the summary line.
    assert stats["matched"] == 0
