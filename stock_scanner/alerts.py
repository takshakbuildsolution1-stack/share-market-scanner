"""Alert store shared by the background breakout worker (writes) and the
dashboard's Notifications tab (reads). A single SQLite file, so both
processes must run on the same machine.
"""
# Lazy annotations so this module loads on Python 3.9 (Streamlit Cloud).
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "alerts.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol      TEXT NOT NULL,
    candle      TEXT NOT NULL,   -- signal candle open time, IST 'YYYY-MM-DD HH:MM'
    day         TEXT NOT NULL,   -- 'YYYY-MM-DD'
    price       REAL, pdh REAL, first_high REAL, vwap REAL,
    adx         REAL, volume_ratio REAL,
    created_at  TEXT NOT NULL,   -- when the worker raised it, IST
    UNIQUE (symbol, candle)
);
CREATE TABLE IF NOT EXISTS status (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def db_path() -> Path:
    return Path(os.environ.get("ALERT_DB") or DEFAULT_DB)


class AlertStore:
    def __init__(self, path=None):
        self.path = Path(path) if path else db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.executescript(_SCHEMA)

    @contextmanager
    def _connect(self):
        """A connection that commits on success and is always closed — the
        worker runs for weeks, so connections must not pile up."""
        con = sqlite3.connect(self.path, timeout=10)
        try:
            # WAL lets the dashboard read while the worker writes.
            con.execute("PRAGMA journal_mode=WAL")
            con.row_factory = sqlite3.Row
            with con:
                yield con
        finally:
            con.close()

    def add(self, result, candle, now: datetime) -> bool:
        """Record one signal candle of a BreakoutResult. Returns True when it
        is new, False if that (symbol, candle) was already stored."""
        d = result.signal_details.get(candle) or {
            "price": result.price, "vwap": result.vwap,
            "adx": result.adx, "volume_ratio": result.volume_ratio}
        with self._connect() as con:
            cur = con.execute(
                "INSERT OR IGNORE INTO alerts (symbol, candle, day, price, pdh,"
                " first_high, vwap, adx, volume_ratio, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (result.symbol, candle.strftime("%Y-%m-%d %H:%M"),
                 candle.strftime("%Y-%m-%d"), d["price"], result.pdh,
                 result.first_high, d["vwap"], d["adx"],
                 d["volume_ratio"], now.strftime("%Y-%m-%d %H:%M:%S")))
            return cur.rowcount == 1

    def alerts(self, day=None, after_id: int = 0, limit: int = 500) -> list[dict]:
        """Newest first. `day` (a date) narrows to one trading day;
        `after_id` returns only alerts newer than that id."""
        sql = "SELECT * FROM alerts WHERE id > ?"
        args: list = [after_id]
        if day is not None:
            sql += " AND day = ?"
            args.append(day.strftime("%Y-%m-%d"))
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._connect() as con:
            return [dict(r) for r in con.execute(sql, args)]

    def set_status(self, **values) -> None:
        with self._connect() as con:
            con.executemany(
                "INSERT INTO status (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(k, str(v)) for k, v in values.items()])

    def status(self) -> dict:
        with self._connect() as con:
            return {r["key"]: r["value"]
                    for r in con.execute("SELECT key, value FROM status")}
