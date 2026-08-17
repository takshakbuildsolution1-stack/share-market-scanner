# Make this file work whether it is imported as a package submodule OR run
# directly as a top-level script (how Streamlit Cloud executes the main file).
# When run directly it has no parent package, so we add the repo root to
# sys.path and use absolute imports.
import os as _os
import sys as _sys
from datetime import timedelta

_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from stock_scanner.strategy import ConditionConfig, ALL_CONDITIONS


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


def _load_secrets_into_env() -> None:
    """Bridge Streamlit Cloud 'Secrets' into env vars for Settings.from_env().

    On Streamlit Cloud credentials live in st.secrets, not the environment.
    Locally there is no secrets.toml, so this is a no-op and the .env file
    (loaded by config) is used instead.
    """
    import streamlit as st

    keys = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN",
            "ANGEL_TOTP_SECRET", "SCAN_INTERVAL_SEC")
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
    from stock_scanner.scanner import scan, scan_range
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    IST = ZoneInfo("Asia/Kolkata")
    st.set_page_config(page_title="Angel One Scanner", layout="wide")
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

    live_tab, hist_tab = st.tabs(["Live", "Historical"])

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
            if auto or st.button("Scan now (live)"):
                ensure_session()
                with st.spinner(f"Scanning {universe_label(universe)}…"):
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

                stats = {}
                matches = scan_range(
                    picked, st.session_state.smart, st.session_state.instruments,
                    from_dt=from_dt, to_dt=to_dt, config=config,
                    fetcher=fetcher, progress_cb=progress, stats=stats)
                bar.empty()
                st.session_state.hist_matches = matches
                skipped_note = (f" · {stats['skipped']} skipped"
                                if stats.get("skipped") else "")
                st.session_state.hist_summary = (
                    f"{len(matches)} share(s) matched of {len(picked)} scanned"
                    f"{skipped_note} · "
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


if __name__ == "__main__":
    run()
