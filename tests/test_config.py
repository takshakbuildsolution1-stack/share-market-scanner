from stock_scanner.config import Settings, INTERVALS, load_universe


def test_intervals_map_to_smartapi_codes():
    assert INTERVALS["5m"] == "FIVE_MINUTE"
    assert INTERVALS["1h"] == "ONE_HOUR"


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("ANGEL_API_KEY", "k")
    monkeypatch.setenv("ANGEL_CLIENT_CODE", "c")
    monkeypatch.setenv("ANGEL_PIN", "1234")
    monkeypatch.setenv("ANGEL_TOTP_SECRET", "SECRET")
    s = Settings.from_env()
    assert s.api_key == "k"
    assert s.client_code == "c"
    assert s.scan_interval_sec == 300  # default 5 min


def test_load_universe_reads_symbols():
    syms = load_universe("nifty50")
    assert "RELIANCE" in syms
    assert all(s == s.strip().upper() for s in syms)
    assert len(syms) >= 45
