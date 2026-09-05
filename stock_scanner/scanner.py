import logging
import time
from datetime import timedelta

from .config import INTERVALS
from .data import fetch_candles
from .strategy import evaluate, ScanResult, evaluate_series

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


# Warm-up in calendar days. ~20 days ≈ 13 trading days ≈ 90+ hourly candles,
# comfortably above MIN_CANDLES even across long weekends/holidays.
WARMUP_DAYS = 20


def scan_range(symbols, smart, resolver, from_dt, to_dt, config,
               fetcher=fetch_candles, exchange: str = "NSE",
               progress_cb=None, sleep=time.sleep, stats=None,
               include_non_matching: bool = False) -> list:
    """Scan `symbols` over [from_dt, to_dt] and return the RangeMatches found.

    With `include_non_matching`, symbols that never met the conditions are
    returned too (``matched=False``), so the UI can show why they were rejected.

    If `stats` (a dict) is provided, it is populated with counts:
    ``scanned``, ``matched``, ``skipped`` (unresolved or too-few candles) and
    ``errored`` — so the caller can report e.g. "N skipped".
    """
    fetch_from = from_dt - timedelta(days=WARMUP_DAYS)
    matches: list = []
    skipped = errored = 0
    total = len(symbols)
    for i, symbol in enumerate(symbols, 1):
        try:
            token = resolver.resolve(symbol, exchange=exchange)
            if not token:
                log.warning("No token for %s, skipping", symbol)
                skipped += 1
                continue

            df_5m = fetcher(smart, token, exchange, INTERVALS["5m"],
                            from_dt=fetch_from, to_dt=to_dt)
            sleep(REQUEST_PACE_SEC)
            df_1h = fetcher(smart, token, exchange, INTERVALS["1h"],
                            from_dt=fetch_from, to_dt=to_dt)
            sleep(REQUEST_PACE_SEC)

            if len(df_5m) < MIN_CANDLES or len(df_1h) < MIN_CANDLES:
                log.warning("Too few candles for %s, skipping", symbol)
                skipped += 1
                continue

            match = evaluate_series(symbol, df_5m, df_1h, config,
                                    report_from=from_dt,
                                    include_non_matching=include_non_matching)
            if match is not None:
                matches.append(match)
        except Exception as exc:  # one bad symbol never kills the run
            log.warning("Error scanning %s: %s", symbol, exc)
            errored += 1
        finally:
            if progress_cb is not None:
                progress_cb(i, total)
    if stats is not None:
        stats.update(scanned=total, matched=sum(1 for m in matches if m.matched),
                     skipped=skipped, errored=errored)
    return matches
