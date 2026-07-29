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
