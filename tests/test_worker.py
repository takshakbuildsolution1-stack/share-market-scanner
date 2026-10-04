from datetime import date, datetime, timedelta

import pandas as pd

from stock_scanner.alerts import AlertStore
from stock_scanner.breakout import evaluate_breakout
from stock_scanner.dashboard import notification_rows, worker_health
from stock_scanner.worker import IST, next_run, closed_only, run_cycle
from tests.test_breakout import _breakout_frame, Resolver, DAY


def _ist(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)


# ---- scheduling ------------------------------------------------------------

def test_next_run_is_first_candle_close_before_open():
    assert next_run(_ist("2026-07-02 08:00:00")) == _ist("2026-07-02 09:20:20")


def test_next_run_steps_to_following_candle_close():
    assert next_run(_ist("2026-07-02 10:05:20")) == _ist("2026-07-02 10:10:20")
    assert next_run(_ist("2026-07-02 10:05:19")) == _ist("2026-07-02 10:05:20")


def test_next_run_last_scan_is_1530_then_next_trading_day():
    assert next_run(_ist("2026-07-02 15:29:00")) == _ist("2026-07-02 15:30:20")
    # Thursday evening -> Friday morning
    assert next_run(_ist("2026-07-02 15:31:00")) == _ist("2026-07-03 09:20:20")
    # Friday evening -> skips the weekend to Monday
    assert next_run(_ist("2026-07-03 16:00:00")) == _ist("2026-07-06 09:20:20")


def test_closed_only_drops_the_forming_candle():
    frame = _breakout_frame()

    def fetcher(*a, **k):
        return frame

    # At 10:02 the 09:55 candle (ends 10:00) is closed, 10:00 is still forming.
    df = closed_only(fetcher, _ist("2026-07-02 10:02:00"))()
    assert df["timestamp"].iloc[-1].startswith("2026-07-02 09:55")


# ---- alert store -------------------------------------------------------------

def test_store_dedupes_and_keeps_per_candle_numbers(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    r = evaluate_breakout("TCS", _breakout_frame(), DAY)
    ts = r.signals[-1]
    now = _ist("2026-07-02 12:35:20")
    assert store.add(r, ts, now) is True
    assert store.add(r, ts, now) is False  # same candle never alerts twice
    [row] = store.alerts(day=DAY)
    assert row["symbol"] == "TCS" and row["candle"] == "2026-07-02 12:30"
    assert row["volume_ratio"] == r.signal_details[ts]["volume_ratio"]
    assert store.alerts(day=date(2026, 7, 3)) == []
    assert store.alerts(after_id=row["id"]) == []


def test_store_status_roundtrip(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    store.set_status(state="ok", scanned=50)
    store.set_status(state="error")
    assert store.status() == {"state": "error", "scanned": "50"}


# ---- one worker cycle ----------------------------------------------------------

def test_run_cycle_saves_new_signals_once(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    frame = _breakout_frame()

    def fetcher(smart, token, exchange, interval, lookback_days=10, *,
                from_dt=None, to_dt=None):
        return frame

    now = _ist("2026-07-02 12:35:20")  # right after the 12:30 spike closes
    fresh = run_cycle(store, object(), Resolver(), ["TCS", "BADSYM"], now,
                      fetcher=fetcher, sleep=lambda s: None)
    assert fresh == [("TCS", pd.Timestamp("2026-07-02 12:30"))]
    assert run_cycle(store, object(), Resolver(), ["TCS"], now,
                     fetcher=fetcher, sleep=lambda s: None) == []
    status = store.status()
    assert status["state"] == "ok" and status["matched"] == "1"


def test_run_cycle_ignores_spike_while_candle_still_forming(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    frame = _breakout_frame()

    def fetcher(*a, **k):
        return frame

    # 12:33: the 12:30 spike candle hasn't closed yet, so no alert.
    assert run_cycle(store, object(), Resolver(), ["TCS"],
                     _ist("2026-07-02 12:33:00"), fetcher=fetcher,
                     sleep=lambda s: None) == []


# ---- dashboard helpers -----------------------------------------------------------

def test_worker_health_messages():
    now = datetime(2026, 7, 2, 12, 40)
    assert worker_health({}, now)[0] == "warning"
    stale = {"state": "ok", "heartbeat": "2026-07-02 12:00:00"}
    assert worker_health(stale, now)[0] == "error"
    failed = {"state": "error", "heartbeat": "2026-07-02 12:39:00",
              "error": "boom", "last_error": "2026-07-02 12:35:20"}
    assert "boom" in worker_health(failed, now)[1]
    ok = {"state": "ok", "heartbeat": "2026-07-02 12:39:00",
          "last_scan": "2026-07-02 12:35:20", "universe": "nifty50"}
    level, msg = worker_health(ok, now)
    assert level == "ok" and "12:35" in msg


def test_notification_rows(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    r = evaluate_breakout("TCS", _breakout_frame(), DAY)
    store.add(r, r.signals[-1], _ist("2026-07-02 12:35:20"))
    [row] = notification_rows(store.alerts())
    assert row["Time"] == "12:30" and row["Symbol"] == "TCS"
    assert row["Alerted at"] == "12:35:20"
