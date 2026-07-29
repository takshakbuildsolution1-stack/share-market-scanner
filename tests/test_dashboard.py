from stock_scanner.dashboard import results_to_rows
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
