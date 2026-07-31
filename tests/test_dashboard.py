from stock_scanner.dashboard import results_to_rows, available_universes
from stock_scanner.strategy import ScanResult


def test_results_to_rows_matches_only():
    results = [
        ScanResult("TCS", True, 100, 101, 55, 60, {}),
        ScanResult("INFY", False, 90, 91, 40, 45, {}),
    ]
    rows = results_to_rows(results)
    assert len(rows) == 1
    assert rows[0]["Symbol"] == "TCS"
    assert rows[0]["RSI 1h"] == 60


def test_available_universes_lists_only_shipped_csvs():
    universes = available_universes()
    # Every offered universe must correspond to a real CSV, so a selection
    # can never crash load_universe with FileNotFoundError.
    assert "nifty50" in universes
    assert "custom" in universes
    assert "fake_missing_universe" not in universes
    from stock_scanner.config import UNIVERSE_DIR
    assert set(universes) == {p.stem for p in UNIVERSE_DIR.glob("*.csv")}


# ---------------------------------------------------------------------------
# Task 5: three pure dashboard helpers
# ---------------------------------------------------------------------------
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from stock_scanner.dashboard import (
    clamp_range, range_matches_to_rows, build_condition_config,
)
from stock_scanner.strategy import RangeMatch, ALL_CONDITIONS

_IST = ZoneInfo("Asia/Kolkata")


def test_clamp_range_limits_to_max_days():
    to = date(2026, 7, 30)
    frm = date(2026, 1, 1)
    c_from, c_to = clamp_range(frm, to, max_days=31)
    assert (c_to - c_from).days == 31
    assert c_to == to


def test_clamp_range_keeps_short_window():
    to = date(2026, 7, 30)
    frm = date(2026, 7, 25)
    c_from, c_to = clamp_range(frm, to, max_days=31)
    assert c_from == frm and c_to == to


def test_range_matches_to_rows_shapes_output():
    m = RangeMatch(
        symbol="TCS", timestamps=[datetime(2026, 7, 24, 11, 5)], hit_count=3,
        first=datetime(2026, 7, 24, 11, 5), last=datetime(2026, 7, 28, 14, 30),
        conditions_passed=6, enabled_count=6,
        price=3910.5, rsi_5m=61.234, rsi_1h=57.8)
    rows = range_matches_to_rows([m])
    assert rows[0]["Symbol"] == "TCS"
    assert rows[0]["# hits"] == 3
    assert rows[0]["Conditions"] == "6/6"
    assert rows[0]["RSI 5m"] == 61.2


def test_build_condition_config_reads_controls():
    cfg = build_condition_config(
        rsi_level=55, ema_period=20,
        enabled_map={k: True for k in ALL_CONDITIONS}, min_conditions=4)
    assert cfg.rsi_level == 55
    assert cfg.ema_period == 20
    assert cfg.min_conditions == 4
    assert cfg.enabled == frozenset(ALL_CONDITIONS)


def test_build_condition_config_drops_disabled():
    enabled_map = {k: True for k in ALL_CONDITIONS}
    enabled_map["5m_macd"] = False
    cfg = build_condition_config(rsi_level=50, ema_period=50,
                                 enabled_map=enabled_map, min_conditions=None)
    assert "5m_macd" not in cfg.enabled
    assert len(cfg.enabled) == 5
