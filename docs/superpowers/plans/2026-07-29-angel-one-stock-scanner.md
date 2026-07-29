# Angel One Live Stock Scanner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a live, auto-refreshing scanner that finds stocks where Price>EMA50 and MACD>signal on both 5m and 1h, RSI(14) crosses above 50 on 5m and is ≥50 on 1h, using Angel One SmartAPI, exposed via a CLI table and a Streamlit dashboard.

**Architecture:** One Python package `stock_scanner/` with strict engine/view separation. Pure indicator functions and strategy logic are unit-tested in isolation (TDD). Auth, instrument-token resolution, and candle fetching wrap SmartAPI and are tested with mocks. `scanner.py` orchestrates and returns a list of `ScanResult` objects that both `cli.py` and `dashboard.py` render.

**Tech Stack:** Python 3.10+, pandas, smartapi-python (SmartConnect), pyotp (TOTP login), python-dotenv, rich (CLI table), streamlit (dashboard), pytest.

**Spec:** `docs/superpowers/specs/2026-07-29-angel-one-stock-scanner-design.md`

---

## File Structure

```
stock_scanner/
  __init__.py
  config.py          # Settings dataclass, .env loading, interval + universe paths
  indicators.py      # ema, rsi, macd, crossed_above  (pure functions)
  strategy.py        # ScanResult dataclass + evaluate()
  instruments.py     # scrip-master download/cache + resolve(symbol)->token
  auth.py            # login() -> SmartConnect session
  data.py            # fetch_candles() -> OHLC DataFrame
  scanner.py         # scan() orchestration over a universe
  cli.py             # rich Live console scanner
  dashboard.py       # Streamlit view
universes/
  nifty50.csv
  custom.csv
tests/
  test_indicators.py
  test_strategy.py
  test_instruments.py
  test_data.py
  test_scanner.py
.env.example
requirements.txt
README.md
```

Interfaces (locked, referenced across tasks):
- `ema(close: pd.Series, period: int) -> pd.Series`
- `rsi(close: pd.Series, period: int = 14) -> pd.Series`
- `macd(close: pd.Series, fast=12, slow=26, signal=9) -> pd.DataFrame` (columns: `macd`, `signal`, `hist`)
- `crossed_above(series: pd.Series, level: float) -> bool`
- `evaluate(symbol: str, df_5m: pd.DataFrame, df_1h: pd.DataFrame, ema_period=50, rsi_level=50) -> ScanResult`
- `ScanResult(symbol, matched, price_5m, price_1h, rsi_5m, rsi_1h, reasons: dict)`
- `resolve(symbol: str, exchange: str = "NSE") -> str` (returns instrument token)
- `fetch_candles(smart, token, exchange, interval, lookback_days) -> pd.DataFrame` (columns: `timestamp, open, high, low, close, volume`)
- `scan(symbols, smart, resolver, fetcher=fetch_candles) -> list[ScanResult]`

---

## Task 1: Project scaffolding + dependencies

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `stock_scanner/__init__.py`
- Create: `tests/__init__.py`

- [ ] **Step 1: Create `requirements.txt`**

```
pandas>=2.0
smartapi-python>=1.4
pyotp>=2.9
python-dotenv>=1.0
rich>=13.0
streamlit>=1.30
requests>=2.31
pytest>=8.0
```

- [ ] **Step 2: Create `.env.example`**

```
# Angel One SmartAPI credentials — copy to .env and fill in. .env is gitignored.
ANGEL_API_KEY=your_smartapi_app_api_key
ANGEL_CLIENT_CODE=your_client_code
ANGEL_PIN=your_login_pin
ANGEL_TOTP_SECRET=your_totp_base32_secret
```

- [ ] **Step 3: Create empty package files**

`stock_scanner/__init__.py`:
```python
"""Angel One live multi-timeframe stock scanner."""
```
`tests/__init__.py`: (empty file)

- [ ] **Step 4: Create and activate a venv, install deps**

Run:
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```
Expected: installs complete without error.

- [ ] **Step 5: Commit**

```
git add requirements.txt .env.example stock_scanner/__init__.py tests/__init__.py
git commit -m "chore: project scaffolding and dependencies"
```

---

## Task 2: EMA indicator (TDD)

**Files:**
- Create: `stock_scanner/indicators.py`
- Test: `tests/test_indicators.py`

- [ ] **Step 1: Write the failing test**

```python
import pandas as pd
from stock_scanner.indicators import ema

def test_ema_of_constant_series_is_constant():
    s = pd.Series([5.0] * 60)
    result = ema(s, period=50)
    assert round(result.iloc[-1], 6) == 5.0

def test_ema_reacts_to_last_values():
    s = pd.Series(list(range(1, 61)), dtype=float)  # 1..60 rising
    result = ema(s, period=10)
    # EMA of a rising series lags below the latest price
    assert result.iloc[-1] < 60.0
    assert result.iloc[-1] > 50.0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -v`
Expected: FAIL — `ImportError: cannot import name 'ema'`.

- [ ] **Step 3: Write minimal implementation**

`stock_scanner/indicators.py`:
```python
import pandas as pd


def ema(close: pd.Series, period: int) -> pd.Series:
    return close.ewm(span=period, adjust=False).mean()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/indicators.py tests/test_indicators.py
git commit -m "feat: add EMA indicator"
```

---

## Task 3: RSI indicator (TDD)

**Files:**
- Modify: `stock_scanner/indicators.py`
- Test: `tests/test_indicators.py`

- [ ] **Step 1: Add failing tests**

Append to `tests/test_indicators.py`:
```python
from stock_scanner.indicators import rsi

def test_rsi_of_rising_series_is_100():
    s = pd.Series(list(range(1, 61)), dtype=float)
    result = rsi(s, period=14)
    assert round(result.iloc[-1], 4) == 100.0

def test_rsi_of_falling_series_is_0():
    s = pd.Series(list(range(60, 0, -1)), dtype=float)
    result = rsi(s, period=14)
    assert round(result.iloc[-1], 4) == 0.0
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k rsi -v`
Expected: FAIL — `cannot import name 'rsi'`.

- [ ] **Step 3: Implement Wilder's RSI**

Append to `stock_scanner/indicators.py`:
```python
def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k rsi -v`
Expected: PASS (2 passed). Note: rising series gives `avg_loss=0` → `rs=inf` → RSI=100; falling gives RSI=0.

- [ ] **Step 5: Commit**

```
git add stock_scanner/indicators.py tests/test_indicators.py
git commit -m "feat: add Wilder RSI indicator"
```

---

## Task 4: MACD indicator (TDD)

**Files:**
- Modify: `stock_scanner/indicators.py`
- Test: `tests/test_indicators.py`

- [ ] **Step 1: Add failing tests**

Append to `tests/test_indicators.py`:
```python
from stock_scanner.indicators import macd

def test_macd_columns_present():
    s = pd.Series(list(range(1, 61)), dtype=float)
    df = macd(s)
    assert list(df.columns) == ["macd", "signal", "hist"]

def test_macd_of_constant_series_is_zero():
    s = pd.Series([10.0] * 60)
    df = macd(s)
    assert round(df["macd"].iloc[-1], 6) == 0.0
    assert round(df["signal"].iloc[-1], 6) == 0.0
    assert round(df["hist"].iloc[-1], 6) == 0.0

def test_macd_above_signal_for_rising_series():
    s = pd.Series(list(range(1, 61)), dtype=float)
    df = macd(s)
    assert df["macd"].iloc[-1] > df["signal"].iloc[-1]
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k macd -v`
Expected: FAIL — `cannot import name 'macd'`.

- [ ] **Step 3: Implement MACD**

Append to `stock_scanner/indicators.py`:
```python
def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": hist})
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k macd -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/indicators.py tests/test_indicators.py
git commit -m "feat: add MACD indicator"
```

---

## Task 5: crossed_above helper (TDD)

**Files:**
- Modify: `stock_scanner/indicators.py`
- Test: `tests/test_indicators.py`

- [ ] **Step 1: Add failing tests**

Append to `tests/test_indicators.py`:
```python
from stock_scanner.indicators import crossed_above

def test_crossed_above_true_when_prev_below_curr_at_or_above():
    assert crossed_above(pd.Series([48.0, 49.0, 51.0]), 50) is True

def test_crossed_above_false_when_already_above():
    assert crossed_above(pd.Series([51.0, 52.0]), 50) is False

def test_crossed_above_false_when_curr_below():
    assert crossed_above(pd.Series([49.0, 49.5]), 50) is False

def test_crossed_above_exact_touch_counts():
    assert crossed_above(pd.Series([49.0, 50.0]), 50) is True
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k crossed -v`
Expected: FAIL — `cannot import name 'crossed_above'`.

- [ ] **Step 3: Implement**

Append to `stock_scanner/indicators.py`:
```python
def crossed_above(series: pd.Series, level: float) -> bool:
    if len(series) < 2:
        return False
    prev, curr = series.iloc[-2], series.iloc[-1]
    if pd.isna(prev) or pd.isna(curr):
        return False
    return bool(prev < level and curr >= level)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_indicators.py -k crossed -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/indicators.py tests/test_indicators.py
git commit -m "feat: add crossed_above helper"
```

---

## Task 6: Strategy evaluation (TDD)

**Files:**
- Create: `stock_scanner/strategy.py`
- Test: `tests/test_strategy.py`

Tests monkeypatch the indicator functions that `strategy` imports so each of the six sub-conditions can be toggled deterministically. The indicators themselves are already covered by Tasks 2–5.

- [ ] **Step 1: Write failing tests**

`tests/test_strategy.py`:
```python
import pandas as pd
from stock_scanner import strategy
from stock_scanner.strategy import evaluate, ScanResult


def _frame(n=60):
    return pd.DataFrame({"close": [100.0] * n})


def _patch_all_pass(monkeypatch):
    # ema below price(100), rsi 1h >=50, macd>signal, 5m rsi crossover true
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series([50.0] * len(c)))
    monkeypatch.setattr(strategy, "rsi", lambda c, period=14: pd.Series([60.0] * len(c)))
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": [1.0] * len(c),
                                     "signal": [0.0] * len(c),
                                     "hist": [1.0] * len(c)}),
    )
    monkeypatch.setattr(strategy, "crossed_above", lambda s, level: True)


def test_all_conditions_pass_returns_match(monkeypatch):
    _patch_all_pass(monkeypatch)
    result = evaluate("TCS", _frame(), _frame())
    assert isinstance(result, ScanResult)
    assert result.matched is True
    assert result.symbol == "TCS"


def test_5m_rsi_no_crossover_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "crossed_above", lambda s, level: False)
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_1h_rsi_below_50_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "rsi", lambda c, period=14: pd.Series([40.0] * len(c)))
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_price_below_ema_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series([150.0] * len(c)))
    assert evaluate("TCS", _frame(), _frame()).matched is False


def test_macd_below_signal_fails(monkeypatch):
    _patch_all_pass(monkeypatch)
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": [0.0] * len(c),
                                     "signal": [1.0] * len(c),
                                     "hist": [-1.0] * len(c)}),
    )
    assert evaluate("TCS", _frame(), _frame()).matched is False
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_strategy.py -v`
Expected: FAIL — `cannot import name 'evaluate'`.

- [ ] **Step 3: Implement strategy**

`stock_scanner/strategy.py`:
```python
from dataclasses import dataclass, field

import pandas as pd

from .indicators import ema, rsi, macd, crossed_above


@dataclass
class ScanResult:
    symbol: str
    matched: bool
    price_5m: float
    price_1h: float
    rsi_5m: float
    rsi_1h: float
    reasons: dict = field(default_factory=dict)


def evaluate(symbol: str, df_5m: pd.DataFrame, df_1h: pd.DataFrame,
             ema_period: int = 50, rsi_level: float = 50) -> ScanResult:
    c5, c1 = df_5m["close"], df_1h["close"]

    ema5, ema1 = ema(c5, ema_period), ema(c1, ema_period)
    rsi5, rsi1 = rsi(c5), rsi(c1)
    macd5, macd1 = macd(c5), macd(c1)
    price5, price1 = float(c5.iloc[-1]), float(c1.iloc[-1])

    reasons = {
        "5m_price_above_ema50": price5 > float(ema5.iloc[-1]),
        "5m_rsi_crossed_50": crossed_above(rsi5, rsi_level),
        "5m_macd_above_signal": float(macd5["macd"].iloc[-1]) > float(macd5["signal"].iloc[-1]),
        "1h_price_above_ema50": price1 > float(ema1.iloc[-1]),
        "1h_rsi_ge_50": float(rsi1.iloc[-1]) >= rsi_level,
        "1h_macd_above_signal": float(macd1["macd"].iloc[-1]) > float(macd1["signal"].iloc[-1]),
    }

    return ScanResult(
        symbol=symbol,
        matched=all(reasons.values()),
        price_5m=price5,
        price_1h=price1,
        rsi_5m=float(rsi5.iloc[-1]),
        rsi_1h=float(rsi1.iloc[-1]),
        reasons=reasons,
    )
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_strategy.py -v`
Expected: PASS (5 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/strategy.py tests/test_strategy.py
git commit -m "feat: add multi-timeframe strategy evaluation"
```

---

## Task 7: Config (TDD)

**Files:**
- Create: `stock_scanner/config.py`
- Test: `tests/test_data.py` (config section) — or inline; use `tests/test_config.py`

- [ ] **Step 1: Write failing test**

`tests/test_config.py`:
```python
from stock_scanner.config import Settings, INTERVALS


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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: stock_scanner.config`.

- [ ] **Step 3: Implement config**

`stock_scanner/config.py`:
```python
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

INTERVALS = {"5m": "FIVE_MINUTE", "1h": "ONE_HOUR"}
UNIVERSE_DIR = Path(__file__).resolve().parent.parent / "universes"


@dataclass
class Settings:
    api_key: str
    client_code: str
    pin: str
    totp_secret: str
    scan_interval_sec: int = 300
    exchange: str = "NSE"
    candle_lookback_days: int = 10

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_key=os.environ["ANGEL_API_KEY"],
            client_code=os.environ["ANGEL_CLIENT_CODE"],
            pin=os.environ["ANGEL_PIN"],
            totp_secret=os.environ["ANGEL_TOTP_SECRET"],
            scan_interval_sec=int(os.environ.get("SCAN_INTERVAL_SEC", 300)),
        )
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_config.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/config.py tests/test_config.py
git commit -m "feat: add settings and interval config"
```

---

## Task 8: Instrument-token resolution (TDD)

**Files:**
- Create: `stock_scanner/instruments.py`
- Test: `tests/test_instruments.py`

The scrip master is a large JSON list of instrument dicts. We cache it to disk and build a `(exchange, symbol) -> token` lookup. Tests inject a small fake instrument list so no network is used.

- [ ] **Step 1: Write failing test**

`tests/test_instruments.py`:
```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_instruments.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement instruments**

`stock_scanner/instruments.py`:
```python
import json
from pathlib import Path

import requests

SCRIP_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
CACHE_FILE = Path(__file__).resolve().parent.parent / "instruments_cache.json"


class InstrumentMaster:
    def __init__(self, instruments: list[dict]):
        self._by_key: dict[tuple[str, str], str] = {}
        for inst in instruments:
            exch = inst.get("exch_seg", "")
            name = (inst.get("name") or "").upper()
            symbol = (inst.get("symbol") or "").upper()
            token = str(inst.get("token", ""))
            # Prefer the cash-segment "-EQ" instrument for a given name.
            if exch == "NSE" and symbol.endswith("-EQ"):
                self._by_key[("NSE", name)] = token
            self._by_key.setdefault((exch, symbol), token)

    def resolve(self, symbol: str, exchange: str = "NSE") -> str | None:
        key_name = (exchange, symbol.upper())
        if key_name in self._by_key:
            return self._by_key[key_name]
        return self._by_key.get((exchange, symbol.upper() + "-EQ"))

    @classmethod
    def load(cls, refresh: bool = False) -> "InstrumentMaster":
        if CACHE_FILE.exists() and not refresh:
            data = json.loads(CACHE_FILE.read_text())
        else:
            data = requests.get(SCRIP_URL, timeout=60).json()
            CACHE_FILE.write_text(json.dumps(data))
        return cls(data)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_instruments.py -v`
Expected: PASS (3 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/instruments.py tests/test_instruments.py
git commit -m "feat: add instrument-token resolution with disk cache"
```

---

## Task 9: Candle fetch + parsing (TDD)

**Files:**
- Create: `stock_scanner/data.py`
- Test: `tests/test_data.py`

`fetch_candles` calls `smart.getCandleData(params)` and parses the `data` list of `[timestamp, o, h, l, c, v]` rows into a DataFrame. A fake `smart` object is injected in tests.

- [ ] **Step 1: Write failing test**

`tests/test_data.py`:
```python
import pandas as pd
from stock_scanner.data import fetch_candles


class FakeSmart:
    def __init__(self, payload):
        self.payload = payload
        self.last_params = None

    def getCandleData(self, params):
        self.last_params = params
        return self.payload


def test_fetch_candles_parses_rows():
    payload = {"status": True, "data": [
        ["2026-07-29T09:15:00+05:30", 100, 105, 99, 104, 1200],
        ["2026-07-29T09:20:00+05:30", 104, 106, 103, 105, 900],
    ]}
    smart = FakeSmart(payload)
    df = fetch_candles(smart, token="2885", exchange="NSE",
                       interval="FIVE_MINUTE", lookback_days=5)
    assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert len(df) == 2
    assert df["close"].iloc[-1] == 105
    assert smart.last_params["symboltoken"] == "2885"
    assert smart.last_params["interval"] == "FIVE_MINUTE"


def test_fetch_candles_empty_returns_empty_df():
    smart = FakeSmart({"status": True, "data": []})
    df = fetch_candles(smart, token="1", exchange="NSE",
                       interval="ONE_HOUR", lookback_days=5)
    assert df.empty
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_data.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement data**

`stock_scanner/data.py`:
```python
from datetime import datetime, timedelta

import pandas as pd

_COLS = ["timestamp", "open", "high", "low", "close", "volume"]


def fetch_candles(smart, token: str, exchange: str, interval: str,
                  lookback_days: int) -> pd.DataFrame:
    to_dt = datetime.now()
    from_dt = to_dt - timedelta(days=lookback_days)
    params = {
        "exchange": exchange,
        "symboltoken": token,
        "interval": interval,
        "fromdate": from_dt.strftime("%Y-%m-%d %H:%M"),
        "todate": to_dt.strftime("%Y-%m-%d %H:%M"),
    }
    resp = smart.getCandleData(params)
    rows = (resp or {}).get("data") or []
    df = pd.DataFrame(rows, columns=_COLS)
    if not df.empty:
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col])
    return df
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_data.py -v`
Expected: PASS (2 passed).

- [ ] **Step 5: Commit**

```
git add stock_scanner/data.py tests/test_data.py
git commit -m "feat: add candle fetch and OHLC parsing"
```

---

## Task 10: Scanner orchestration + rate-limit pacing (TDD)

**Files:**
- Create: `stock_scanner/scanner.py`
- Test: `tests/test_scanner.py`

`scan` loops symbols, resolves each token, fetches 5m + 1h candles via an injected `fetcher`, evaluates, and returns all `ScanResult`s. A bad symbol (missing token, too-few candles, or fetch error) is skipped, not fatal. Pacing uses an injectable `sleep` (defaults to `time.sleep`) so tests run instantly.

- [ ] **Step 1: Write failing test**

`tests/test_scanner.py`:
```python
import pandas as pd
from stock_scanner.scanner import scan


def _good_frame(last_close):
    # 60 rows so EMA50 is valid; rising to keep price above EMA.
    closes = [float(i) for i in range(1, 61)]
    closes[-1] = last_close
    return pd.DataFrame({"close": closes,
                         "open": closes, "high": closes,
                         "low": closes, "volume": [1] * 60})


class Resolver:
    def resolve(self, symbol, exchange="NSE"):
        return None if symbol == "BADSYM" else "TOKEN_" + symbol


def make_fetcher(frame):
    calls = []

    def fetcher(smart, token, exchange, interval, lookback_days):
        calls.append((token, interval))
        return frame

    fetcher.calls = calls
    return fetcher


def test_scan_skips_unresolved_symbol():
    fetcher = make_fetcher(_good_frame(100))
    results = scan(["BADSYM"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert results == []


def test_scan_skips_symbol_with_too_few_candles():
    short = pd.DataFrame({"close": [1.0, 2.0]})
    fetcher = make_fetcher(short)
    results = scan(["TCS"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert results == []


def test_scan_returns_result_per_valid_symbol():
    fetcher = make_fetcher(_good_frame(100))
    results = scan(["TCS", "INFY"], smart=object(), resolver=Resolver(),
                   fetcher=fetcher, sleep=lambda s: None)
    assert {r.symbol for r in results} == {"TCS", "INFY"}
    # two timeframes fetched per symbol
    assert len(fetcher.calls) == 4


def test_scan_survives_fetch_exception():
    def boom(*a, **k):
        raise RuntimeError("api down")
    results = scan(["TCS"], smart=object(), resolver=Resolver(),
                   fetcher=boom, sleep=lambda s: None)
    assert results == []
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_scanner.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement scanner**

`stock_scanner/scanner.py`:
```python
import logging
import time

from .config import INTERVALS
from .data import fetch_candles
from .strategy import evaluate, ScanResult

log = logging.getLogger(__name__)

MIN_CANDLES = 55  # need >50 for a valid EMA50
REQUEST_PACE_SEC = 0.35  # ~3 req/sec cap on the historical API


def scan(symbols, smart, resolver, fetcher=fetch_candles,
         exchange: str = "NSE", lookback_days: int = 10,
         sleep=time.sleep) -> list[ScanResult]:
    results: list[ScanResult] = []
    for symbol in symbols:
        try:
            token = resolver.resolve(symbol, exchange=exchange)
            if not token:
                log.warning("No token for %s, skipping", symbol)
                continue

            df_5m = fetcher(smart, token, exchange, INTERVALS["5m"], lookback_days)
            sleep(REQUEST_PACE_SEC)
            df_1h = fetcher(smart, token, exchange, INTERVALS["1h"], lookback_days)
            sleep(REQUEST_PACE_SEC)

            if len(df_5m) < MIN_CANDLES or len(df_1h) < MIN_CANDLES:
                log.warning("Too few candles for %s, skipping", symbol)
                continue

            results.append(evaluate(symbol, df_5m, df_1h))
        except Exception as exc:  # one bad symbol never kills the cycle
            log.warning("Error scanning %s: %s", symbol, exc)
            continue
    return results
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_scanner.py -v`
Expected: PASS (4 passed).

- [ ] **Step 5: Run the full suite**

Run: `.venv\Scripts\python -m pytest -v`
Expected: all tests pass.

- [ ] **Step 6: Commit**

```
git add stock_scanner/scanner.py tests/test_scanner.py
git commit -m "feat: add scanner orchestration with rate-limit pacing"
```

---

## Task 11: Universe files + loader (TDD)

**Files:**
- Create: `universes/nifty50.csv`
- Create: `universes/custom.csv`
- Modify: `stock_scanner/config.py` (add `load_universe`)
- Test: `tests/test_config.py`

- [ ] **Step 1: Add failing test**

Append to `tests/test_config.py`:
```python
from stock_scanner.config import load_universe


def test_load_universe_reads_symbols():
    syms = load_universe("nifty50")
    assert "RELIANCE" in syms
    assert all(s == s.strip().upper() for s in syms)
    assert len(syms) >= 45
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_config.py -k universe -v`
Expected: FAIL — `cannot import name 'load_universe'`.

- [ ] **Step 3: Create universe CSVs**

`universes/nifty50.csv` (one symbol per line, header `symbol`):
```
symbol
ADANIENT
ADANIPORTS
APOLLOHOSP
ASIANPAINT
AXISBANK
BAJAJ-AUTO
BAJFINANCE
BAJAJFINSV
BEL
BPCL
BHARTIARTL
BRITANNIA
CIPLA
COALINDIA
DRREDDY
EICHERMOT
GRASIM
HCLTECH
HDFCBANK
HDFCLIFE
HEROMOTOCO
HINDALCO
HINDUNILVR
ICICIBANK
ITC
INDUSINDBK
INFY
JSWSTEEL
KOTAKBANK
LT
M&M
MARUTI
NTPC
NESTLEIND
ONGC
POWERGRID
RELIANCE
SBILIFE
SBIN
SHRIRAMFIN
SUNPHARMA
TCS
TATACONSUM
TATAMOTORS
TATASTEEL
TECHM
TITAN
TRENT
ULTRACEMCO
WIPRO
```

`universes/custom.csv`:
```
symbol
RELIANCE
TCS
INFY
```

- [ ] **Step 4: Implement loader**

Append to `stock_scanner/config.py`:
```python
import csv


def load_universe(name: str) -> list[str]:
    path = UNIVERSE_DIR / f"{name}.csv"
    with path.open(newline="") as fh:
        reader = csv.DictReader(fh)
        return [row["symbol"].strip().upper() for row in reader if row.get("symbol", "").strip()]
```

- [ ] **Step 5: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_config.py -k universe -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```
git add universes/ stock_scanner/config.py tests/test_config.py
git commit -m "feat: add universe CSVs and loader"
```

Note: `nifty500.csv` and `fno.csv` follow the same one-column format and can be
dropped into `universes/` later; the loader and `--universe` flag work with any
file present. Membership lists change over time — treat these as user-maintained.

---

## Task 12: Auth (SmartAPI login)

**Files:**
- Create: `stock_scanner/auth.py`
- Test: `tests/test_auth.py`

Login wraps SmartConnect. `SmartConnect` and `pyotp` are imported lazily inside `login` and injected in the test so no real network/import is required.

- [ ] **Step 1: Write failing test**

`tests/test_auth.py`:
```python
from stock_scanner.auth import login
from stock_scanner.config import Settings


class FakeSmart:
    def __init__(self, api_key):
        self.api_key = api_key
        self.session_args = None

    def generateSession(self, client_code, pin, totp):
        self.session_args = (client_code, pin, totp)
        return {"status": True, "data": {"jwtToken": "x"}}


def test_login_generates_session(monkeypatch):
    created = {}

    def fake_factory(api_key):
        created["key"] = api_key
        return FakeSmart(api_key)

    settings = Settings(api_key="K", client_code="C", pin="1234",
                        totp_secret="JBSWY3DPEHPK3PXP")
    smart = login(settings, smart_factory=fake_factory,
                  totp_now=lambda secret: "654321")
    assert created["key"] == "K"
    assert smart.session_args == ("C", "1234", "654321")
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_auth.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement auth**

`stock_scanner/auth.py`:
```python
import logging

log = logging.getLogger(__name__)


def _default_factory(api_key):
    from SmartApi import SmartConnect  # smartapi-python
    return SmartConnect(api_key=api_key)


def _default_totp(secret: str) -> str:
    import pyotp
    return pyotp.TOTP(secret).now()


def login(settings, smart_factory=_default_factory, totp_now=_default_totp):
    smart = smart_factory(settings.api_key)
    totp = totp_now(settings.totp_secret)
    resp = smart.generateSession(settings.client_code, settings.pin, totp)
    if not resp or not resp.get("status"):
        raise RuntimeError(f"SmartAPI login failed: {resp}")
    log.info("SmartAPI session established for %s", settings.client_code)
    return smart
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_auth.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```
git add stock_scanner/auth.py tests/test_auth.py
git commit -m "feat: add SmartAPI TOTP login"
```

---

## Task 13: CLI live scanner

**Files:**
- Create: `stock_scanner/cli.py`
- Test: `tests/test_cli.py`

The render logic (building the table from results) is unit-tested; the live loop is a thin wrapper exercised manually.

- [ ] **Step 1: Write failing test**

`tests/test_cli.py`:
```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement CLI**

`stock_scanner/cli.py`:
```python
import argparse
import time
from datetime import datetime, time as dtime

from rich.console import Console
from rich.live import Live
from rich.table import Table

from .auth import login
from .config import Settings, load_universe
from .instruments import InstrumentMaster
from .scanner import scan

console = Console()
MARKET_OPEN = dtime(9, 15)
MARKET_CLOSE = dtime(15, 30)


def build_table(results) -> Table:
    table = Table(title="Matches — Price>EMA50 · RSI x50 · MACD>signal (5m & 1h)")
    table.add_column("Symbol")
    table.add_column("Price 5m", justify="right")
    table.add_column("RSI 5m", justify="right")
    table.add_column("RSI 1h", justify="right")
    for r in results:
        if r.matched:
            table.add_row(r.symbol, f"{r.price_5m:.2f}",
                          f"{r.rsi_5m:.1f}", f"{r.rsi_1h:.1f}")
    return table


def market_open(now=None) -> bool:
    now = now or datetime.now()
    return MARKET_OPEN <= now.time() <= MARKET_CLOSE


def main():
    parser = argparse.ArgumentParser(description="Angel One live stock scanner")
    parser.add_argument("--universe", default="nifty50")
    parser.add_argument("--interval", type=int, default=None,
                        help="scan interval seconds (default from settings)")
    args = parser.parse_args()

    settings = Settings.from_env()
    interval = args.interval or settings.scan_interval_sec
    symbols = load_universe(args.universe)
    smart = login(settings)
    instruments = InstrumentMaster.load()

    with Live(console=console, refresh_per_second=1) as live:
        while True:
            if not market_open():
                live.update(console.render_str(
                    "[yellow]Market closed (09:15–15:30 IST). Waiting…[/]"))
                time.sleep(interval)
                continue
            results = scan(symbols, smart, instruments)
            live.update(build_table(results))
            time.sleep(interval)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_cli.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```
git add stock_scanner/cli.py tests/test_cli.py
git commit -m "feat: add CLI live scanner"
```

---

## Task 14: Streamlit dashboard

**Files:**
- Create: `stock_scanner/dashboard.py`
- Test: `tests/test_dashboard.py`

The results→rows transform is unit-tested; the Streamlit page is a thin view.

- [ ] **Step 1: Write failing test**

`tests/test_dashboard.py`:
```python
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
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv\Scripts\python -m pytest tests/test_dashboard.py -v`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Implement dashboard**

`stock_scanner/dashboard.py`:
```python
def results_to_rows(results) -> list[dict]:
    return [
        {
            "Symbol": r.symbol,
            "Price 5m": r.price_5m,
            "RSI 5m": round(r.rsi_5m, 1),
            "RSI 1h": round(r.rsi_1h, 1),
        }
        for r in results if r.matched
    ]


def run():  # pragma: no cover - Streamlit entrypoint
    import time
    import pandas as pd
    import streamlit as st

    from .auth import login
    from .config import Settings, load_universe
    from .instruments import InstrumentMaster
    from .scanner import scan

    st.set_page_config(page_title="Angel One Scanner", layout="wide")
    st.title("Live Stock Scanner — 5m & 1h")

    universe = st.selectbox("Universe", ["nifty50", "nifty500", "fno", "custom"])
    interval = st.number_input("Refresh (sec)", min_value=30, value=300, step=30)

    if "smart" not in st.session_state:
        settings = Settings.from_env()
        st.session_state.smart = login(settings)
        st.session_state.instruments = InstrumentMaster.load()

    symbols = load_universe(universe)
    results = scan(symbols, st.session_state.smart, st.session_state.instruments)
    rows = results_to_rows(results)
    st.caption(f"{len(rows)} match(es) of {len(symbols)} scanned")
    st.dataframe(pd.DataFrame(rows), use_container_width=True)

    time.sleep(interval)
    st.rerun()


if __name__ == "__main__":
    run()
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv\Scripts\python -m pytest tests/test_dashboard.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```
git add stock_scanner/dashboard.py tests/test_dashboard.py
git commit -m "feat: add Streamlit dashboard view"
```

---

## Task 15: README + SmartAPI key setup guide

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write README**

`README.md`:
```markdown
# Angel One Live Stock Scanner

Finds stocks where, on **both** the 5-minute and 1-hour timeframes:
- Price > EMA(50)
- MACD line > signal line (12/26/9)
and RSI(14) **crosses above 50** on the 5-min while being **≥ 50** on the 1-hour.

## 1. Get SmartAPI credentials
1. Log in at https://smartapi.angelbroking.com/ with your Angel One account.
2. Create an app → note the **API Key**.
3. Enable **TOTP**: https://smartapi.angelbroking.com/enable-totp — save the
   base32 **secret** (not just the QR).
4. Your **client code** and **PIN** are your normal Angel One login.

## 2. Configure
```
copy .env.example .env
```
Fill in `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET`.

## 3. Install
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## 4. Run
CLI:
```
.venv\Scripts\python -m stock_scanner.cli --universe nifty50
```
Dashboard:
```
.venv\Scripts\streamlit run stock_scanner/dashboard.py
```

## Universes
CSV files in `universes/` (`nifty50`, `custom` included). Add `nifty500.csv`
or `fno.csv` in the same one-column `symbol` format to scan them.

## Test
```
.venv\Scripts\python -m pytest -v
```

## Disclaimer
For research/education. Not investment advice. Verify signals before trading.
```

- [ ] **Step 2: Run full suite one more time**

Run: `.venv\Scripts\python -m pytest -v`
Expected: all pass.

- [ ] **Step 3: Commit**

```
git add README.md
git commit -m "docs: add README and SmartAPI setup guide"
```

---

## Self-Review Notes (author)

- **Spec coverage:** §2 strategy → Tasks 2–6; §3 universes → Task 11; §4 structure → all; §5 data flow → Tasks 8–10, 13, 14; §6 rate limiting → Task 10 pacing + skip-on-error; §7 config → Task 7; §8 error handling → Task 10 try/except + Task 13 market-hours guard; §9 testing → TDD throughout; §11 setup → Task 15 README.
- **Deferred vs spec:** exponential backoff on HTTP 429 (§6) is represented by fixed pacing + skip-on-exception in Task 10; a dedicated retry/backoff wrapper can be added later without interface change (scanner already tolerates fetch exceptions). If desired now, add it inside `fetch_candles`.
- **Types consistent:** `ScanResult`, `resolve`, `fetch_candles`, `scan`, `INTERVALS`, `load_universe` signatures match across tasks.
