# Make this file work whether it is imported as a package submodule OR run
# directly as a top-level script (how Streamlit Cloud executes the main file).
# When run directly it has no parent package, so we add the repo root to
# sys.path and use absolute imports.
import os as _os
import sys as _sys
from datetime import timedelta

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from stock_scanner.strategy import (
    ConditionConfig, ALL_CONDITIONS, live_condition_states,
)
from stock_scanner.breakout import BreakoutConfig, BREAKOUT_CONDITIONS

# ---------------------------------------------------------------------------
# Condition reporting: names, plain-English rules and pass/fail marks so the
# user can see WHICH conditions matched and which did not, not just a verdict.
# ---------------------------------------------------------------------------
CONDITION_LABELS = {
    "5m_price": "5m price > EMA",
    "5m_rsi": "5m RSI cross",
    "5m_macd": "5m MACD > signal",
    "1h_price": "1h price > EMA",
    "1h_rsi": "1h RSI ≥ level",
    "1h_macd": "1h MACD > signal",
}

PASS_MARK = "✅"
FAIL_MARK = "❌"
OFF_MARK = "➖"
UNKNOWN_MARK = "—"

LEGEND = (f"{PASS_MARK} condition passed · {FAIL_MARK} condition failed · "
          f"{OFF_MARK} condition switched off in the sidebar")


def condition_label(key: str) -> str:
    return CONDITION_LABELS.get(key, key)


def mark(flag) -> str:
    """✅ / ❌ for a known pass/fail, — when it was never measured."""
    if flag is None:
        return UNKNOWN_MARK
    return PASS_MARK if flag else FAIL_MARK


def condition_rules(config) -> dict:
    """Each condition spelled out in plain English, with the live numbers in it."""
    level = f"{float(config.rsi_level):g}"
    n = int(config.ema_period)
    return {
        "5m_price": f"5-minute close is above its EMA{n}",
        "5m_rsi": f"5-minute RSI crossed up through {level} on that candle",
        "5m_macd": "5-minute MACD line is above its signal line",
        "1h_price": f"1-hour close is above its EMA{n}",
        "1h_rsi": f"1-hour RSI is at or above {level}",
        "1h_macd": "1-hour MACD line is above its signal line",
    }


def condition_columns(states, enabled=None) -> dict:
    """One ✅/❌/➖ column per condition, ready to widen a results table with."""
    states = states or {}
    return {
        condition_label(key): (OFF_MARK if enabled is not None and key not in enabled
                               else mark(states.get(key)))
        for key in ALL_CONDITIONS
    }


def condition_breakdown_rows(match, config) -> list[dict]:
    """Per-condition detail for one share: the rule, whether it is in use,
    whether it held at the reported candle, and how often it held overall."""
    rules = condition_rules(config)
    total = match.window_candles
    rows = []
    for key in ALL_CONDITIONS:
        in_use = key in config.enabled
        state = match.condition_states.get(key)
        hits = match.condition_hits.get(key)
        rows.append({
            "Condition": condition_label(key),
            "What it means": rules[key],
            "Used?": "yes" if in_use else "no",
            "Result": mark(state) if in_use else f"{OFF_MARK} not used",
            "Held on": (f"{hits} of {total} candles"
                        if hits is not None and total else UNKNOWN_MARK),
        })
    return rows


def blocking_conditions(match, config) -> list[str]:
    """The in-use conditions that failed at the reported candle."""
    return [condition_label(k) for k in ALL_CONDITIONS
            if k in config.enabled and match.condition_states.get(k) is False]


def blocker_summary(matches, config) -> list[dict]:
    """Across the non-matching shares, how often each condition was the one
    standing in the way — points straight at the condition to loosen."""
    misses = [m for m in matches if not m.matched]
    counts = {}
    for m in misses:
        for label in blocking_conditions(m, config):
            counts[label] = counts.get(label, 0) + 1
    return [{"Condition": label, "Blocked": counts[label],
             "Share of non-matches": f"{counts[label] / len(misses):.0%}"}
            for label in sorted(counts, key=counts.get, reverse=True)]


def results_to_rows(results, matched_only: bool = True) -> list[dict]:
    rows = []
    for r in results:
        if matched_only and not r.matched:
            continue
        row = {
            "Symbol": r.symbol,
            "Match": mark(r.matched),
            "Price 5m": r.price_5m,
            "RSI 5m": round(r.rsi_5m, 1),
            "RSI 1h": round(r.rsi_1h, 1),
        }
        row.update(condition_columns(live_condition_states(r)))
        rows.append(row)
    return rows


# Human-readable names for the universe dropdown. The key order is also the
# order they are offered in (small index -> broad index -> everything else).
UNIVERSE_LABELS = {
    "nifty50": "Nifty 50",
    "niftymidcap150": "Nifty Midcap 150",
    "niftysmallcap100": "Nifty Smallcap 100",
    "niftysmallcap250": "Nifty Smallcap 250",
    "niftymidsmallcap400": "Nifty MidSmallcap 400",
    "nifty500": "Nifty 500",
    "fno": "F&O stocks",
    "custom": "Custom list",
}


def universe_label(name: str) -> str:
    return UNIVERSE_LABELS.get(name, name)


def available_universes() -> list[str]:
    """Universes that have a CSV on disk, known ones first in curated order."""
    from stock_scanner.config import UNIVERSE_DIR

    found = {p.stem for p in UNIVERSE_DIR.glob("*.csv")}
    known = [n for n in UNIVERSE_LABELS if n in found]
    return known + sorted(found - set(known))


def filter_symbols(symbols, query: str) -> list[str]:
    """Case-insensitive substring search over a symbol list."""
    q = (query or "").strip().upper()
    return [s for s in symbols if q in s] if q else list(symbols)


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


def range_matches_to_rows(matches, enabled=None) -> list[dict]:
    rows = []
    for m in matches:
        row = {
            "Symbol": m.symbol,
            "Match": mark(m.matched),
            "First matched": m.first.strftime("%d %b %H:%M") if m.matched else UNKNOWN_MARK,
            "Last matched": m.last.strftime("%d %b %H:%M") if m.matched else UNKNOWN_MARK,
            "# hits": m.hit_count,
            "Conditions": f"{m.conditions_passed}/{m.enabled_count}",
            "Price": round(m.price, 2),
            "RSI 5m": round(m.rsi_5m, 1),
            "RSI 1h": round(m.rsi_1h, 1),
        }
        row.update(condition_columns(m.condition_states, enabled))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Bullish breakout tab
# ---------------------------------------------------------------------------
BREAKOUT_LABELS = {
    "pdh": "Above PDH",
    "first_candle": "Above 1st candle high",
    "ema": "EMA 10>20>50",
    "adx": "ADX strong",
    "vwap": "Above VWAP",
    "volume": "Volume spike",
}


def breakout_rules(config) -> dict:
    """Each breakout condition in plain English, with the live numbers in it."""
    return {
        "pdh": "5-minute close is above the previous day's high",
        "first_candle": "5-minute close is above the high of today's first "
                        "5-minute candle (09:15)",
        "ema": f"EMA{config.ema_fast} > EMA{config.ema_mid} > "
               f"EMA{config.ema_slow} on 5-minute candles",
        "adx": f"ADX({config.adx_period}) is above {float(config.adx_level):g}",
        "vwap": "5-minute close is above today's VWAP",
        "volume": f"candle volume is at least {float(config.volume_mult):g}x the "
                  f"average of the previous {config.volume_avg_period} candles",
    }


def breakout_rows(results) -> list[dict]:
    rows = []
    for r in results:
        row = {
            "Symbol": r.symbol,
            "Signal": mark(r.matched),
            "Live now": "🔔" if r.signal_on_latest else "",
            "First signal": r.signals[0].strftime("%H:%M") if r.signals else UNKNOWN_MARK,
            "Last signal": r.signals[-1].strftime("%H:%M") if r.signals else UNKNOWN_MARK,
            "# signals": len(r.signals),
            "Price": round(r.price, 2),
            "PDH": round(r.pdh, 2),
            "1st candle high": round(r.first_high, 2),
            "VWAP": round(r.vwap, 2),
            "ADX": round(r.adx, 1),
            "Volume x avg": round(r.volume_ratio, 2),
        }
        row.update({BREAKOUT_LABELS[k]: mark(r.condition_states.get(k))
                    for k in BREAKOUT_CONDITIONS})
        rows.append(row)
    return rows


def breakout_blockers(results) -> list[dict]:
    """How many non-breakout shares each condition was failing for."""
    misses = [r for r in results if not r.matched]
    counts = {BREAKOUT_LABELS[k]: sum(1 for r in misses
                                      if r.condition_states.get(k) is False)
              for k in BREAKOUT_CONDITIONS}
    return [{"Condition": label, "Blocked": n}
            for label, n in sorted(counts.items(), key=lambda kv: -kv[1]) if n]


def new_breakout_alerts(results, seen) -> list:
    """Signals not alerted on before. `seen` (a set of (symbol, time)) is
    updated in place so each signal candle alerts exactly once."""
    fresh = []
    for r in results:
        for ts in r.signals:
            if (r.symbol, ts) not in seen:
                seen.add((r.symbol, ts))
                fresh.append((r.symbol, ts, r))
    return fresh


# ---------------------------------------------------------------------------
# Notifications tab (alerts raised by the background worker)
# ---------------------------------------------------------------------------
# No heartbeat for this long => the worker is not running.
WORKER_STALE = timedelta(minutes=15)


def notification_rows(alerts) -> list[dict]:
    return [{
        "Time": a["candle"][11:16],
        "Symbol": a["symbol"],
        "Price": round(a["price"], 2),
        "PDH": round(a["pdh"], 2),
        "1st candle high": round(a["first_high"], 2),
        "VWAP": round(a["vwap"], 2),
        "ADX": round(a["adx"], 1),
        "Volume x avg": round(a["volume_ratio"], 2),
        "Alerted at": a["created_at"][11:19],
    } for a in alerts]


def worker_health(status: dict, now) -> tuple[str, str]:
    """('ok' | 'warning' | 'error', message) describing the background worker.
    `now` is a tz-naive IST datetime."""
    from datetime import datetime

    if not status:
        return ("warning", "The background scanner has never run on this "
                           "server, so no alerts will arrive. See README → "
                           "'Real-time alerts' to start it.")
    beat = status.get("heartbeat") or status.get("last_scan")
    if beat and now - datetime.strptime(beat, "%Y-%m-%d %H:%M:%S") > WORKER_STALE:
        return ("error", f"The background scanner looks stopped — last sign "
                         f"of life {beat} IST.")
    if status.get("state") == "error":
        return ("error", f"The last scan failed at {status.get('last_error')}: "
                         f"{status.get('error')}. It retries at the next candle.")
    parts = [f"Background scanner running on {status.get('universe', '?')} "
             f"({status.get('symbols', '?')} shares)."]
    if status.get("last_scan"):
        parts.append(f"Last scan {status['last_scan'][11:16]} IST "
                     f"({status.get('scan_seconds', '?')}s, "
                     f"{status.get('with_data', '?')} with data).")
    if status.get("next_scan"):
        parts.append(f"Next scan {status['next_scan'][:16]} IST.")
    if status.get("telegram"):
        parts.append(f"Telegram alerts {status['telegram']}.")
    return ("ok", " ".join(parts))


def _load_secrets_into_env() -> None:
    """Bridge Streamlit Cloud 'Secrets' into env vars for Settings.from_env().

    On Streamlit Cloud credentials live in st.secrets, not the environment.
    Locally there is no secrets.toml, so this is a no-op and the .env file
    (loaded by config) is used instead.
    """
    import streamlit as st

    keys = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN",
            "ANGEL_TOTP_SECRET", "SCAN_INTERVAL_SEC", "DASHBOARD_PASSWORD")
    try:
        for key in keys:
            if key in st.secrets:
                _os.environ[key] = str(st.secrets[key])
    except Exception:
        pass  # no secrets configured (local run) -> fall back to .env


def run():  # pragma: no cover - Streamlit entrypoint
    import time
    import pandas as pd
    import streamlit as st

    from stock_scanner.auth import login
    from stock_scanner.cli import market_open
    from stock_scanner.config import Settings, load_universe
    from stock_scanner.data import make_cached_fetcher
    from stock_scanner.instruments import InstrumentMaster
    from stock_scanner.scanner import scan, scan_range, scan_breakout
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    IST = ZoneInfo("Asia/Kolkata")
    st.set_page_config(page_title="Angel One Scanner", layout="wide")

    # On a self-hosted server the page is reachable by anyone with the address,
    # so DASHBOARD_PASSWORD (if set) must be entered before anything loads.
    _load_secrets_into_env()
    password = _os.environ.get("DASHBOARD_PASSWORD")
    if password and not st.session_state.get("authed"):
        import hmac
        entered = st.text_input("Password", type="password")
        if entered and hmac.compare_digest(entered, password):
            st.session_state.authed = True
            st.rerun()
        if entered:
            st.error("Wrong password.")
        st.stop()
    st.title("Stock Scanner — Live & Historical")

    # ---- Sidebar: universe, company picker, conditions (shared by both tabs)
    universe = st.sidebar.selectbox("Universe", available_universes(),
                                    format_func=universe_label)
    all_symbols = load_universe(universe)
    picked = st.sidebar.multiselect(
        "Companies (type to search)", all_symbols, default=all_symbols,
        help="Defaults to every company in the universe. Remove any you don't want.")

    # Companies in the chosen universe, listed for reference.
    st.sidebar.markdown(
        f"**{universe_label(universe)} — {len(picked)} of "
        f"{len(all_symbols)} selected**")
    query = st.sidebar.text_input("Find a company", key=f"find_{universe}",
                                  placeholder="e.g. TATA")
    shown = filter_symbols(picked, query)
    st.sidebar.dataframe(pd.DataFrame({"Symbol": shown}), hide_index=True,
                         use_container_width=True, height=260)
    if query and not shown:
        st.sidebar.caption("No selected company matches that search.")

    with st.sidebar.expander("Conditions", expanded=False):
        rsi_level = st.number_input("RSI level", min_value=1, max_value=99, value=50)
        ema_period = st.number_input("EMA period", min_value=2, max_value=200, value=50)
        # Spell out what each checkbox actually tests, using the numbers above.
        rules = condition_rules(ConditionConfig(rsi_level=float(rsi_level),
                                                ema_period=int(ema_period)))
        enabled_map = {k: st.checkbox(condition_label(k), value=True,
                                      key=f"cond_{k}", help=rules[k])
                       for k in ALL_CONDITIONS}
        n_enabled = sum(enabled_map.values()) or 1
        min_conditions = st.slider("Match if at least N conditions pass",
                                   1, n_enabled, n_enabled)
        st.caption("A share matches when at least this many of the ticked "
                   "conditions hold on the same 5-minute candle.")

    config = build_condition_config(rsi_level, ema_period, enabled_map, min_conditions)

    def ensure_session():
        if "smart" not in st.session_state:
            with st.spinner("Connecting to Angel One and loading instruments…"):
                _load_secrets_into_env()
                required = ["ANGEL_API_KEY", "ANGEL_CLIENT_CODE",
                            "ANGEL_PIN", "ANGEL_TOTP_SECRET"]
                missing = [k for k in required if not _os.environ.get(k)]
                if missing:
                    st.error(
                        "**Angel One credentials are not configured.**\n\n"
                        "On Streamlit Cloud, open **Manage app → Settings → "
                        "Secrets** and add (with your real values):\n\n"
                        "```toml\n"
                        'ANGEL_API_KEY = "..."\n'
                        'ANGEL_CLIENT_CODE = "..."\n'
                        'ANGEL_PIN = "..."\n'
                        'ANGEL_TOTP_SECRET = "..."\n'
                        "```\n"
                        f"Missing: {', '.join(missing)}")
                    st.stop()
                settings = Settings.from_env()
                st.session_state.smart = login(settings)
                st.session_state.instruments = InstrumentMaster.load()

    # Auto-refreshing tabs set this instead of sleeping in place, so every tab
    # draws first and the page reruns once at the very end.
    rerun_after = []
    live_tab, hist_tab, bo_tab, notif_tab = st.tabs(
        ["Live", "Historical", "Bullish Breakout", "🔔 Notifications"])

    # ---- Live tab -----------------------------------------------------------
    with live_tab:
        if not market_open():
            st.info("Market is closed (09:15–15:30 IST, Mon–Fri). "
                    "Use the **Historical** tab to analyse past data any time.")
        else:
            st.caption("Live uses the fixed default strategy (all 6 conditions, "
                       "RSI 50 / EMA 50). The sidebar condition controls apply to "
                       "the Historical tab.")
            auto = st.checkbox("Auto-refresh while market is open", value=False)
            interval = st.number_input("Refresh (sec)", min_value=30, value=300, step=30)
            show_all_live = st.checkbox(
                "Show non-matching shares too", value=True,
                help="Keeps every scanned share in the table so you can see "
                     "which conditions passed and which failed.")
            if auto or st.button("Scan now (live)"):
                ensure_session()
                with st.spinner(f"Scanning {universe_label(universe)}…"):
                    results = scan(picked, st.session_state.smart,
                                   st.session_state.instruments)
                n_matched = sum(1 for r in results if r.matched)
                rows = results_to_rows(results, matched_only=not show_all_live)
                st.caption(f"{n_matched} match(es) of {len(picked)} scanned · {LEGEND}")
                st.dataframe(pd.DataFrame(rows), use_container_width=True,
                             hide_index=True)
                live_cfg = ConditionConfig()  # live always runs the fixed default
                with st.expander("What each condition means"):
                    st.dataframe(
                        pd.DataFrame([{"Condition": condition_label(k),
                                       "What it means": v}
                                      for k, v in condition_rules(live_cfg).items()]),
                        use_container_width=True, hide_index=True)
                if auto:
                    rerun_after.append(interval)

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

        show_misses = st.checkbox(
            "Also list shares that did NOT match (and why)", value=True,
            help="Every scanned share is kept, with a ✅/❌ per condition, so "
                 "you can see exactly which rule rejected it.")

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

                stats = {}
                matches = scan_range(
                    picked, st.session_state.smart, st.session_state.instruments,
                    from_dt=from_dt, to_dt=to_dt, config=config,
                    fetcher=fetcher, progress_cb=progress, stats=stats,
                    include_non_matching=show_misses)
                bar.empty()
                st.session_state.hist_matches = matches
                st.session_state.hist_config = config
                skipped_note = (f" · {stats['skipped']} skipped"
                                if stats.get("skipped") else "")
                st.session_state.hist_summary = (
                    f"{stats.get('matched', 0)} share(s) matched of "
                    f"{len(picked)} scanned"
                    f"{skipped_note} · "
                    f"{from_d:%d %b}–{to_d:%d %b} · "
                    f"RSI≥{rsi_level}, EMA{ema_period}, "
                    f"{min_conditions}/{n_enabled}")

        if st.session_state.get("hist_matches") is not None:
            matches = st.session_state.hist_matches
            cfg = st.session_state.get("hist_config", config)
            hits = [m for m in matches if m.matched]
            misses = [m for m in matches if not m.matched]
            st.caption(st.session_state.get("hist_summary", ""))
            st.caption(LEGEND)

            if not hits:
                st.info("No shares met these conditions in this window — "
                        "try widening the range or lowering the N-of conditions.")
            else:
                df = pd.DataFrame(range_matches_to_rows(hits, cfg.enabled))
                st.dataframe(df, use_container_width=True, hide_index=True)
                st.download_button("Download CSV", df.to_csv(index=False),
                                   file_name="scanner_matches.csv", mime="text/csv")

            if misses:
                blockers = blocker_summary(matches, cfg)
                with st.expander(f"{len(misses)} share(s) did NOT match — see why",
                                 expanded=not hits):
                    if blockers:
                        st.markdown("**Conditions that blocked the most shares**")
                        st.dataframe(pd.DataFrame(blockers),
                                     use_container_width=True, hide_index=True)
                        st.caption("Untick or loosen the top condition to widen "
                                   "the results.")
                    st.markdown("**Each share, measured on the last candle of "
                                "the window**")
                    miss_df = pd.DataFrame(
                        range_matches_to_rows(misses, cfg.enabled))
                    st.dataframe(miss_df, use_container_width=True,
                                 hide_index=True)
                    st.download_button(
                        "Download non-matches CSV", miss_df.to_csv(index=False),
                        file_name="scanner_non_matches.csv", mime="text/csv")

            if matches:
                st.markdown("---")
                st.markdown("### Condition-by-condition breakdown")
                sym = st.selectbox("Pick a share", [m.symbol for m in matches])
                chosen = next(m for m in matches if m.symbol == sym)
                when = chosen.last.strftime("%d %b %H:%M")
                if chosen.matched:
                    st.success(f"**{sym}** matched {chosen.hit_count} time(s); "
                               f"below is its last match, at {when}.")
                else:
                    failed = blocking_conditions(chosen, cfg)
                    st.warning(
                        f"**{sym}** never matched. Measured at {when}, "
                        + (f"it failed on: {', '.join(failed)}." if failed else
                           "it passed every condition but not enough of them "
                           "on the same candle."))
                st.dataframe(pd.DataFrame(condition_breakdown_rows(chosen, cfg)),
                             use_container_width=True, hide_index=True)
                st.caption(
                    f"'Held on' counts the 5-minute candles in {from_d:%d %b}–"
                    f"{to_d:%d %b} where that condition was true on its own — "
                    "a low count is the condition to loosen.")
                if chosen.matched:
                    with st.expander(f"All {chosen.hit_count} matching candle(s)"):
                        st.write([t.strftime("%d %b %H:%M")
                                  for t in chosen.timestamps])

    # ---- Bullish breakout tab ----------------------------------------------
    with bo_tab:
        st.caption("Alerts for shares where ALL six breakout conditions hold on "
                   "the same 5-minute candle. Uses the companies picked in the "
                   "sidebar (the sidebar 'Conditions' box does not apply here).")
        today = datetime.now(IST).date()
        c1, c2, c3, c4 = st.columns(4)
        bo_day = c1.date_input("Trading day", value=today, max_value=today,
                               key="bo_day")
        adx_level = c2.number_input("ADX above", min_value=1, max_value=99,
                                    value=25, key="bo_adx")
        vol_mult = c3.number_input("Volume x average", min_value=1.0,
                                   max_value=10.0, value=1.5, step=0.1,
                                   key="bo_vol")
        vol_period = c4.number_input("Average of last N candles", min_value=2,
                                     max_value=100, value=20, key="bo_volp")
        bo_cfg = BreakoutConfig(adx_level=float(adx_level),
                                volume_mult=float(vol_mult),
                                volume_avg_period=int(vol_period))
        with st.expander("What each condition means"):
            st.dataframe(
                pd.DataFrame([{"Condition": BREAKOUT_LABELS[k], "What it means": v}
                              for k, v in breakout_rules(bo_cfg).items()]),
                use_container_width=True, hide_index=True)

        bo_auto = False
        if bo_day == today and market_open():
            a1, a2 = st.columns(2)
            bo_auto = a1.checkbox("Auto-refresh & alert while market is open",
                                  value=False, key="bo_auto")
            bo_every = a2.number_input("Refresh (sec)", min_value=60, value=300,
                                       step=30, key="bo_every")
            st.caption("Today's newest 5-minute candle may still be forming, so "
                       "its volume can be partial until it closes.")

        if bo_auto or st.button("Scan for breakouts", type="primary"):
            if not picked:
                st.warning("Pick at least one company in the sidebar.")
            else:
                ensure_session()
                # Past days never change, so cache them; today must be re-fetched.
                kwargs = {}
                if bo_day < today:
                    kwargs["fetcher"] = make_cached_fetcher(
                        st.session_state.setdefault("candle_cache", {}))
                bar = st.progress(0.0, text="Starting…")

                def bo_progress(i, total):
                    bar.progress(i / total, text=f"Scanning {i}/{total}…")

                bo_stats = {}
                bo_results = scan_breakout(
                    picked, st.session_state.smart, st.session_state.instruments,
                    day=bo_day, config=bo_cfg, progress_cb=bo_progress,
                    stats=bo_stats, **kwargs)
                bar.empty()
                st.session_state.bo_results = bo_results
                skipped_note = (f" · {bo_stats['skipped']} skipped"
                                if bo_stats.get("skipped") else "")
                st.session_state.bo_summary = (
                    f"{bo_stats.get('matched', 0)} share(s) gave a breakout "
                    f"signal of {len(picked)} scanned{skipped_note} · "
                    f"{bo_day:%d %b %Y} · as of {datetime.now(IST):%H:%M} IST")

                # Alert once per new signal candle, tracked per trading day.
                seen = st.session_state.setdefault("bo_seen", {}).setdefault(
                    bo_day, set())
                for sym, ts, r in new_breakout_alerts(bo_results, seen):
                    st.toast(f"🔔 {sym} bullish breakout at {ts:%H:%M} — "
                             f"₹{r.price:,.2f}, ADX {r.adx:.0f}, "
                             f"vol {r.volume_ratio:.1f}x")

        if st.session_state.get("bo_results") is not None:
            bo_results = st.session_state.bo_results
            hits = [r for r in bo_results if r.matched]
            misses = [r for r in bo_results if not r.matched]
            live_now = [r.symbol for r in hits if r.signal_on_latest]
            st.caption(st.session_state.get("bo_summary", ""))
            if live_now:
                st.success("🔔 **Breakout on the latest candle:** "
                           + ", ".join(live_now))
            if not hits:
                st.info("No share met all six breakout conditions on that day.")
            else:
                st.markdown("### Eligible shares")
                df = pd.DataFrame(breakout_rows(hits))
                st.dataframe(df, use_container_width=True, hide_index=True)
                st.download_button("Download CSV", df.to_csv(index=False),
                                   file_name="breakout_alerts.csv",
                                   mime="text/csv")
                st.caption("Numbers are taken at each share's last signal "
                           "candle. 🔔 Live now = the newest candle is a signal.")
            if misses:
                with st.expander(f"{len(misses)} share(s) did NOT break out — "
                                 "see why (measured on the latest candle)"):
                    blockers = breakout_blockers(bo_results)
                    if blockers:
                        st.markdown("**Conditions that blocked the most shares**")
                        st.dataframe(pd.DataFrame(blockers),
                                     use_container_width=True, hide_index=True)
                    st.dataframe(pd.DataFrame(breakout_rows(misses)),
                                 use_container_width=True, hide_index=True)

        if bo_auto:
            rerun_after.append(bo_every)

    # ---- Notifications tab --------------------------------------------------
    with notif_tab:
        from stock_scanner.alerts import AlertStore

        st.caption("Bullish-breakout alerts found by the background scanner "
                   "right after each 5-minute candle closes. This page checks "
                   "for new ones every 30 seconds.")
        notif_day = st.date_input("Day", value=datetime.now(IST).date(),
                                  max_value=datetime.now(IST).date(),
                                  key="notif_day")

        @st.fragment(run_every=30)
        def notifications():
            store = AlertStore()
            now = datetime.now(IST).replace(tzinfo=None)
            level, msg = worker_health(store.status(), now)
            {"ok": st.caption, "warning": st.warning, "error": st.error}[level](msg)

            alerts = store.alerts(day=notif_day)
            # Pop up anything that arrived since this browser last looked.
            # The first look only sets the baseline, so old alerts don't flood.
            newest = alerts[0]["id"] if alerts else 0
            last_seen = st.session_state.get("notif_last_id")
            if last_seen is not None:
                for a in reversed([a for a in alerts if a["id"] > last_seen]):
                    st.toast(f"🔔 {a['symbol']} bullish breakout at "
                             f"{a['candle'][11:16]} — ₹{a['price']:,.2f}")
            st.session_state.notif_last_id = max(newest, last_seen or 0)

            if not alerts:
                st.info(f"No breakout alerts on {notif_day:%d %b %Y} yet.")
                return
            st.markdown(f"**{len(alerts)} alert(s) from "
                        f"{len({a['symbol'] for a in alerts})} share(s)** "
                        "— newest first")
            df = pd.DataFrame(notification_rows(alerts))
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button("Download CSV", df.to_csv(index=False),
                               file_name=f"alerts_{notif_day}.csv",
                               mime="text/csv")

        notifications()

    if rerun_after:
        time.sleep(min(rerun_after))
        st.rerun()


if __name__ == "__main__":
    run()
