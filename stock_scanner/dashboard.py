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


def available_universes() -> list[str]:
    from stock_scanner.config import UNIVERSE_DIR

    return sorted(p.stem for p in UNIVERSE_DIR.glob("*.csv"))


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
    from stock_scanner.instruments import InstrumentMaster
    from stock_scanner.scanner import scan

    st.set_page_config(page_title="Angel One Scanner", layout="wide")
    st.title("Live Stock Scanner — 5m & 1h")

    # Only offer universes that actually exist as CSVs, so a selection can
    # never crash load_universe with FileNotFoundError.
    universe = st.selectbox("Universe", available_universes())
    interval = st.number_input("Refresh (sec)", min_value=30, value=300, step=30)

    # Cheap check FIRST: when the market is closed, show it instantly without
    # logging in or downloading the 30 MB instrument master.
    if not market_open():
        st.warning("Market closed (09:15–15:30 IST, Mon–Fri). "
                   "This page starts scanning automatically when the market opens.")
        time.sleep(30)
        st.rerun()
        return

    # Market is open: log in and load instruments once per session.
    if "smart" not in st.session_state:
        with st.spinner("Connecting to Angel One and loading instruments…"):
            _load_secrets_into_env()
            settings = Settings.from_env()
            st.session_state.smart = login(settings)
            st.session_state.instruments = InstrumentMaster.load()

    with st.spinner(f"Scanning {universe}…"):
        symbols = load_universe(universe)
        results = scan(symbols, st.session_state.smart,
                       st.session_state.instruments)
    rows = results_to_rows(results)
    st.caption(f"{len(rows)} match(es) of {len(symbols)} scanned")
    st.dataframe(pd.DataFrame(rows), use_container_width=True)

    time.sleep(interval)
    st.rerun()


if __name__ == "__main__":
    run()
