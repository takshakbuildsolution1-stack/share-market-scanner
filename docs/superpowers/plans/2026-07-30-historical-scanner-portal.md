# Historical Scanner Portal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a 24×7 on-demand Historical scan (date-range → share names that met the strategy conditions) with a company filter and adjustable conditions, while keeping the existing live scanner.

**Architecture:** Backend gets an explicit-window candle fetch, a per-candle range evaluator, an adjustable `ConditionConfig`, and a `scan_range` function. The Streamlit app is reorganized into a shared sidebar (universe + company search + condition controls) plus two tabs (Live / Historical). No database — each Historical scan computes live, capped at ~1 month, with an in-session candle cache so re-scanning the same window is fast.

**Tech Stack:** Python 3.11+, pandas, Streamlit, pytest, Angel One SmartAPI (`smartapi-python`).

**Design spec:** `docs/superpowers/specs/2026-07-30-historical-scanner-portal-design.md`

**Branch:** `feat/historical-scanner-portal` (already created).

---

## File Structure

| File | Responsibility | Change |
|------|----------------|--------|
| `stock_scanner/data.py` | Candle fetch: explicit window + in-session memoizing wrapper | Modify |
| `stock_scanner/strategy.py` | `ConditionConfig`, `RangeMatch`, `evaluate_series` (per-candle range eval) | Modify |
| `stock_scanner/scanner.py` | `scan_range` — loop symbols over a window, collect matches | Modify |
| `stock_scanner/dashboard.py` | Sidebar + Live/Historical tabs, remove hard block, wire it up | Modify |
| `tests/test_data.py` | Tests for window override + cached fetcher | Modify |
| `tests/test_strategy.py` | Tests for `evaluate_series` / `ConditionConfig` | Modify |
| `tests/test_scanner.py` | Tests for `scan_range` | Modify |
| `tests/test_dashboard.py` | Tests for `clamp_range`, `range_matches_to_rows`, `build_condition_config` | Modify |

**Design decisions locked in here:**
- Existing `evaluate()` and its `reasons` keys stay **unchanged** (Live path stable); range logic lives in a new `evaluate_series()`.
- **Indicator warm-up:** to evaluate EMA50/RSI at the *start* of the user's window, `scan_range` fetches an extra `WARMUP_DAYS` of history *before* `from_dt`, then `evaluate_series` only reports matches on or after `from_dt`. This is why a 1-week window still works despite EMA50 needing 50 prior candles.
- **No chunking** (YAGNI): the 1-month cap plus warm-up (~46 days of 5-minute candles) fits within one SmartAPI request; the `MIN_CANDLES` guard already skips anything short. Chunking is deferred to Future Work.

---

## Task 1: Explicit-window candle fetch

**Files:**
- Modify: `stock_scanner/data.py`
- Test: `tests/test_data.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_data.py`:

```python
from datetime import datetime
from zoneinfo import ZoneInfo

_IST = ZoneInfo("Asia/Kolkata")


def test_fetch_candles_uses_explicit_window():
    smart = FakeSmart({"status": True, "data": []})
    frm = datetime(2026, 7, 1, 9, 15, tzinfo=_IST)
    to = datetime(2026, 7, 8, 15, 30, tzinfo=_IST)
    fetch_candles(smart, token="1", exchange="NSE",
                  interval="FIVE_MINUTE", from_dt=frm, to_dt=to)
    assert smart.last_params["fromdate"] == "2026-07-01 09:15"
    assert smart.last_params["todate"] == "2026-07-08 15:30"


def test_fetch_candles_falls_back_to_lookback_when_no_window():
    smart = FakeSmart({"status": True, "data": []})
    fetch_candles(smart, token="1", exchange="NSE",
                  interval="ONE_HOUR", lookback_days=5)
    # fromdate/todate are still populated from the now-based window
    assert smart.last_params["fromdate"]
    assert smart.last_params["todate"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_data.py::test_fetch_candles_uses_explicit_window -v`
Expected: FAIL with `TypeError: fetch_candles() got an unexpected keyword argument 'from_dt'`

- [ ] **Step 3: Write the implementation**

Replace the body of `stock_scanner/data.py` `fetch_candles` with:

```python
def fetch_candles(smart, token: str, exchange: str, interval: str,
                  lookback_days: int = 10, *, from_dt=None, to_dt=None) -> pd.DataFrame:
    # Explicit window wins; otherwise derive a now-based window from lookback_days.
    # The now-based path keeps the live scanner (scan()) working unchanged.
    if from_dt is None or to_dt is None:
        to_dt = datetime.now(_IST)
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

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_data.py -v`
Expected: PASS (all, including the two pre-existing tests)

- [ ] **Step 5: Commit**

```bash
git add stock_scanner/data.py tests/test_data.py
git commit -m "feat: explicit date window for fetch_candles"
```

---

## Task 2: In-session memoizing fetcher

**Files:**
- Modify: `stock_scanner/data.py`
- Test: `tests/test_data.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_data.py`:

```python
from stock_scanner.data import make_cached_fetcher


def test_cached_fetcher_fetches_once_per_key():
    calls = []

    def base(smart, token, exchange, interval, lookback_days=10, *, from_dt=None, to_dt=None):
        calls.append((token, interval, from_dt, to_dt))
        return pd.DataFrame({"close": [1.0]})

    cache = {}
    fetcher = make_cached_fetcher(cache, base_fetcher=base)
    frm = datetime(2026, 7, 1, tzinfo=_IST)
    to = datetime(2026, 7, 8, tzinfo=_IST)

    fetcher(object(), "TOK", "NSE", "FIVE_MINUTE", from_dt=frm, to_dt=to)
    fetcher(object(), "TOK", "NSE", "FIVE_MINUTE", from_dt=frm, to_dt=to)  # same key
    fetcher(object(), "TOK", "NSE", "ONE_HOUR", from_dt=frm, to_dt=to)     # new key

    assert len(calls) == 2  # second identical call served from cache
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_data.py::test_cached_fetcher_fetches_once_per_key -v`
Expected: FAIL with `ImportError: cannot import name 'make_cached_fetcher'`

- [ ] **Step 3: Write the implementation**

Append to `stock_scanner/data.py`:

```python
def make_cached_fetcher(cache: dict, base_fetcher=fetch_candles):
    """Wrap a fetcher so identical (token, interval, window) calls are served
    from `cache`. `cache` is caller-owned (e.g. Streamlit session_state) so it
    lives exactly as long as the caller wants."""
    def fetcher(smart, token, exchange, interval, lookback_days=10,
                *, from_dt=None, to_dt=None):
        key = (
            token, interval,
            from_dt.isoformat() if from_dt is not None else None,
            to_dt.isoformat() if to_dt is not None else None,
        )
        if key not in cache:
            cache[key] = base_fetcher(smart, token, exchange, interval,
                                      lookback_days, from_dt=from_dt, to_dt=to_dt)
        return cache[key]
    return fetcher
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_data.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add stock_scanner/data.py tests/test_data.py
git commit -m "feat: in-session memoizing candle fetcher"
```

---

## Task 3: ConditionConfig + evaluate_series (per-candle range eval)

**Files:**
- Modify: `stock_scanner/strategy.py`
- Test: `tests/test_strategy.py`

**Interface being built:**
- `ALL_CONDITIONS` — tuple of the six condition keys: `"5m_price"`, `"5m_rsi"`, `"5m_macd"`, `"1h_price"`, `"1h_rsi"`, `"1h_macd"`.
- `ConditionConfig(rsi_level=50.0, ema_period=50, enabled=frozenset(ALL_CONDITIONS), min_conditions=None)`. `min_conditions=None` means "all enabled must pass".
- `RangeMatch` dataclass (see code).
- `evaluate_series(symbol, df_5m, df_1h, config, report_from=None) -> RangeMatch | None`.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_strategy.py`:

```python
from stock_scanner.strategy import (
    ConditionConfig, RangeMatch, evaluate_series, ALL_CONDITIONS,
)


def _ts_frame(n, close, start="2026-07-01 09:15"):
    idx = pd.date_range(start, periods=n, freq="5min")
    return pd.DataFrame({
        "timestamp": idx.astype(str),
        "close": [float(close)] * n,
        "open": [float(close)] * n, "high": [float(close)] * n,
        "low": [float(close)] * n, "volume": [1] * n,
    })


def _patch_series_all_pass(monkeypatch):
    # Index-preserving mocks so the datetime alignment in evaluate_series works.
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series(50.0, index=c.index))
    # rsi goes 40 -> 60 so the "crossed above 50" event is True after the first row.
    monkeypatch.setattr(
        strategy, "rsi",
        lambda c, period=14: pd.Series([40.0] + [60.0] * (len(c) - 1), index=c.index))
    monkeypatch.setattr(
        strategy, "macd",
        lambda c, **k: pd.DataFrame({"macd": 1.0, "signal": 0.0, "hist": 1.0},
                                    index=c.index))


def test_evaluate_series_returns_none_on_empty():
    cfg = ConditionConfig()
    assert evaluate_series("TCS", pd.DataFrame({"timestamp": [], "close": []}),
                           _ts_frame(60, 100), cfg) is None


def test_evaluate_series_flags_matching_candles(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig()
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_frame(60, 100), cfg)
    assert isinstance(m, RangeMatch)
    assert m.symbol == "TCS"
    assert m.enabled_count == 6
    assert m.hit_count >= 1
    assert m.conditions_passed == 6
    assert m.first <= m.last


def test_evaluate_series_respects_min_conditions(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    # Break one condition (price below ema) so only 5 of 6 pass.
    monkeypatch.setattr(strategy, "ema", lambda c, p: pd.Series(150.0, index=c.index))
    strict = ConditionConfig()                       # needs all 6
    lenient = ConditionConfig(min_conditions=5)      # 5 of 6 is enough
    assert evaluate_series("TCS", _ts_frame(60, 100), _ts_frame(60, 100), strict) is None
    assert evaluate_series("TCS", _ts_frame(60, 100), _ts_frame(60, 100), lenient) is not None


def test_evaluate_series_disabled_condition_not_counted(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig(enabled=frozenset(ALL_CONDITIONS) - {"5m_macd"})
    m = evaluate_series("TCS", _ts_frame(60, 100), _ts_frame(60, 100), cfg)
    assert m.enabled_count == 5


def test_evaluate_series_report_from_filters_earlier_hits(monkeypatch):
    _patch_series_all_pass(monkeypatch)
    cfg = ConditionConfig()
    # report_from at the 50th candle: only later candles may be reported.
    frame = _ts_frame(60, 100)
    cutoff = pd.to_datetime(frame["timestamp"]).iloc[50]
    m = evaluate_series("TCS", frame, frame, cfg, report_from=cutoff)
    assert m is None or m.first >= cutoff
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_strategy.py::test_evaluate_series_flags_matching_candles -v`
Expected: FAIL with `ImportError: cannot import name 'ConditionConfig'`

- [ ] **Step 3: Write the implementation**

Append to `stock_scanner/strategy.py` (keep existing imports; add `from datetime import datetime` is not needed — pandas handles timestamps):

```python
ALL_CONDITIONS = ("5m_price", "5m_rsi", "5m_macd", "1h_price", "1h_rsi", "1h_macd")


@dataclass(frozen=True)
class ConditionConfig:
    rsi_level: float = 50.0
    ema_period: int = 50
    enabled: frozenset = field(default_factory=lambda: frozenset(ALL_CONDITIONS))
    min_conditions: int | None = None  # None => all enabled must pass


@dataclass
class RangeMatch:
    symbol: str
    timestamps: list
    hit_count: int
    first: object
    last: object
    conditions_passed: int
    enabled_count: int
    price: float
    rsi_5m: float
    rsi_1h: float


def _naive_ist_index(timestamps: pd.Series) -> pd.DatetimeIndex:
    """Parse candle timestamps to a tz-naive IST DatetimeIndex so 5m and 1h
    series (and report_from) compare cleanly regardless of tz formatting."""
    ts = pd.to_datetime(timestamps)
    try:  # tz-aware -> convert to IST wall clock, then drop tz
        ts = ts.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    except TypeError:  # already tz-naive
        pass
    return pd.DatetimeIndex(ts)


def evaluate_series(symbol: str, df_5m: pd.DataFrame, df_1h: pd.DataFrame,
                    config: ConditionConfig, report_from=None):
    if df_5m.empty or df_1h.empty:
        return None

    i5 = _naive_ist_index(df_5m["timestamp"])
    i1 = _naive_ist_index(df_1h["timestamp"])
    c5 = pd.Series(pd.to_numeric(df_5m["close"]).values, index=i5)
    c1 = pd.Series(pd.to_numeric(df_1h["close"]).values, index=i1)

    ema5, ema1 = ema(c5, config.ema_period), ema(c1, config.ema_period)
    rsi5, rsi1 = rsi(c5), rsi(c1)
    macd5, macd1 = macd(c5), macd(c1)

    cond5 = {
        "5m_price": c5 > ema5,
        "5m_rsi": (rsi5.shift(1) < config.rsi_level) & (rsi5 >= config.rsi_level),
        "5m_macd": macd5["macd"] > macd5["signal"],
    }
    cond1 = {
        "1h_price": c1 > ema1,
        "1h_rsi": rsi1 >= config.rsi_level,
        "1h_macd": macd1["macd"] > macd1["signal"],
    }
    # Align each 1h condition onto the 5m timeline: the most recent completed
    # 1h candle's state applies to every 5m candle until the next 1h candle.
    aligned1 = {k: v.reindex(i5, method="ffill") for k, v in cond1.items()}
    rsi1_aligned = rsi1.reindex(i5, method="ffill")

    all_conds = {**cond5, **aligned1}
    enabled = [k for k in ALL_CONDITIONS if k in config.enabled]
    mat = pd.DataFrame({k: all_conds[k].fillna(False).astype(bool) for k in enabled},
                       index=i5)

    passed = mat.sum(axis=1)
    threshold = config.min_conditions if config.min_conditions is not None else len(enabled)
    matched = passed >= threshold
    if report_from is not None:
        report_from = pd.Timestamp(report_from).tz_localize(None) \
            if pd.Timestamp(report_from).tzinfo is not None else pd.Timestamp(report_from)
        matched = matched & (i5 >= report_from)

    if not matched.any():
        return None

    hits = list(i5[matched])
    last = hits[-1]
    return RangeMatch(
        symbol=symbol,
        timestamps=hits,
        hit_count=len(hits),
        first=hits[0],
        last=last,
        conditions_passed=int(passed.loc[last]),
        enabled_count=len(enabled),
        price=float(c5.loc[last]),
        rsi_5m=float(rsi5.loc[last]),
        rsi_1h=float(rsi1_aligned.loc[last]),
    )
```

Also add `field` to the existing dataclass import at the top of `strategy.py` if not present — the file already imports `from dataclasses import dataclass, field`, so no change is needed.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_strategy.py -v`
Expected: PASS (all, including the six pre-existing `evaluate` tests)

- [ ] **Step 5: Commit**

```bash
git add stock_scanner/strategy.py tests/test_strategy.py
git commit -m "feat: per-candle range evaluation with adjustable ConditionConfig"
```

---

## Task 4: scan_range

**Files:**
- Modify: `stock_scanner/scanner.py`
- Test: `tests/test_scanner.py`

**Interface:** `scan_range(symbols, smart, resolver, from_dt, to_dt, config, fetcher=fetch_candles, exchange="NSE", progress_cb=None, sleep=time.sleep) -> list[RangeMatch]`.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_scanner.py`:

```python
from datetime import datetime
from zoneinfo import ZoneInfo
from stock_scanner.scanner import scan_range
from stock_scanner.strategy import ConditionConfig

_IST = ZoneInfo("Asia/Kolkata")


def _ts_good_frame(n=60):
    idx = pd.date_range("2026-07-01 09:15", periods=n, freq="5min")
    closes = [float(i) for i in range(1, n + 1)]
    return pd.DataFrame({
        "timestamp": idx.astype(str), "close": closes,
        "open": closes, "high": closes, "low": closes, "volume": [1] * n,
    })


def make_range_fetcher(frame):
    calls = []

    def fetcher(smart, token, exchange, interval, lookback_days=10, *, from_dt=None, to_dt=None):
        calls.append((token, interval, from_dt, to_dt))
        return frame

    fetcher.calls = calls
    return fetcher


def _window():
    return (datetime(2026, 7, 1, tzinfo=_IST), datetime(2026, 7, 8, tzinfo=_IST))


def test_scan_range_skips_unresolved_symbol():
    frm, to = _window()
    results = scan_range(["BADSYM"], smart=object(), resolver=Resolver(),
                         from_dt=frm, to_dt=to, config=ConditionConfig(),
                         fetcher=make_range_fetcher(_ts_good_frame()),
                         sleep=lambda s: None)
    assert results == []


def test_scan_range_reports_progress_for_every_symbol():
    seen = []
    scan_range(["TCS", "INFY"], smart=object(), resolver=Resolver(),
               from_dt=_window()[0], to_dt=_window()[1], config=ConditionConfig(),
               fetcher=make_range_fetcher(_ts_good_frame()),
               progress_cb=lambda i, total: seen.append((i, total)),
               sleep=lambda s: None)
    assert seen == [(1, 2), (2, 2)]


def test_scan_range_survives_fetch_exception():
    def boom(*a, **k):
        raise RuntimeError("api down")
    results = scan_range(["TCS"], smart=object(), resolver=Resolver(),
                         from_dt=_window()[0], to_dt=_window()[1],
                         config=ConditionConfig(), fetcher=boom, sleep=lambda s: None)
    assert results == []


def test_scan_range_fetches_with_warmup_before_from_dt():
    fetcher = make_range_fetcher(_ts_good_frame())
    frm, to = _window()
    scan_range(["TCS"], smart=object(), resolver=Resolver(),
               from_dt=frm, to_dt=to, config=ConditionConfig(),
               fetcher=fetcher, sleep=lambda s: None)
    # fetch window starts strictly before the user's from_dt (warm-up buffer)
    fetched_from = fetcher.calls[0][2]
    assert fetched_from < frm
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_scanner.py::test_scan_range_reports_progress_for_every_symbol -v`
Expected: FAIL with `ImportError: cannot import name 'scan_range'`

- [ ] **Step 3: Write the implementation**

Append to `stock_scanner/scanner.py` (add imports at top: `from datetime import timedelta` and `from .strategy import evaluate_series, ConditionConfig, RangeMatch`):

```python
WARMUP_DAYS = 15  # extra history so EMA50/RSI are valid at the window's start


def scan_range(symbols, smart, resolver, from_dt, to_dt, config,
               fetcher=fetch_candles, exchange: str = "NSE",
               progress_cb=None, sleep=time.sleep) -> list:
    fetch_from = from_dt - timedelta(days=WARMUP_DAYS)
    matches: list = []
    total = len(symbols)
    for i, symbol in enumerate(symbols, 1):
        try:
            token = resolver.resolve(symbol, exchange=exchange)
            if not token:
                log.warning("No token for %s, skipping", symbol)
                continue

            df_5m = fetcher(smart, token, exchange, INTERVALS["5m"],
                            from_dt=fetch_from, to_dt=to_dt)
            sleep(REQUEST_PACE_SEC)
            df_1h = fetcher(smart, token, exchange, INTERVALS["1h"],
                            from_dt=fetch_from, to_dt=to_dt)
            sleep(REQUEST_PACE_SEC)

            if len(df_5m) < MIN_CANDLES or len(df_1h) < MIN_CANDLES:
                log.warning("Too few candles for %s, skipping", symbol)
                continue

            match = evaluate_series(symbol, df_5m, df_1h, config, report_from=from_dt)
            if match is not None:
                matches.append(match)
        except Exception as exc:  # one bad symbol never kills the run
            log.warning("Error scanning %s: %s", symbol, exc)
        finally:
            if progress_cb is not None:
                progress_cb(i, total)
    return matches
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_scanner.py -v`
Expected: PASS (all, including the four pre-existing `scan` tests)

- [ ] **Step 5: Commit**

```bash
git add stock_scanner/scanner.py tests/test_scanner.py
git commit -m "feat: scan_range with warm-up window and progress callback"
```

---

## Task 5: Dashboard pure helpers

**Files:**
- Modify: `stock_scanner/dashboard.py`
- Test: `tests/test_dashboard.py`

Build the three testable helpers before touching `run()`.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_dashboard.py`:

```python
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from stock_scanner.dashboard import (
    clamp_range, range_matches_to_rows, build_condition_config,
)
from stock_scanner.strategy import RangeMatch, ALL_CONDITIONS

_IST = ZoneInfo("Asia/Kolkata")


def test_clamp_range_limits_to_max_days():
    to = date(2026, 7, 30)
    frm = date(2026, 1, 1)  # way more than a month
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
        symbol="TCS",
        timestamps=[datetime(2026, 7, 24, 11, 5)],
        hit_count=3,
        first=datetime(2026, 7, 24, 11, 5),
        last=datetime(2026, 7, 28, 14, 30),
        conditions_passed=6, enabled_count=6,
        price=3910.5, rsi_5m=61.234, rsi_1h=57.8,
    )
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_dashboard.py::test_clamp_range_limits_to_max_days -v`
Expected: FAIL with `ImportError: cannot import name 'clamp_range'`

- [ ] **Step 3: Write the implementation**

Add near the top of `stock_scanner/dashboard.py` (after the existing `results_to_rows` / `available_universes` helpers). Add `from datetime import timedelta` and `from stock_scanner.strategy import ConditionConfig, ALL_CONDITIONS` inside the module (top-level imports are fine here since these are cheap):

```python
from datetime import timedelta
from stock_scanner.strategy import ConditionConfig, ALL_CONDITIONS


def clamp_range(from_dt, to_dt, max_days: int = 31):
    """Cap the requested window to max_days, anchored on to_dt."""
    if (to_dt - from_dt).days > max_days:
        from_dt = to_dt - timedelta(days=max_days)
    return from_dt, to_dt


def build_condition_config(rsi_level, ema_period, enabled_map, min_conditions):
    enabled = frozenset(k for k in ALL_CONDITIONS if enabled_map.get(k))
    return ConditionConfig(
        rsi_level=float(rsi_level),
        ema_period=int(ema_period),
        enabled=enabled,
        min_conditions=min_conditions,
    )


def range_matches_to_rows(matches) -> list[dict]:
    return [
        {
            "Symbol": m.symbol,
            "First matched": m.first.strftime("%d %b %H:%M"),
            "Last matched": m.last.strftime("%d %b %H:%M"),
            "# hits": m.hit_count,
            "Conditions": f"{m.conditions_passed}/{m.enabled_count}",
            "Price": round(m.price, 2),
            "RSI 5m": round(m.rsi_5m, 1),
            "RSI 1h": round(m.rsi_1h, 1),
        }
        for m in matches
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_dashboard.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add stock_scanner/dashboard.py tests/test_dashboard.py
git commit -m "feat: dashboard helpers for range results and condition config"
```

---

## Task 6: Wire up sidebar + Live/Historical tabs

**Files:**
- Modify: `stock_scanner/dashboard.py` (the `run()` function only)

This is the Streamlit entrypoint (`# pragma: no cover`); there is no unit test for `run()` itself — its logic is covered by the helpers in Tasks 1–5. Verification is a manual smoke run in Step 3.

- [ ] **Step 1: Replace `run()`**

Replace the entire `run()` function in `stock_scanner/dashboard.py` with:

```python
def run():  # pragma: no cover - Streamlit entrypoint
    import time
    import pandas as pd
    import streamlit as st

    from stock_scanner.auth import login
    from stock_scanner.cli import market_open
    from stock_scanner.config import Settings, load_universe
    from stock_scanner.data import make_cached_fetcher
    from stock_scanner.instruments import InstrumentMaster
    from stock_scanner.scanner import scan, scan_range
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo

    IST = ZoneInfo("Asia/Kolkata")
    st.set_page_config(page_title="Angel One Scanner", layout="wide")
    st.title("Stock Scanner — Live & Historical")

    # ---- Sidebar: universe, company picker, conditions (shared by both tabs)
    universe = st.sidebar.selectbox("Universe", available_universes())
    all_symbols = load_universe(universe)
    picked = st.sidebar.multiselect(
        "Companies (type to search)", all_symbols, default=all_symbols,
        help="Defaults to every company in the universe. Remove any you don't want.")

    with st.sidebar.expander("Conditions", expanded=False):
        rsi_level = st.number_input("RSI level", min_value=1, max_value=99, value=50)
        ema_period = st.number_input("EMA period", min_value=2, max_value=200, value=50)
        labels = {
            "5m_price": "5m price > EMA", "5m_rsi": "5m RSI cross",
            "5m_macd": "5m MACD > signal", "1h_price": "1h price > EMA",
            "1h_rsi": "1h RSI ≥ level", "1h_macd": "1h MACD > signal",
        }
        enabled_map = {k: st.checkbox(labels[k], value=True, key=f"cond_{k}")
                       for k in ALL_CONDITIONS}
        n_enabled = sum(enabled_map.values()) or 1
        min_conditions = st.slider("Match if at least N conditions pass",
                                   1, n_enabled, n_enabled)

    config = build_condition_config(rsi_level, ema_period, enabled_map, min_conditions)

    def ensure_session():
        if "smart" not in st.session_state:
            with st.spinner("Connecting to Angel One and loading instruments…"):
                _load_secrets_into_env()
                settings = Settings.from_env()
                st.session_state.smart = login(settings)
                st.session_state.instruments = InstrumentMaster.load()

    live_tab, hist_tab = st.tabs(["Live", "Historical"])

    # ---- Live tab -----------------------------------------------------------
    with live_tab:
        if not market_open():
            st.info("Market is closed (09:15–15:30 IST, Mon–Fri). "
                    "Use the **Historical** tab to analyse past data any time.")
        else:
            auto = st.checkbox("Auto-refresh while market is open", value=False)
            interval = st.number_input("Refresh (sec)", min_value=30, value=300, step=30)
            if auto or st.button("Scan now (live)"):
                ensure_session()
                with st.spinner(f"Scanning {universe}…"):
                    results = scan(picked, st.session_state.smart,
                                   st.session_state.instruments)
                rows = results_to_rows(results)
                st.caption(f"{len(rows)} match(es) of {len(picked)} scanned")
                st.dataframe(pd.DataFrame(rows), use_container_width=True)
                if auto:
                    time.sleep(interval)
                    st.rerun()

    # ---- Historical tab -----------------------------------------------------
    with hist_tab:
        today = datetime.now(IST).date()
        col1, col2 = st.columns(2)
        from_d = col1.date_input("From", value=today - timedelta(days=7))
        to_d = col2.date_input("To", value=today)
        quick = st.radio("Quick range", ["Custom", "Last 1 week", "Last 1 month"],
                         horizontal=True, index=0)
        if quick == "Last 1 week":
            from_d, to_d = today - timedelta(days=7), today
        elif quick == "Last 1 month":
            from_d, to_d = today - timedelta(days=30), today

        from_d, to_d = clamp_range(from_d, to_d, max_days=31)

        if st.button("Scan history", type="primary"):
            if not picked:
                st.warning("Pick at least one company in the sidebar.")
            else:
                ensure_session()
                from_dt = datetime.combine(from_d, datetime.min.time(), tzinfo=IST)
                to_dt = datetime.combine(to_d, datetime.max.time(), tzinfo=IST)
                cache = st.session_state.setdefault("candle_cache", {})
                fetcher = make_cached_fetcher(cache)
                bar = st.progress(0.0, text="Starting…")

                def progress(i, total):
                    bar.progress(i / total, text=f"Scanning {i}/{total}…")

                matches = scan_range(
                    picked, st.session_state.smart, st.session_state.instruments,
                    from_dt=from_dt, to_dt=to_dt, config=config,
                    fetcher=fetcher, progress_cb=progress)
                bar.empty()
                st.session_state.hist_matches = matches
                st.session_state.hist_summary = (
                    f"{len(matches)} share(s) matched of {len(picked)} scanned · "
                    f"{from_d:%d %b}–{to_d:%d %b} · "
                    f"RSI≥{rsi_level}, EMA{ema_period}, "
                    f"{min_conditions}/{n_enabled}")

        if st.session_state.get("hist_matches") is not None:
            matches = st.session_state.hist_matches
            st.caption(st.session_state.get("hist_summary", ""))
            if not matches:
                st.info("No shares met these conditions in this window — "
                        "try widening the range or lowering the N-of conditions.")
            else:
                rows = range_matches_to_rows(matches)
                df = pd.DataFrame(rows)
                st.dataframe(df, use_container_width=True)
                st.download_button("Download CSV", df.to_csv(index=False),
                                   file_name="scanner_matches.csv", mime="text/csv")
                sym = st.selectbox("Inspect a share's matching times",
                                   [m.symbol for m in matches])
                chosen = next(m for m in matches if m.symbol == sym)
                st.write([t.strftime("%d %b %H:%M") for t in chosen.timestamps])
```

- [ ] **Step 2: Run the full test suite (nothing should regress)**

Run: `python -m pytest -v`
Expected: PASS (all tests green)

- [ ] **Step 3: Manual smoke run**

Run: `python -m streamlit run stock_scanner/dashboard.py`
Expected in the browser:
- App loads instantly even when the market is closed (no spinner/login yet).
- Sidebar shows Universe, Companies multiselect, and a Conditions expander.
- **Live** tab: off-hours shows the "market closed" info; no crash.
- **Historical** tab: pick "Last 1 week", click **Scan history** → login/instrument spinner runs once, a progress bar advances, then a results table (or the friendly empty-state) appears with a Download CSV button.

Note: this step needs valid Angel One credentials in `.env` (or Streamlit secrets). If unavailable, confirm the pre-login UI (sidebar + tabs render, market-closed message) and that clicking Scan shows a clear credentials error rather than a crash.

- [ ] **Step 4: Commit**

```bash
git add stock_scanner/dashboard.py
git commit -m "feat: 24x7 dashboard with Live/Historical tabs and company filter"
```

---

## Task 7: Full verification & README note

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Run the entire suite**

Run: `python -m pytest -v`
Expected: PASS — all tests, including the pre-existing ones for `evaluate`, `scan`, `fetch_candles`, and dashboard helpers.

- [ ] **Step 2: Add a short usage note to README**

Add a section to `README.md` documenting the Historical tab:

```markdown
## Historical scan

The dashboard works 24×7. Open the **Historical** tab, pick a date range
(up to 1 month), choose companies and conditions in the sidebar, and click
**Scan history** to list every share that met the conditions in that window,
with the times it matched. Results can be downloaded as CSV.
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: document the historical scan feature"
```

---

## Self-Review Notes (author checklist — already applied)

- **Spec coverage:** 24×7 (Task 6 removes the block) · date-range history (Tasks 1,3,4,6) · company preset+search (Task 6 sidebar) · adjustable conditions (Tasks 3,5,6) · scan button + progress bar (Task 6) · no DB / ≤1 month cap (Task 5 `clamp_range`, Task 4 warm-up, in-session cache Task 2) · one-row-per-share + CSV + inspect (Tasks 5,6) · empty/edge states (Task 6). ✅
- **Deviation from spec:** chunking dropped (YAGNI — 1-month cap + warm-up fits one request); recorded in File Structure and Future Work.
- **Type consistency:** `ConditionConfig`, `RangeMatch`, `evaluate_series`, `scan_range`, `make_cached_fetcher`, `clamp_range`, `build_condition_config`, `range_matches_to_rows`, and the `ALL_CONDITIONS` keys are used identically across tasks.

## Future Work (out of scope)

- Chunked fetching for windows beyond a single SmartAPI request.
- Persisted results DB + scheduled daily post-close scan.
- Named condition presets; candlestick charts with indicator overlays.
- Keeping the hosted Streamlit URL awake 24×7.
