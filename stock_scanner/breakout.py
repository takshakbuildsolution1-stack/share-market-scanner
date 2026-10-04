"""Bullish breakout strategy, evaluated on 5-minute candles of one trading day.

A candle is a breakout signal when ALL of these hold on it:
  1. close is above the previous day's high (PDH)
  2. close is above the high of today's first 5-minute candle (09:15)
  3. EMA10 > EMA20 > EMA50
  4. ADX is above the ADX level (default 25)
  5. close is above today's VWAP
  6. candle volume is at least N x (default 1.5) the average volume of the
     previous candles (default 20)
"""
# Keep annotations lazy so this module loads on Python 3.9 (Streamlit Cloud).
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .indicators import ema, adx, vwap
from .strategy import _naive_ist_index

BREAKOUT_CONDITIONS = ("pdh", "first_candle", "ema", "adx", "vwap", "volume")


@dataclass(frozen=True)
class BreakoutConfig:
    adx_level: float = 25.0
    adx_period: int = 14
    volume_mult: float = 1.5
    volume_avg_period: int = 20
    ema_fast: int = 10
    ema_mid: int = 20
    ema_slow: int = 50


@dataclass
class BreakoutResult:
    symbol: str
    matched: bool
    # Every 5m candle of the day on which all six conditions held.
    signals: list
    # The candle the numbers below were measured on: the latest signal if
    # there was one, otherwise the latest candle of the day.
    at: object
    price: float
    pdh: float
    first_high: float
    vwap: float
    adx: float
    volume_ratio: float
    # True when the newest candle of the day is itself a signal.
    signal_on_latest: bool = False
    condition_states: dict = field(default_factory=dict)
    condition_hits: dict = field(default_factory=dict)
    day_candles: int = 0
    # Per signal candle: {timestamp: {"price", "vwap", "adx", "volume_ratio"}}.
    signal_details: dict = field(default_factory=dict)


def evaluate_breakout(symbol: str, df_5m: pd.DataFrame, day,
                      config: BreakoutConfig = BreakoutConfig()):
    """Evaluate every 5m candle of `day` (a date). `df_5m` must also contain
    earlier days, for the previous-day high and indicator warm-up.

    Returns None when there is no data for `day` or no earlier day.
    """
    if df_5m.empty:
        return None
    idx = _naive_ist_index(df_5m["timestamp"])
    df = pd.DataFrame({c: pd.to_numeric(df_5m[c]).values
                       for c in ("open", "high", "low", "close", "volume")},
                      index=idx)
    df = df[~df.index.duplicated(keep="last")].sort_index()

    day = pd.Timestamp(day).normalize()
    dates = df.index.normalize()
    today = df[dates == day]
    prev_days = dates[dates < day]
    if today.empty or len(prev_days) == 0:
        return None
    pdh = float(df.loc[dates == prev_days.max(), "high"].max())
    first_high = float(today["high"].iloc[0])

    close = df["close"]
    e_fast = ema(close, config.ema_fast)
    e_mid = ema(close, config.ema_mid)
    e_slow = ema(close, config.ema_slow)
    adx_s = adx(df["high"], df["low"], close, config.adx_period)
    vwap_s = vwap(df["high"], df["low"], close, df["volume"])
    avg_vol = df["volume"].shift(1).rolling(config.volume_avg_period).mean()
    vol_ratio = df["volume"] / avg_vol.where(avg_vol > 0)

    conds = pd.DataFrame({
        "pdh": close > pdh,
        "first_candle": close > first_high,
        "ema": (e_fast > e_mid) & (e_mid > e_slow),
        "adx": adx_s > config.adx_level,
        "vwap": close > vwap_s,
        "volume": vol_ratio >= config.volume_mult,
    }, index=df.index).fillna(False).astype(bool)
    conds = conds.loc[today.index]
    # The first candle can't break its own high.
    conds.iloc[0, conds.columns.get_loc("first_candle")] = False

    all_pass = conds.all(axis=1)
    signals = list(conds.index[all_pass])
    at = signals[-1] if signals else conds.index[-1]

    return BreakoutResult(
        symbol=symbol,
        matched=bool(signals),
        signals=signals,
        at=at,
        price=float(close.loc[at]),
        pdh=pdh,
        first_high=first_high,
        vwap=float(vwap_s.loc[at]),
        adx=float(adx_s.loc[at]),
        volume_ratio=float(vol_ratio.loc[at]),
        signal_on_latest=bool(all_pass.iloc[-1]),
        condition_states={k: bool(conds.loc[at, k]) for k in BREAKOUT_CONDITIONS},
        condition_hits={k: int(conds[k].sum()) for k in BREAKOUT_CONDITIONS},
        day_candles=int(len(conds)),
        signal_details={ts: {"price": float(close.loc[ts]),
                             "vwap": float(vwap_s.loc[ts]),
                             "adx": float(adx_s.loc[ts]),
                             "volume_ratio": float(vol_ratio.loc[ts])}
                        for ts in signals},
    )
