import pandas as pd
from stock_scanner import strategy
from stock_scanner.strategy import evaluate, ScanResult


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
