import numpy as np
import pandas as pd
import pytest
from stock_scanner import strategy
from stock_scanner.strategy import evaluate, ScanResult
from stock_scanner.indicators import ema, rsi, macd, crossed_above


def _frame(n=60):
    return pd.DataFrame({"close": [100.0] * n})


def _patch_all_pass(monkeypatch):
    # ema below price(100), rsi 1h >=50, macd>signal, 5m rsi crossover true
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series([50.0] * len(c)))
    monkeypatch.setattr(strategy, "rsi", lambda c, period=14: pd.Series([60.0] * len(c)))
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": [1.0] * len(c),
                                     "signal": [0.0] * len(c),
                                     "hist": [1.0] * len(c)}),
    )
    monkeypatch.setattr(strategy, "crossed_above", lambda s, level: True)


def test_all_conditions_pass_returns_match(monkeypatch):
    _patch_all_pass(monkeypatch)
    result = evaluate("TCS", _frame(), _frame())
    assert isinstance(result, ScanResult)
    assert result.matched is True
    assert result.symbol == "TCS"


def test_5m_rsi_no_crossover_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "crossed_above", lambda s, level: False)
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_1h_rsi_below_50_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "rsi", lambda c, period=14: pd.Series([40.0] * len(c)))
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_price_below_ema_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series([150.0] * len(c)))
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_macd_below_signal_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": [0.0] * len(c),
                                     "signal": [1.0] * len(c),
                                     "hist": [-1.0] * len(c)}),
    )
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_empty_frame_raises():
    with pytest.raises(ValueError):
        evaluate("TCS", pd.DataFrame({"close": []}), _frame())


def test_reasons_match_real_indicators_end_to_end():
    # End-to-end wiring check with REAL indicators (no monkeypatching):
    # catches timeframe misrouting or macd/signal column swaps that the
    # monkeypatched unit tests cannot. Deterministic via a fixed seed.
    rng = np.random.default_rng(42)
    closes5 = pd.Series(100 + np.cumsum(rng.normal(0, 1, 200)))
    closes1 = pd.Series(100 + np.cumsum(rng.normal(0, 1, 200)))
    df5 = pd.DataFrame({"close": closes5})
    df1 = pd.DataFrame({"close": closes1})

    res = evaluate("X", df5, df1)
    m5, m1 = macd(closes5), macd(closes1)

    assert res.reasons["5m_price_above_ema50"] == bool(closes5.iloc[-1] > ema(closes5, 50).iloc[-1])
    assert res.reasons["5m_rsi_crossed_50"] == crossed_above(rsi(closes5), 50)
    assert res.reasons["5m_macd_above_signal"] == bool(m5["macd"].iloc[-1] > m5["signal"].iloc[-1])
    assert res.reasons["1h_price_above_ema50"] == bool(closes1.iloc[-1] > ema(closes1, 50).iloc[-1])
    assert res.reasons["1h_rsi_ge_50"] == bool(rsi(closes1).iloc[-1] >= 50)
    assert res.reasons["1h_macd_above_signal"] == bool(m1["macd"].iloc[-1] > m1["signal"].iloc[-1])
    assert res.matched == all(res.reasons.values())


# ---------------------------------------------------------------------------
# Task 3: ConditionConfig + evaluate_series
# ---------------------------------------------------------------------------
from stock_scanner.strategy import (
    ConditionConfig, RangeMatch, evaluate_series, ALL_CONDITIONS,
)


def _ts_frame(n, close, start="2026-07-01 09:15", freq="5min"):
    idx = pd.date_range(start, periods=n, freq=freq)
    return pd.DataFrame({
        "timestamp": idx.astype(str),
        "close": [float(close)] * n,
        "open": [float(close)] * n, "high": [float(close)] * n,
        "low": [float(close)] * n, "volume": [1] * n,
    })


# A realistic 1h frame that starts well before the 5m frame and spans it, so
# the shifted+ffilled 1h conditions have a fully-closed prior bar to align to.
def _ts_1h_frame():
    return _ts_frame(30, 100, start="2026-07-01 07:00", freq="1h")


def _patch_series_all_pass(monkeypatch):
    # Index-preserving mocks so the datetime alignment in evaluate_series works.
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series(50.0, index=c.index))
    # 5m series (len 60) gets a 40->60 RSI cross so "crossed above 50" fires at
    # row 1. The 1h series (any other length) stays at 60 so, once shifted to the
    # previous closed bar, "1h RSI >= 50" still holds at that same 5m candle.
    monkeypatch.setattr(
        strategy, "rsi",
        lambda c, period=14: (pd.Series([40.0] + [60.0] * (len(c) - 1), index=c.index)
                              if len(c) == 60 else pd.Series(60.0, index=c.index)))
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": 1.0, "signal": 0.0, "hist": 1.0},
                                    index=c.index))


def test_evaluate_series_returns_none_on_empty():
    cfg = ConditionConfig()
    assert evaluate_series("TCS", pd.DataFrame({"timestamp": [], "close": []}),
                           _ts_frame(60, 100), cfg) is None


def test_evaluate_series_flags_matching_candles(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig()
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), cfg)
    assert isinstance(m, RangeMatch)
    assert m.symbol == "TCS"
    assert m.enabled_count == 6
    assert m.hit_count >= 1
    assert m.conditions_passed == 6
    assert m.first <= m.last


def test_evaluate_series_respects_min_conditions(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    # Break both price conditions (ema above close) so only 4 of 6 pass:
    # 5m_price=False, 1h_price=False; 5m_rsi/5m_macd/1h_rsi/1h_macd all True.
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series(150.0, index=c.index))
    strict = ConditionConfig()                       # needs all 6
    lenient = ConditionConfig(min_conditions=4)      # 4 of 6 is enough
    assert evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), strict) is None
    assert evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), lenient) is not None


def test_evaluate_series_disabled_condition_not_counted(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig(enabled=frozenset(ALL_CONDITIONS) - {"5m_macd"})
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), cfg)
    assert m.enabled_count == 5


def test_evaluate_series_report_from_filters_earlier_hits(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig()
    frame = _ts_frame(60, 100)
    cutoff = pd.to_datetime(frame["timestamp"]).iloc[50]
    m = evaluate_series("TCS", frame, frame, cfg, report_from=cutoff)
    assert m is None or m.first >= cutoff


# ---------------------------------------------------------------------------
# Per-condition reporting (which conditions matched, which did not)
# ---------------------------------------------------------------------------
from stock_scanner.strategy import live_condition_states


def test_live_condition_states_maps_reason_keys_to_canonical_names():
    res = ScanResult("TCS", False, 100, 101, 55, 60, {
        "5m_price_above_ema50": True, "5m_rsi_crossed_50": False,
        "5m_macd_above_signal": True, "1h_price_above_ema50": True,
        "1h_rsi_ge_50": False, "1h_macd_above_signal": True,
    })
    states = live_condition_states(res)
    assert set(states) == set(ALL_CONDITIONS)
    assert states["5m_price"] is True
    assert states["5m_rsi"] is False
    assert states["1h_rsi"] is False


def test_evaluate_series_reports_every_condition_state(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), ConditionConfig())
    # Every condition is reported, not just the ones that decided the match.
    assert set(m.condition_states) == set(ALL_CONDITIONS)
    assert all(m.condition_states.values())
    assert set(m.condition_hits) == set(ALL_CONDITIONS)
    assert m.window_candles == 60
    assert m.condition_hits["5m_price"] == 60  # held on every candle
    assert m.condition_hits["5m_rsi"] == 1     # the crossover fires once
    assert m.matched is True


def test_evaluate_series_reports_disabled_conditions_too(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig(enabled=frozenset(ALL_CONDITIONS) - {"5m_macd"})
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_1h_frame(), cfg)
    # Switched off for matching, but still measured so the UI can show it.
    assert m.enabled_count == 5
    assert "5m_macd" in m.condition_states


def test_evaluate_series_returns_non_match_with_failing_conditions(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series(150.0, index=c.index))
    args = ("TCS", _ts_frame(60, 100), _ts_1h_frame(), ConditionConfig())
    assert evaluate_series(*args) is None  # unchanged default: silent on misses
    m = evaluate_series(*args, include_non_matching=True)
    assert m is not None
    assert m.matched is False
    assert m.hit_count == 0 and m.timestamps == []
    # The two price conditions are what rejected it.
    assert m.condition_states["5m_price"] is False
    assert m.condition_states["1h_price"] is False
    assert m.condition_states["5m_macd"] is True
    # Measured at the LAST candle, where the one-off RSI crossover no longer
    # holds either, so 3 of 6 pass there.
    assert m.condition_states["5m_rsi"] is False
    assert m.conditions_passed == 3 and m.enabled_count == 6
    assert m.condition_hits["5m_price"] == 0   # never held, all window long


def test_evaluate_series_window_counts_exclude_warmup(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    frame = _ts_frame(60, 100)
    cutoff = pd.to_datetime(frame["timestamp"]).iloc[50]
    m = evaluate_series("TCS", frame, _ts_1h_frame(), ConditionConfig(),
                        report_from=cutoff, include_non_matching=True)
    # Only the reported window is counted, not the warm-up candles before it.
    assert m.window_candles == 10
    assert m.condition_hits["5m_price"] == 10
