# Keep annotations lazy (strings) so newer union syntax like `int | None` never
# gets evaluated at runtime — this module is imported at Streamlit app startup
# and must load on older Python versions (e.g. 3.9) too.
from __future__ import annotations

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


# ---------------------------------------------------------------------------
# Task 3: ConditionConfig + evaluate_series (per-candle range eval)
# ---------------------------------------------------------------------------

ALL_CONDITIONS = ("5m_price", "5m_rsi", "5m_macd", "1h_price", "1h_rsi", "1h_macd")

# `evaluate` (live scan) spells its reason keys out in full; map them onto the
# canonical keys above so one set of UI labels covers both scans.
LIVE_REASON_KEYS = {
    "5m_price": "5m_price_above_ema50",
    "5m_rsi": "5m_rsi_crossed_50",
    "5m_macd": "5m_macd_above_signal",
    "1h_price": "1h_price_above_ema50",
    "1h_rsi": "1h_rsi_ge_50",
    "1h_macd": "1h_macd_above_signal",
}


def live_condition_states(result) -> dict:
    """ScanResult.reasons keyed by the canonical condition names."""
    return {k: bool(result.reasons.get(v)) for k, v in LIVE_REASON_KEYS.items()}


@dataclass(frozen=True)
class ConditionConfig:
    rsi_level: float = 50.0
    ema_period: int = 50
    enabled: frozenset = field(default_factory=lambda: frozenset(ALL_CONDITIONS))
    min_conditions: int | None = None  # None => all enabled must pass


@dataclass
class RangeMatch:
    symbol: str
    timestamps: list
    hit_count: int
    first: object
    last: object
    conditions_passed: int
    enabled_count: int
    price: float
    rsi_5m: float
    rsi_1h: float
    matched: bool = True
    # Pass/fail of every condition (enabled or not) at `last`.
    condition_states: dict = field(default_factory=dict)
    # How many candles in the reported window each condition held on.
    condition_hits: dict = field(default_factory=dict)
    window_candles: int = 0


def _naive_ist_index(timestamps: pd.Series) -> pd.DatetimeIndex:
    """Parse candle timestamps to a tz-naive IST DatetimeIndex so 5m and 1h
    series (and report_from) compare cleanly regardless of tz formatting."""
    ts = pd.to_datetime(timestamps)
    try:  # tz-aware -> convert to IST wall clock, then drop tz
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    except TypeError:  # already tz-naive
        pass
    return pd.DatetimeIndex(ts)


def evaluate_series(symbol: str, df_5m: pd.DataFrame, df_1h: pd.DataFrame,
                    config: ConditionConfig, report_from=None,
                    include_non_matching: bool = False):
    """Evaluate every 5m candle in the window.

    Returns a RangeMatch for the last matching candle, or None if nothing
    matched. With `include_non_matching`, a symbol that never matched still
    comes back — `matched=False`, measured at the final candle of the window —
    so the UI can show *which* conditions failed rather than just staying silent.
    """
    if df_5m.empty or df_1h.empty:
        return None

    i5 = _naive_ist_index(df_5m["timestamp"])
    i1 = _naive_ist_index(df_1h["timestamp"])
    c5 = pd.Series(pd.to_numeric(df_5m["close"]).values, index=i5)
    c1 = pd.Series(pd.to_numeric(df_1h["close"]).values, index=i1)
    # Angel occasionally returns duplicate candle rows; keep the last of each
    # timestamp so later `.loc[timestamp]` lookups return a scalar, not a Series.
    c5 = c5[~c5.index.duplicated(keep="last")]
    c1 = c1[~c1.index.duplicated(keep="last")]
    i5, i1 = c5.index, c1.index

    ema5, ema1 = ema(c5, config.ema_period), ema(c1, config.ema_period)
    rsi5, rsi1 = rsi(c5), rsi(c1)
    macd5, macd1 = macd(c5), macd(c1)

    cond5 = {
        "5m_price": c5 > ema5,
        "5m_rsi": (rsi5.shift(1) < config.rsi_level) & (rsi5 >= config.rsi_level),
        "5m_macd": macd5["macd"] > macd5["signal"],
    }
    cond1 = {
        "1h_price": c1 > ema1,
        "1h_rsi": rsi1 >= config.rsi_level,
        "1h_macd": macd1["macd"] > macd1["signal"],
    }
    # A 5m candle may only see the most recent FULLY CLOSED 1h bar. Angel labels
    # a 1h bar by its OPEN time, so shift the 1h series by one bar before
    # forward-filling onto the 5m timeline — this removes look-ahead bias.
    aligned1 = {k: v.shift(1).reindex(i5, method="ffill") for k, v in cond1.items()}
    rsi1_aligned = rsi1.shift(1).reindex(i5, method="ffill")

    all_conds = {**cond5, **aligned1}
    enabled = [k for k in ALL_CONDITIONS if k in config.enabled]
    # Keep every condition in the matrix (not just the enabled ones) so the UI
    # can show what a switched-off condition would have done.
    full = pd.DataFrame(
        {k: all_conds[k].fillna(False).astype(bool) for k in ALL_CONDITIONS},
        index=i5)
    mat = full[enabled] if enabled else pd.DataFrame(index=i5)

    passed = mat.sum(axis=1) if enabled else pd.Series(0, index=i5)
    threshold = config.min_conditions if config.min_conditions is not None else len(enabled)
    matched = passed >= threshold
    in_window = None
    if report_from is not None:
        rf = pd.Timestamp(report_from)
        if rf.tzinfo is not None:
            rf = rf.tz_convert("Asia/Kolkata").tz_localize(None)
        in_window = i5 >= rf
        matched = matched & in_window

    # Candles actually reported on; the warm-up bars before `report_from` are
    # only there to prime the indicators.
    window = full.loc[in_window] if in_window is not None else full
    hits = list(i5[matched])

    if hits:
        first, last, hit_count, did_match = hits[0], hits[-1], len(hits), True
    elif include_non_matching and len(window):
        # Nothing matched: report the final candle of the window so the user
        # can see which conditions were standing in the way.
        first = last = window.index[-1]
        hit_count, did_match = 0, False
    else:
        return None

    return RangeMatch(
        symbol=symbol,
        timestamps=hits,
        hit_count=hit_count,
        first=first,
        last=last,
        conditions_passed=int(passed.loc[last]),
        enabled_count=len(enabled),
        price=float(c5.loc[last]),
        rsi_5m=float(rsi5.loc[last]),
        rsi_1h=float(rsi1_aligned.loc[last]),
        matched=did_match,
        condition_states={k: bool(full.loc[last, k]) for k in ALL_CONDITIONS},
        condition_hits={k: int(window[k].sum()) for k in ALL_CONDITIONS},
        window_candles=int(len(window)),
    )
