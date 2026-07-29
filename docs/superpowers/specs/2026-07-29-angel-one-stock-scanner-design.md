# Angel One Live Stock Scanner — Design

**Date:** 2026-07-29
**Status:** Approved (design)
**Language:** Python

## 1. Purpose

Build a live, auto-refreshing scanner that identifies stocks meeting a
multi-timeframe technical setup using Angel One SmartAPI live data. The scanner
checks three conditions on both the 5-minute and 1-hour timeframes and surfaces
matching symbols in a console table (CLI) and a Streamlit dashboard.

## 2. Strategy Definition (the exact rules)

A stock is a **match** when ALL of the following hold:

| # | Condition | 5-minute timeframe | 1-hour timeframe |
|---|-----------|--------------------|------------------|
| 1 | Trend  | Price > EMA(50) | Price > EMA(50) |
| 2 | Momentum (RSI 14) | **Fresh crossover above 50** (prev bar RSI < 50, current bar RSI ≥ 50) | RSI ≥ 50 (state) |
| 3 | MACD (12/26/9) | MACD line > signal line | MACD line > signal line |

Notes:
- "Price" = close of the most recent (latest) candle on that timeframe.
- The RSI rule is intentionally asymmetric: the 5-min crossover is the **trigger**,
  the 1-hr `RSI ≥ 50` is a **confirmation**. This yields a realistic hit rate
  versus requiring a simultaneous fresh crossover on both timeframes.
- All indicators evaluated on the latest **closed** candle.

## 3. Stock Universe (user-selectable at run time)

- Nifty 50
- Nifty 500
- F&O stocks
- Custom watchlist (user-provided CSV of symbols)

Each universe is a CSV in `universes/` listing trading symbols. The scanner
resolves each symbol to its Angel One instrument token via the scrip master.

## 4. Architecture

Single Python package with view/engine separation so CLI and dashboard share
one scanning engine (no trading logic duplicated).

```
stock_scanner/
  config.py         # settings + .env credential loading + universe selection
  auth.py           # SmartAPI login via TOTP, session/token management
  instruments.py    # download & cache scrip master; symbol -> token mapping
  data.py           # fetch historical candles (5m, 1h) with rate-limit throttle
  indicators.py     # EMA50, RSI14, MACD(12,26,9) as pure DataFrame functions
  strategy.py       # the 3 conditions + both-timeframe logic -> match result
  scanner.py        # orchestration: iterate universe, collect match results
  cli.py            # console live scanner (refreshing table)
  dashboard.py      # Streamlit app over the same scanner engine
.env.example        # template for credentials (real .env is gitignored)
universes/          # nifty50.csv, nifty500.csv, fno.csv, custom.csv
tests/              # unit tests for indicators + strategy
```

`scanner.py` returns a plain list of match-result objects. `cli.py` and
`dashboard.py` are two views over that list.

## 5. Data Flow (one scan cycle)

1. `auth` logs in via SmartAPI + TOTP → session tokens.
2. `instruments` loads cached scrip master, resolves each symbol → token.
3. For each symbol, `data` fetches ~last 100 candles at **5m** and at **1h**
   (enough history for EMA50/MACD warm-up), throttled for rate limits.
4. `indicators` computes EMA50, RSI14, MACD for each timeframe DataFrame.
5. `strategy` evaluates the table in §2 → boolean match (+ indicator values).
6. `scanner` collects all matches.
7. Active view (CLI table / Streamlit) renders matches, then waits the
   configured interval and repeats.

## 6. Rate Limiting (primary real-world constraint)

SmartAPI's historical-candle endpoint is throttled (~3 req/sec with daily caps).
A Nifty 500 scan = 500 symbols × 2 timeframes = 1000 calls/cycle, so a naive
loop gets blocked. Handled by:

- A throttled request pace (sleep between calls to stay under the per-second cap).
- Retry-with-exponential-backoff on HTTP 429 / rate-limit responses.
- Per-cycle pacing so a full large-universe scan spreads out cleanly.
- Configurable scan interval (default 5 min, aligned to 5-minute candle closes).
- Small universes (Nifty 50) complete in a few seconds.

## 7. Configuration

- Credentials in `.env` (gitignored): API key, client code, PIN, TOTP secret.
  `.env.example` documents the required keys.
- Runtime settings (universe choice, scan interval, timeframes) via CLI args /
  dashboard controls, defaulting from `config.py`.

## 8. Error Handling

- **Auth / token expiry:** detect session errors, auto re-login once, then surface.
- **Missing or too-short candle data:** skip the symbol, log it, continue the
  cycle (one bad symbol never kills the scan).
- **Rate-limit (429):** backoff and retry per §6.
- **Market-hours guard:** scanner only runs 09:15–15:30 IST; outside that it
  reports market-closed rather than hammering the API.

## 9. Testing Strategy

- **Indicators (TDD):** unit tests with known input series → verified EMA50,
  RSI14, MACD outputs. This is the highest-bug-risk area.
- **Strategy:** unit tests with hand-built DataFrames covering each condition,
  the both-timeframe combination, and the 5-min crossover edge case
  (prev < 50, current ≥ 50).
- **Data/auth:** mocked SmartAPI responses; no live calls in tests.

## 10. Out of Scope (YAGNI for now)

- Order placement / actual trading (scanner only).
- Backtesting engine.
- Persistent database of signals (in-memory per session; can add later).
- Streamlit dashboard is included, but auth/multi-user hosting is not.

## 11. Prerequisite / Setup Task

User has an Angel One account but no SmartAPI key yet. First implementation
step includes guiding creation of a SmartAPI app at smartapi.angelbroking.com
to obtain: API key, and enabling TOTP (for automated login). Client code and
PIN are the existing account credentials.
