from datetime import datetime
from zoneinfo import ZoneInfo

from stock_scanner.cli import build_table, market_open
from stock_scanner.strategy import ScanResult

_IST = ZoneInfo("Asia/Kolkata")


def test_build_table_lists_only_matches():
    results = [
        ScanResult("TCS", True, 100, 101, 55, 60, {}),
        ScanResult("INFY", False, 90, 91, 40, 45, {}),
    ]
    table = build_table(results)
    text = "".join(cell for col in table.columns for cell in col.cells)
    assert "TCS" in text
    assert "INFY" not in text


def test_market_open_true_during_ist_hours_on_weekday():
    # Wed 2026-07-29, 10:00 IST -> open
    assert market_open(datetime(2026, 7, 29, 10, 0, tzinfo=_IST)) is True


def test_market_open_false_before_open_and_after_close():
    assert market_open(datetime(2026, 7, 29, 9, 0, tzinfo=_IST)) is False
    assert market_open(datetime(2026, 7, 29, 16, 0, tzinfo=_IST)) is False


def test_market_open_false_on_weekend():
    # Sat 2026-08-01, 10:00 IST -> closed even though within hours
    assert market_open(datetime(2026, 8, 1, 10, 0, tzinfo=_IST)) is False
