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


# ---------------------------------------------------------------------------
# Showing which conditions matched and which did not
# ---------------------------------------------------------------------------
from stock_scanner.dashboard import (
    CONDITION_LABELS, PASS_MARK, FAIL_MARK, OFF_MARK, condition_label,
    condition_rules, condition_columns, condition_breakdown_rows,
    blocking_conditions, blocker_summary, mark,
)
from stock_scanner.strategy import ConditionConfig

_ALL_TRUE = {k: True for k in ALL_CONDITIONS}


def _range_match(symbol="TCS", matched=True, states=None, hits=None, window=100):
    return RangeMatch(
        symbol=symbol, timestamps=[datetime(2026, 7, 24, 11, 5)] if matched else [],
        hit_count=3 if matched else 0,
        first=datetime(2026, 7, 24, 11, 5), last=datetime(2026, 7, 28, 14, 30),
        conditions_passed=6 if matched else 4, enabled_count=6,
        price=3910.5, rsi_5m=61.2, rsi_1h=57.8, matched=matched,
        condition_states=states if states is not None else dict(_ALL_TRUE),
        condition_hits=hits or {k: 50 for k in ALL_CONDITIONS},
        window_candles=window)


def test_mark_distinguishes_pass_fail_and_unknown():
    assert mark(True) == PASS_MARK
    assert mark(False) == FAIL_MARK
    assert mark(None) not in (PASS_MARK, FAIL_MARK)


def test_condition_rules_spell_out_the_live_numbers():
    rules = condition_rules(ConditionConfig(rsi_level=60, ema_period=21))
    assert "EMA21" in rules["5m_price"]
    assert "60" in rules["1h_rsi"]
    assert set(rules) == set(ALL_CONDITIONS)


def test_condition_columns_marks_pass_fail_and_switched_off():
    states = dict(_ALL_TRUE, **{"1h_macd": False})
    cols = condition_columns(states, enabled=frozenset(ALL_CONDITIONS) - {"5m_rsi"})
    assert cols[condition_label("5m_price")] == PASS_MARK
    assert cols[condition_label("1h_macd")] == FAIL_MARK
    assert cols[condition_label("5m_rsi")] == OFF_MARK  # not used for matching


def test_results_to_rows_shows_a_column_per_condition():
    reasons = {"5m_price_above_ema50": True, "5m_rsi_crossed_50": False,
               "5m_macd_above_signal": True, "1h_price_above_ema50": True,
               "1h_rsi_ge_50": True, "1h_macd_above_signal": True}
    rows = results_to_rows([ScanResult("TCS", False, 100, 101, 55, 60, reasons)],
                           matched_only=False)
    assert len(rows) == 1
    assert rows[0]["Match"] == FAIL_MARK
    assert rows[0][condition_label("5m_price")] == PASS_MARK
    assert rows[0][condition_label("5m_rsi")] == FAIL_MARK


def test_results_to_rows_still_filters_by_default():
    results = [ScanResult("TCS", True, 100, 101, 55, 60, {}),
               ScanResult("INFY", False, 90, 91, 40, 45, {})]
    assert [r["Symbol"] for r in results_to_rows(results)] == ["TCS"]
    assert len(results_to_rows(results, matched_only=False)) == 2


def test_range_matches_to_rows_carries_condition_marks():
    m = _range_match(matched=False, states=dict(_ALL_TRUE, **{"1h_rsi": False}))
    row = range_matches_to_rows([m], enabled=frozenset(ALL_CONDITIONS))[0]
    assert row["Match"] == FAIL_MARK
    assert row["First matched"] == row["Last matched"]  # both blanked out
    assert row[condition_label("1h_rsi")] == FAIL_MARK
    assert row[condition_label("5m_macd")] == PASS_MARK


def test_condition_breakdown_rows_cover_every_condition():
    m = _range_match(states=dict(_ALL_TRUE, **{"5m_macd": False}),
                     hits={k: 7 for k in ALL_CONDITIONS}, window=120)
    cfg = ConditionConfig(enabled=frozenset(ALL_CONDITIONS) - {"1h_macd"})
    rows = condition_breakdown_rows(m, cfg)
    assert [r["Condition"] for r in rows] == [CONDITION_LABELS[k] for k in ALL_CONDITIONS]
    by_label = {r["Condition"]: r for r in rows}
    assert by_label[condition_label("5m_macd")]["Result"] == FAIL_MARK
    assert by_label[condition_label("5m_macd")]["Used?"] == "yes"
    assert by_label[condition_label("1h_macd")]["Used?"] == "no"
    assert by_label[condition_label("5m_price")]["Held on"] == "7 of 120 candles"


def test_blocking_conditions_lists_only_enabled_failures():
    m = _range_match(matched=False,
                     states=dict(_ALL_TRUE, **{"5m_rsi": False, "1h_macd": False}))
    cfg = ConditionConfig(enabled=frozenset(ALL_CONDITIONS) - {"1h_macd"})
    # 1h_macd also failed but is switched off, so it did not block anything.
    assert blocking_conditions(m, cfg) == [condition_label("5m_rsi")]


def test_blocker_summary_ranks_the_most_common_blocker():
    cfg = ConditionConfig()
    matches = [
        _range_match("A", matched=False, states=dict(_ALL_TRUE, **{"1h_rsi": False})),
        _range_match("B", matched=False,
                     states=dict(_ALL_TRUE, **{"1h_rsi": False, "5m_macd": False})),
        _range_match("C", matched=True),  # a match never counts as a blocker
    ]
    summary = blocker_summary(matches, cfg)
    assert summary[0]["Condition"] == condition_label("1h_rsi")
    assert summary[0]["Blocked"] == 2
    assert summary[0]["Share of non-matches"] == "100%"
    assert {r["Condition"] for r in summary} == {condition_label("1h_rsi"),
                                                 condition_label("5m_macd")}


def test_blocker_summary_is_empty_without_misses():
    assert blocker_summary([_range_match("A")], ConditionConfig()) == []
