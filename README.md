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

## Bullish breakout
The **Bullish Breakout** tab lists the shares where all six of these hold on
the same 5-minute candle of a trading day: close above the previous day's
high, close above the high of the day's first (09:15) candle,
EMA10 > EMA20 > EMA50, ADX above 25, close above VWAP, and volume at least
1.5× the average of the previous 20 candles. ADX level and volume settings are
adjustable on the tab.

## Real-time alerts (cloud server)
A background worker runs the breakout scan right after every 5-minute candle
closes (09:20–15:30 IST, Mon–Fri), using closed candles only, and saves each
new signal. The **🔔 Notifications** tab shows them and pops up new ones,
checking every 30 seconds.

The worker and the dashboard share one alert database, so both run on the
same server (not Streamlit Cloud):

1. Create a small Ubuntu 22.04/24.04 server with any cloud provider.
2. On it: `git clone` this repo, `cd` into it, `cp .env.example .env` and fill
   in `.env` — Angel credentials, `ALERT_UNIVERSE`, and a strong
   `DASHBOARD_PASSWORD`.
3. `bash deploy/setup.sh`
4. Open port 8501 in the provider's firewall, then visit
   `http://<server-ip>:8501`.

Both programs restart by themselves after a crash or reboot. Worker log:
`journalctl -u scanner-worker -f`. A scan takes about 1 second per share, so
keep `ALERT_UNIVERSE` to ~250 shares or fewer for alerts within one candle.

### Telegram alerts (optional)
The worker can also message you on Telegram for every new breakout, so alerts
reach your phone even when the dashboard is closed.

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token.
2. Open your new bot and press **Start**.
3. Put `TELEGRAM_BOT_TOKEN=<token>` in `.env`, then run
   `python -m stock_scanner.telegram` — it prints your chat id.
4. Add `TELEGRAM_CHAT_ID=<id>` to `.env` and run the same command again; a
   test message arrives. Restart the worker to switch alerts on.

To alert more people, either add the bot to a Telegram **group** (or as an
admin of a **channel**), or have each person press Start in the bot. Run
`python -m stock_scanner.telegram` again: it lists every chat it can see with
its id. Put all the ids in `TELEGRAM_CHAT_ID`, separated by commas
(e.g. `TELEGRAM_CHAT_ID=8594058821,-1001234567890`), and restart the worker.

Only signals from the last 10 minutes are sent, so a worker restart mid-day
doesn't resend the morning's alerts (they still appear in the Notifications
tab).

## Test
```
.venv\Scripts\python -m pytest -v
```

## Disclaimer
For research/education. Not investment advice. Verify signals before trading.
