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
Dashboard (local or Streamlit Cloud — main file is `streamlit_app.py`):
```
.venv\Scripts\streamlit run streamlit_app.py
```

## Universes
CSV files in `universes/`, one column with a `symbol` header. Shipped:
`nifty50`, `niftymidcap150`, `niftysmallcap100`, `niftysmallcap250`,
`niftymidsmallcap400`, `nifty500`, `fno`, `custom`.

Pick one in the sidebar **Universe** dropdown; its companies are listed
underneath (with a search box) and every one is scanned by default — remove
any you don't want in the **Companies** box.

Refresh the index lists from NSE / Angel One at any time:
```
.venv\Scripts\python scripts\build_universes.py
.venv\Scripts\python scripts\build_universes.py --only niftysmallcap100
```

## Historical scan
The dashboard works 24×7. Open the **Historical** tab, pick a date range
(up to 1 month), choose companies and conditions in the sidebar, and click
**Scan history** to list every share that met the conditions in that window,
with the times it matched. Results can be downloaded as CSV. The **Live** tab
keeps the original auto-refreshing scan for market hours.

## Seeing which conditions matched
Both tabs show a ✅/❌ column per condition, so a result is never just a
yes/no — you can see exactly which rules a share passed and which it failed
(➖ means the condition is switched off in the sidebar).

- Tick **"Also list shares that did NOT match (and why)"** (Historical) or
  **"Show non-matching shares too"** (Live) to keep the rejected shares in the
  table instead of hiding them.
- The Historical tab ranks **the conditions that blocked the most shares**, so
  you know which one to loosen or untick.
- Pick any share under **Condition-by-condition breakdown** to see each rule in
  plain English, whether it held, and on how many 5-minute candles of the
  window it held on its own — a near-zero count is your bottleneck.

Hover any condition checkbox in the sidebar for the rule it applies, written
out with your current RSI level and EMA period.

## Test
```
.venv\Scripts\python -m pytest -v
```

## Disclaimer
For research/education. Not investment advice. Verify signals before trading.
