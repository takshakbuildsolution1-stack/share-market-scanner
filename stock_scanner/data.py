from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

_COLS = ["timestamp", "open", "high", "low", "close", "volume"]
# SmartAPI historical candles are IST-based; build the window in IST so the
# scanner works correctly regardless of the host machine's timezone.
_IST = ZoneInfo("Asia/Kolkata")


def fetch_candles(smart, token: str, exchange: str, interval: str,
                  lookback_days: int = 10, *, from_dt=None, to_dt=None) -> pd.DataFrame:
    # Explicit window wins; otherwise derive a now-based window from lookback_days.
    # The now-based path keeps the live scanner (scan()) working unchanged.
    if from_dt is None or to_dt is None:
        to_dt = datetime.now(_IST)
        from_dt = to_dt - timedelta(days=lookback_days)
    params = {
        "exchange": exchange,
        "symboltoken": token,
        "interval": interval,
        "fromdate": from_dt.strftime("%Y-%m-%d %H:%M"),
        "todate": to_dt.strftime("%Y-%m-%d %H:%M"),
    }
    resp = smart.getCandleData(params)
    rows = (resp or {}).get("data") or []
    df = pd.DataFrame(rows, columns=_COLS)
    if not df.empty:
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col])
    return df


def make_cached_fetcher(cache: dict, base_fetcher=fetch_candles):
    """Wrap a fetcher so identical (token, interval, window) calls are served
    from `cache`. `cache` is caller-owned (e.g. Streamlit session_state) so it
    lives exactly as long as the caller wants."""
    def fetcher(smart, token, exchange, interval, lookback_days=10,
                *, from_dt=None, to_dt=None):
        key = (
            token, interval,
            from_dt.isoformat() if from_dt is not None else None,
            to_dt.isoformat() if to_dt is not None else None,
        )
        if key not in cache:
            cache[key] = base_fetcher(smart, token, exchange, interval,
                                      lookback_days, from_dt=from_dt, to_dt=to_dt)
        return cache[key]
    return fetcher
