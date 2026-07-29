import pandas as pd
from stock_scanner.indicators import ema
from stock_scanner.indicators import rsi
from stock_scanner.indicators import macd
from stock_scanner.indicators import crossed_above

def test_ema_of_constant_series_is_constant():
    s = pd.Series([5.0] * 60)
    result = ema(s, period=50)
    assert round(result.iloc[-1], 6) == 5.0

def test_ema_reacts_to_last_values():
    s = pd.Series(list(range(1, 61)), dtype=float)  # 1..60 rising
    result = ema(s, period=10)
    # EMA of a rising series lags below the latest price
    assert result.iloc[-1] < 60.0
    assert result.iloc[-1] > 50.0

def test_rsi_of_rising_series_is_100():
    s = pd.Series(list(range(1, 61)), dtype=float)
    result = rsi(s, period=14)
    assert round(result.iloc[-1], 4) == 100.0

def test_rsi_of_falling_series_is_0():
    s = pd.Series(list(range(60, 0, -1)), dtype=float)
    result = rsi(s, period=14)
    assert round(result.iloc[-1], 4) == 0.0

def test_macd_columns_present():
    s = pd.Series(list(range(1, 61)), dtype=float)
    df = macd(s)
    assert list(df.columns) == ["macd", "signal", "hist"]

def test_macd_of_constant_series_is_zero():
    s = pd.Series([10.0] * 60)
    df = macd(s)
    assert round(df["macd"].iloc[-1], 6) == 0.0
    assert round(df["signal"].iloc[-1], 6) == 0.0
    assert round(df["hist"].iloc[-1], 6) == 0.0

def test_macd_above_signal_for_rising_series():
    s = pd.Series(list(range(1, 61)), dtype=float)
    df = macd(s)
    assert df["macd"].iloc[-1] > df["signal"].iloc[-1]

def test_crossed_above_true_when_prev_below_curr_at_or_above():
    assert crossed_above(pd.Series([48.0, 49.0, 51.0]), 50) is True

def test_crossed_above_false_when_already_above():
    assert crossed_above(pd.Series([51.0, 52.0]), 50) is False

def test_crossed_above_false_when_curr_below():
    assert crossed_above(pd.Series([49.0, 49.5]), 50) is False

def test_crossed_above_exact_touch_counts():
    assert crossed_above(pd.Series([49.0, 50.0]), 50) is True
