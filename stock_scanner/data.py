from datetime import datetime, timedelta

import pandas as pd

_COLS = ["timestamp", "open", "high", "low", "close", "volume"]


def fetch_candles(smart, token: str, exchange: str, interval: str,
                  lookback_days: int) -> pd.DataFrame:
    to_dt = datetime.now()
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
