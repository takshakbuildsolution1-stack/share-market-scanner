from dataclasses import dataclass, field

import pandas as pd

from .indicators import ema, rsi, macd, crossed_above


@dataclass
class ScanResult:
    symbol: str
    matched: bool
    price_5m: float
    price_1h: float
    rsi_5m: float
    rsi_1h: float
    reasons: dict = field(default_factory=dict)


def evaluate(symbol: str, df_5m: pd.DataFrame, df_1h: pd.DataFrame,
             ema_period: int = 50, rsi_level: float = 50) -> ScanResult:
    if df_5m.empty or df_1h.empty:
        raise ValueError(f"{symbol}: cannot evaluate empty candle data")
    c5, c1 = df_5m["close"], df_1h["close"]

    ema5, ema1 = ema(c5, ema_period), ema(c1, ema_period)
    rsi5, rsi1 = rsi(c5), rsi(c1)
    macd5, macd1 = macd(c5), macd(c1)
    price5, price1 = float(c5.iloc[-1]), float(c1.iloc[-1])

    reasons = {
        "5m_price_above_ema50": price5 > float(ema5.iloc[-1]),
        "5m_rsi_crossed_50": crossed_above(rsi5, rsi_level),
        "5m_macd_above_signal": float(macd5["macd"].iloc[-1]) > float(macd5["signal"].iloc[-1]),
        "1h_price_above_ema50": price1 > float(ema1.iloc[-1]),
        "1h_rsi_ge_50": float(rsi1.iloc[-1]) >= rsi_level,
        "1h_macd_above_signal": float(macd1["macd"].iloc[-1]) > float(macd1["signal"].iloc[-1]),
    }

    return ScanResult(
        symbol=symbol,
        matched=all(reasons.values()),
        price_5m=price5,
        price_1h=price1,
        rsi_5m=float(rsi5.iloc[-1]),
        rsi_1h=float(rsi1.iloc[-1]),
        reasons=reasons,
    )
