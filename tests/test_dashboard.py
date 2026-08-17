from stock_scanner.dashboard import (
    results_to_rows, available_universes, universe_label, filter_symbols,
)
from stock_scanner.config import load_universe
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
# Broad-market universes + sidebar company list
# ---------------------------------------------------------------------------
EXPECTED_SIZES = {
    "niftymidcap150": 150,
    "niftysmallcap100": 100,
    "niftysmallcap250": 250,
    "niftymidsmallcap400": 400,
}


def test_new_index_universes_are_offered():
    universes = available_universes()
    for name in EXPECTED_SIZES:
        assert name in universes


def test_new_index_universes_load_expected_constituents():
    for name, size in EXPECTED_SIZES.items():
        symbols = load_universe(name)
        # Each list is fixed-size by construction, and every symbol must be a
        # plain uppercase NSE ticker so the instrument resolver can map it.
        assert len(symbols) == size, name
        assert len(set(symbols)) == size, f"{name} has duplicates"
        assert all(s == s.upper() and s.strip() == s for s in symbols), name


def test_universe_label_is_readable_and_falls_back():
    assert universe_label("niftymidsmallcap400") == "Nifty MidSmallcap 400"
    assert universe_label("niftysmallcap100") == "Nifty Smallcap 100"
    assert universe_label("something_new") == "something_new"


def test_available_universes_lists_known_ones_in_curated_order():
    universes = available_universes()
    assert universes.index("nifty50") < universes.index("nifty500")
    assert universes.index("niftymidcap150") < universes.index("nifty500")


def test_filter_symbols_is_case_insensitive_substring():
    symbols = ["TATAMOTORS", "TATASTEEL", "INFY"]
    assert filter_symbols(symbols, "tata") == ["TATAMOTORS", "TATASTEEL"]
    assert filter_symbols(symbols, "STEEL") == ["TATASTEEL"]
    assert filter_symbols(symbols, "zzz") == []


def test_filter_symbols_empty_query_returns_all():
    symbols = ["TCS", "INFY"]
    assert filter_symbols(symbols, "") == symbols
    assert filter_symbols(symbols, "   ") == symbols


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
