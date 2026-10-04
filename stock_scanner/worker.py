"""Background breakout worker: runs all day on a server and, right after every
5-minute candle closes during market hours, scans the universe with the
bullish-breakout strategy and saves new signals to the AlertStore. The
dashboard's Notifications tab shows them.

Run:  python -m stock_scanner.worker
Env:  ALERT_UNIVERSE (default nifty50), ALERT_DB (default data/alerts.db),
      TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID (optional, phone alerts),
      plus the usual ANGEL_* credentials.
"""
# Lazy annotations so this module loads on Python 3.9.
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, time as dtime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from .alerts import AlertStore
from .breakout import BreakoutConfig
from .data import fetch_candles
from .scanner import scan_breakout
from .strategy import _naive_ist_index

log = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")
CANDLE = timedelta(minutes=5)
# Give Angel a few seconds after the bell to publish the closed candle.
CLOSE_BUFFER = timedelta(seconds=20)
FIRST_CLOSE = dtime(9, 20)   # the 09:15 candle closes at 09:20
LAST_CLOSE = dtime(15, 30)   # the 15:25 candle closes at 15:30
# Longest single sleep, so the status heartbeat stays fresh while idle.
MAX_SLEEP = timedelta(minutes=10)
# Only push (Telegram) signals whose candle closed this recently. Older ones
# found after a restart are still saved for the dashboard, just not pushed.
NOTIFY_MAX_AGE = timedelta(minutes=10)


def next_run(now: datetime) -> datetime:
    """The next scan time: a candle close (+buffer) within market hours on a
    weekday, strictly after `now`. NSE holidays are not known here; on those
    days the scan simply finds no candles."""
    day = now.date()
    while True:
        if day.weekday() < 5:
            t = datetime.combine(day, FIRST_CLOSE, tzinfo=IST)
            last = datetime.combine(day, LAST_CLOSE, tzinfo=IST)
            while t <= last:
                if t + CLOSE_BUFFER > now:
                    return t + CLOSE_BUFFER
                t += CANDLE
        day += timedelta(days=1)


def closed_only(fetcher, now: datetime):
    """Wrap a fetcher so it drops any candle still forming at `now` — a
    half-built candle has partial volume and would give false signals."""
    cutoff = now.astimezone(IST).replace(tzinfo=None)

    def wrapped(*args, **kwargs):
        df = fetcher(*args, **kwargs)
        if df.empty:
            return df
        ends = _naive_ist_index(df["timestamp"]) + CANDLE
        return df[ends <= pd.Timestamp(cutoff)].reset_index(drop=True)
    return wrapped


def run_cycle(store: AlertStore, smart, resolver, symbols, now: datetime,
              config: BreakoutConfig = BreakoutConfig(),
              fetcher=fetch_candles, sleep=time.sleep, notify=None) -> list:
    """One scan of `symbols` for today's closed candles. Saves every signal
    candle not stored yet and returns those new (symbol, candle) pairs.
    `notify(result, candle)`, if given, is called for each new, fresh one."""
    stats: dict = {}
    started = time.monotonic()
    results = scan_breakout(symbols, smart, resolver, day=now.date(),
                            config=config, fetcher=closed_only(fetcher, now),
                            sleep=sleep, stats=stats)
    fresh = []
    pushed = 0
    cutoff = now.astimezone(IST).replace(tzinfo=None) - NOTIFY_MAX_AGE
    for r in results:
        for ts in r.signals:
            if store.add(r, ts, now):
                fresh.append((r.symbol, ts))
                if notify is not None and ts + CANDLE >= cutoff:
                    pushed += bool(notify(r, ts))
    store.set_status(
        state="ok", last_scan=now.strftime("%Y-%m-%d %H:%M:%S"),
        scan_seconds=f"{time.monotonic() - started:.0f}",
        scanned=stats.get("scanned", 0), with_data=len(results),
        matched=stats.get("matched", 0), errored=stats.get("errored", 0),
        new_alerts=len(fresh), pushed=pushed)
    return fresh


def main():  # pragma: no cover - long-running process
    from .auth import login
    from .config import Settings, load_universe
    from .instruments import InstrumentMaster
    from .telegram import TelegramNotifier

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    universe = os.environ.get("ALERT_UNIVERSE", "nifty50")
    symbols = load_universe(universe)
    store = AlertStore()
    settings = Settings.from_env()
    notify = TelegramNotifier.from_env()
    store.set_status(state="starting", universe=universe, symbols=len(symbols),
                     telegram="on" if notify else "off")
    log.info("Breakout worker: %d symbols from %s -> %s (Telegram %s)",
             len(symbols), universe, store.path, "on" if notify else "off")

    smart = resolver = None
    session_day = None
    while True:
        # Fix the target first, then sleep up to it, so a slightly long
        # sleep can never make us skip a candle.
        target = next_run(datetime.now(IST))
        while (remaining := target - datetime.now(IST)) > timedelta(0):
            store.set_status(
                next_scan=target.strftime("%Y-%m-%d %H:%M:%S"),
                heartbeat=datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"))
            time.sleep(min(remaining, MAX_SLEEP).total_seconds())
        now = datetime.now(IST)
        store.set_status(state="scanning",
                         heartbeat=now.strftime("%Y-%m-%d %H:%M:%S"))
        try:
            # Angel sessions last a day: log in fresh each trading day and
            # refresh the instrument list so new listings resolve.
            if session_day != now.date():
                smart = login(settings)
                resolver = InstrumentMaster.load(refresh=True)
                session_day = now.date()
            fresh = run_cycle(store, smart, resolver, symbols, now,
                              notify=notify)
            log.info("Scan at %s: %d new alert(s) %s", now.strftime("%H:%M"),
                     len(fresh), [s for s, _ in fresh])
        except Exception as exc:  # never die mid-session; retry next candle
            log.exception("Scan failed")
            store.set_status(state="error", error=str(exc)[:300],
                             last_error=now.strftime("%Y-%m-%d %H:%M:%S"))
            session_day = None  # force a fresh login next time


if __name__ == "__main__":
    main()
