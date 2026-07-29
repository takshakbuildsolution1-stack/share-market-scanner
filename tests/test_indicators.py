import pandas as pd
from stock_scanner.indicators import ema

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
