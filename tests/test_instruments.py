from stock_scanner.instruments import InstrumentMaster

FAKE = [
    {"token": "3045", "symbol": "SBIN-EQ", "name": "SBIN", "exch_seg": "NSE"},
    {"token": "2885", "symbol": "RELIANCE-EQ", "name": "RELIANCE", "exch_seg": "NSE"},
    {"token": "99999", "symbol": "SBIN25JULFUT", "name": "SBIN", "exch_seg": "NFO"},
]


def test_resolve_equity_symbol_by_name():
    im = InstrumentMaster(FAKE)
    assert im.resolve("RELIANCE", exchange="NSE") == "2885"


def test_resolve_prefers_eq_suffix():
    im = InstrumentMaster(FAKE)
    assert im.resolve("SBIN", exchange="NSE") == "3045"


def test_resolve_unknown_returns_none():
    im = InstrumentMaster(FAKE)
    assert im.resolve("NOPE", exchange="NSE") is None
