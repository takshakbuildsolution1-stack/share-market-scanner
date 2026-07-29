from stock_scanner.cli import build_table
from stock_scanner.strategy import ScanResult


def test_build_table_lists_only_matches():
    results = [
        ScanResult("TCS", True, 100, 101, 55, 60, {}),
        ScanResult("INFY", False, 90, 91, 40, 45, {}),
    ]
    table = build_table(results)
    text = "".join(cell for col in table.columns for cell in col.cells)
    assert "TCS" in text
    assert "INFY" not in text
