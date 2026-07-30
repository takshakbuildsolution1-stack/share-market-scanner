# Historical Scanner Portal — Design

**Date:** 2026-07-30
**Status:** Approved (pending spec review)

## Problem

The scanner today only works during market hours (09:15–15:30 IST, Mon–Fri). Outside
that window the Streamlit dashboard shows a "market closed" warning and blocks the
entire app (`dashboard.py:69`). There is no way to:

- browse history and see which shares met the strategy conditions on past dates,
- pick a date/month range or choose specific companies,
- adjust the indicator conditions,
- run a scan on demand.

The goal is a 24×7, user-friendly portal that keeps the existing live scanner and
adds an on-demand **Historical** scan.

## Goals

- App is usable 24×7 — no hard market-hours block.
- Pick a **date/month range** (capped at 1 month) and see the **share names that met
  all (or X-of-N) conditions**, with **when** they matched.
- Choose companies from **preset lists (Nifty50 / Nifty500 / F&O) plus type-search**
  to add/remove individual names.
- **Adjustable conditions**: RSI level, EMA period, toggle each of the 6 conditions,
  and a "match if at least X of N" rule.
- On-demand **Scan** button with a **progress bar**.
- No database — compute each scan live; bound history to keep it fast.

## Non-Goals

- Persistent storage / database of results.
- Automatic scheduled scans (always-on worker).
- Backtesting with P&L / returns simulation.
- Keeping the deployed Streamlit URL awake 24×7 (infra concern, separate).

## Approach

**Approach A — two tabs in one app** (chosen over a single-page mode toggle and a
multipage `pages/` app). One Streamlit app with a shared sidebar (universe, company
search, condition controls) and two tabs: **Live** (existing auto-scan, runs when the
market is open) and **Historical** (new on-demand range scan). Least disruption,
shares state, clean path to add more features later.

## Architecture

### UI (dashboard.py)

**Sidebar (shared by both tabs):**
- Universe dropdown: Nifty50 / Nifty500 / F&O (from existing `available_universes()`).
- Company multiselect with type-search; default = all symbols in the universe.
  "Select all / clear" helpers.
- Conditions expander:
  - RSI level slider (default 50).
  - EMA period number input (default 50).
  - Six on/off toggles: 5m & 1h × {price>EMA, RSI, MACD>signal}.
  - "Match if at least X of the enabled conditions pass" slider (default = all enabled).

**Tab 1 — Live** (unchanged behavior):
- Auto-refreshing scan when the market is open (existing `scan()` + `market_open()`).
- When closed: a small note + pointer to the Historical tab. Does **not** block the app.

**Tab 2 — Historical** (new):
- From / To date pickers + quick buttons ("Last 1 week", "Last 1 month").
- **Scan** button — nothing runs until clicked.
- Progress bar with a live counter (e.g. "120/500") during the scan.
- Results table (see Output).

### Backend

**1. `data.fetch_candles` — explicit window + chunking.**
Add optional `from_dt` / `to_dt` params. When omitted, fall back to the current
now-minus-`lookback_days` behavior (Live path unchanged). For large windows the 5m
history is fetched in chunks and concatenated (Angel limits candles per request). A
small in-session cache keyed by `(symbol, interval, from_dt, to_dt)` avoids
re-fetching the same candles when only condition sliders change.

**2. `strategy.evaluate_series` — per-candle range evaluation.**
Today `evaluate()` only inspects the last candle (`.iloc[-1]`). Add
`evaluate_series()` that computes each enabled condition as a boolean series across
every candle in the window (vectorized), applies the "X of N" rule per candle, and
returns the timestamps where the rule holds. Existing `evaluate()` remains for the
Live tab (it is the last-row case of the same logic) so both share one source of truth.

**3. `ConditionConfig` + `scanner.scan_range`.**
- `ConditionConfig`: `rsi_level`, `ema_period`, the set of enabled conditions, and
  `min_conditions` (the X in "X of N"). Built from the sidebar controls.
- `scan_range(symbols, smart, resolver, from_dt, to_dt, config, progress_cb)`:
  loops selected symbols, fetches candles for the window, calls `evaluate_series`,
  collects every `(symbol, timestamp)` match. Calls `progress_cb` after each symbol.
  Keeps "one bad symbol never kills the run" and the ~3 req/sec pacing.
- Live tab keeps calling existing `scan()`; Historical tab calls `scan_range()`.

## Data Flow (Historical)

1. User sets universe + company selection + conditions in the sidebar.
2. User sets From/To dates and clicks **Scan**.
3. App ensures login + instrument master are loaded (once per session, lazily).
4. `scan_range` iterates symbols → `fetch_candles(window)` → `evaluate_series` →
   collect matches; `progress_cb` drives the bar.
5. Matches collapsed to one row per share; table + CSV rendered.

## Output — Historical results

One row per matched share (multiple matching candles collapsed):

| Symbol | First matched | Last matched | # of hits | Conditions passed | Price | RSI 5m | RSI 1h |

- Sortable by any column.
- "Conditions passed" shows how many enabled conditions were met (reveals near-misses
  under X-of-N).
- Expand a row → exact matching timestamps for that share.
- Download CSV of the full result set.
- Caption summarizing the run, e.g.
  "12 shares matched out of 500 scanned · 24 Jul–30 Jul · RSI≥50, EMA50, 6/6".

**Empty/edge states:**
- No matches → "No shares met these conditions in this window — try widening the
  range or lowering X-of-N."
- Market closed on Live tab → gentle redirect to Historical.

## Limits & Error Handling

- Date range capped at 1 month; larger picks are clamped with a note.
- Progress bar + per-symbol counter for responsiveness.
- In-session candle cache → changing a condition slider re-filters instantly without
  re-hitting the API.
- Respect existing ~3 req/sec pacing; large 5m windows fetched in chunks.
- One bad symbol is logged and skipped; caption notes "N skipped".
- Login / instrument-master load once per session, lazily, only when a scan runs — so
  opening the app off-hours costs nothing.
- Missing/invalid Angel credentials → clear inline error, not a crash.
- Empty candle data for a symbol → skipped, not an exception.

## Testing

- `evaluate_series`: unit tests on synthetic candle frames — flags the right
  timestamps; "X of N" counts correctly; respects enabled/disabled conditions.
- `fetch_candles`: from/to window construction and chunking with a fake `smart`
  client (no network); cache hit avoids a second fetch.
- `scan_range`: fake fetcher — one-row-per-symbol collapse, progress callbacks,
  skip-on-error.
- All existing tests stay green (Live path unchanged).

## Out of Scope / Future

- Persisted results DB and scheduled daily scans (revisit if repeated scans get
  tedious).
- Named condition presets.
- Charts per symbol (candlestick + indicator overlays).
- Keeping the hosted URL awake 24×7.
