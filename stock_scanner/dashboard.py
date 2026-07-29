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
    from .config import UNIVERSE_DIR

    return sorted(p.stem for p in UNIVERSE_DIR.glob("*.csv"))


def _load_secrets_into_env() -> None:
    """Bridge Streamlit Cloud 'Secrets' into env vars for Settings.from_env().

    On Streamlit Cloud credentials live in st.secrets, not the environment.
    Locally there is no secrets.toml, so this is a no-op and the .env file
    (loaded by config) is used instead.
    """
    import os
    import streamlit as st

    keys = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN",
            "ANGEL_TOTP_SECRET", "SCAN_INTERVAL_SEC")
    try:
        for key in keys:
            if key in st.secrets:
                os.environ[key] = str(st.secrets[key])
    except Exception:
        pass  # no secrets configured (local run) -> fall back to .env


def run():  # pragma: no cover - Streamlit entrypoint
    import time
    import pandas as pd
    import streamlit as st

    from .auth import login
    from .cli import market_open
    from .config import Settings, load_universe
    from .instruments import InstrumentMaster
    from .scanner import scan

    st.set_page_config(page_title="Angel One Scanner", layout="wide")
    st.title("Live Stock Scanner — 5m & 1h")

    # Only offer universes that actually exist as CSVs, so a selection can
    # never crash load_universe with FileNotFoundError.
    universe = st.selectbox("Universe", available_universes())
    interval = st.number_input("Refresh (sec)", min_value=30, value=300, step=30)

    if "smart" not in st.session_state:
        _load_secrets_into_env()
        settings = Settings.from_env()
        st.session_state.smart = login(settings)
        st.session_state.instruments = InstrumentMaster.load()

    if not market_open():
        st.warning("Market closed (09:15–15:30 IST). Waiting for next session…")
        time.sleep(interval)
        st.rerun()
        return

    symbols = load_universe(universe)
    results = scan(symbols, st.session_state.smart, st.session_state.instruments)
    rows = results_to_rows(results)
    st.caption(f"{len(rows)} match(es) of {len(symbols)} scanned")
    st.dataframe(pd.DataFrame(rows), use_container_width=True)

    time.sleep(interval)
    st.rerun()


if __name__ == "__main__":
    run()
