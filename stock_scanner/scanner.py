import logging
import time

from .config import INTERVALS
from .data import fetch_candles
from .strategy import evaluate, ScanResult

log = logging.getLogger(__name__)

MIN_CANDLES = 55  # need >50 for a valid EMA50
REQUEST_PACE_SEC = 0.35  # ~3 req/sec cap on the historical API


def scan(symbols, smart, resolver, fetcher=fetch_candles,
         exchange: str = "NSE", lookback_days: int = 10,
         sleep=time.sleep) -> list[ScanResult]:
    results: list[ScanResult] = []
    for symbol in symbols:
        try:
            token = resolver.resolve(symbol, exchange=exchange)
            if not token:
                log.warning("No token for %s, skipping", symbol)
                continue

            df_5m = fetcher(smart, token, exchange, INTERVALS["5m"], lookback_days)
            sleep(REQUEST_PACE_SEC)
            df_1h = fetcher(smart, token, exchange, INTERVALS["1h"], lookback_days)
            sleep(REQUEST_PACE_SEC)

            if len(df_5m) < MIN_CANDLES or len(df_1h) < MIN_CANDLES:
                log.warning("Too few candles for %s, skipping", symbol)
                continue

            results.append(evaluate(symbol, df_5m, df_1h))
        except Exception as exc:  # one bad symbol never kills the cycle
            log.warning("Error scanning %s: %s", symbol, exc)
            continue
    return results
