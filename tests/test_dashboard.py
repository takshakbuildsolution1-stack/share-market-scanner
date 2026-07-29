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
