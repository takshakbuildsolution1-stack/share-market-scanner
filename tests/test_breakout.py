from datetime import date

import numpy as np
import pandas as pd

from stock_scanner.breakout import BreakoutConfig, evaluate_breakout, BREAKOUT_CONDITIONS
from stock_scanner.indicators import adx, vwap
from stock_scanner.scanner import scan_breakout
from stock_scanner.dashboard import (
    breakout_rows, breakout_blockers, new_breakout_alerts, BREAKOUT_LABELS,
)

DAY = date(2026, 7, 2)


def _session(day, closes, volumes):
    idx = pd.date_range(f"{day} 09:15", periods=len(closes), freq="5min")
    closes = np.asarray(closes, dtype=float)
    return pd.DataFrame({
        "timestamp": idx.astype(str),
        "open": closes - 0.2, "high": closes + 0.5, "low": closes - 0.5,
        "close": closes, "volume": volumes,
    })


def _breakout_frame(spike=True):
    """Flat-ish previous day (high ~101.5), then a strong uptrend today with a
    big volume candle at the last bar."""
    prev = _session("2026-07-01", 100 + np.sin(np.arange(75)), [1000] * 75)
    vols = [1000] * 40
    if spike:
        vols[-1] = 5000
    today = _session("2026-07-02", np.linspace(100, 110, 40), vols)
    return pd.concat([prev, today], ignore_index=True)


def test_adx_high_in_strong_trend():
    s = pd.Series(np.linspace(100, 150, 100))
    a = adx(s + 0.5, s - 0.5, s)
    assert a.iloc[-1] > 25


def test_vwap_resets_each_day():
    idx = pd.DatetimeIndex(["2026-07-01 09:15", "2026-07-01 09:20",
                            "2026-07-02 09:15"])
    h = pd.Series([10.0, 20.0, 30.0], index=idx)
    v = pd.Series([1.0, 1.0, 1.0], index=idx)
    out = vwap(h, h, h, v)
    assert list(out) == [10.0, 15.0, 30.0]


def test_breakout_all_conditions_pass_on_spike_candle():
    r = evaluate_breakout("TCS", _breakout_frame(), DAY)
    assert r.matched
    assert r.signal_on_latest
    assert r.signals[-1] == pd.Timestamp("2026-07-02 12:30")
    assert all(r.condition_states[k] for k in BREAKOUT_CONDITIONS)
    assert r.pdh == 100 + np.sin(np.arange(75)).max() + 0.5
    assert r.volume_ratio >= 1.5


def test_breakout_needs_volume_spike():
    r = evaluate_breakout("TCS", _breakout_frame(spike=False), DAY)
    assert not r.matched
    assert r.condition_states["volume"] is False
    assert r.condition_states["pdh"] is True


def test_breakout_respects_adx_level():
    r = evaluate_breakout("TCS", _breakout_frame(), DAY,
                          BreakoutConfig(adx_level=99))
    assert not r.matched
    assert r.condition_states["adx"] is False


def test_first_candle_never_breaks_its_own_high():
    r = evaluate_breakout("TCS", _breakout_frame(), DAY)
    assert r.condition_hits["first_candle"] < r.day_candles


def test_no_previous_day_returns_none():
    only_today = _session("2026-07-02", np.linspace(100, 110, 40), [1000] * 40)
    assert evaluate_breakout("TCS", only_today, DAY) is None


def test_no_candles_on_day_returns_none():
    assert evaluate_breakout("TCS", _breakout_frame(), date(2026, 7, 3)) is None


class Resolver:
    def resolve(self, symbol, exchange="NSE"):
        return None if symbol == "BADSYM" else "TOKEN_" + symbol


def test_scan_breakout_collects_results_and_stats():
    frame = _breakout_frame()
    calls = []

    def fetcher(smart, token, exchange, interval, lookback_days=10, *,
                from_dt=None, to_dt=None):
        calls.append((token, interval, from_dt, to_dt))
        return frame

    stats = {}
    results = scan_breakout(["TCS", "BADSYM"], smart=object(),
                            resolver=Resolver(), day=DAY, fetcher=fetcher,
                            sleep=lambda s: None, stats=stats)
    assert [r.symbol for r in results] == ["TCS"]
    assert stats == {"scanned": 2, "matched": 1, "skipped": 1, "errored": 0}
    assert calls[0][1] == "FIVE_MINUTE"
    assert calls[0][2].date() < DAY and calls[0][3].date() == DAY


def test_dashboard_rows_and_alerts():
    hit = evaluate_breakout("TCS", _breakout_frame(), DAY)
    miss = evaluate_breakout("INFY", _breakout_frame(spike=False), DAY)
    rows = breakout_rows([hit, miss])
    assert rows[0]["Signal"] == "✅" and rows[0]["Live now"] == "🔔"
    assert rows[1][BREAKOUT_LABELS["volume"]] == "❌"
    assert breakout_blockers([hit, miss])[0]["Condition"] == BREAKOUT_LABELS["volume"]

    seen = set()
    first = new_breakout_alerts([hit, miss], seen)
    assert {sym for sym, _, _ in first} == {"TCS"}
    assert new_breakout_alerts([hit, miss], seen) == []  # alerts only once
