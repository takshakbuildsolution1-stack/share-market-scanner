from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

_COLS = ["timestamp", "open", "high", "low", "close", "volume"]
# SmartAPI historical candles are IST-based; build the window in IST so the
# scanner works correctly regardless of the host machine's timezone.
_IST = ZoneInfo("Asia/Kolkata")


def fetch_candles(smart, token: str, exchange: str, interval: str,
                  lookback_days: int) -> pd.DataFrame:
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
