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
