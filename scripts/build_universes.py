"""Generate universe CSVs (fno, nifty500) for the scanner.

- F&O stock list is derived from Angel One's public scrip master
  (stock futures, instrumenttype == "FUTSTK") -- no credentials needed.
- Nifty 500 constituents come from NSE's published index list.

Usage:
    python scripts/build_universes.py
    python scripts/build_universes.py --only fno
"""
import argparse
import csv
import io
from pathlib import Path

import requests

SCRIP_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
NIFTY500_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
UNIVERSE_DIR = Path(__file__).resolve().parent.parent / "universes"

# NSE archives reject non-browser clients; a browser-like UA is required.
_BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/120.0 Safari/537.36"),
    "Accept": "text/csv,application/csv,*/*",
}


def _write_universe(name: str, symbols: list[str]) -> Path:
    path = UNIVERSE_DIR / f"{name}.csv"
    UNIVERSE_DIR.mkdir(exist_ok=True)
    with path.open("w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["symbol"])
        for sym in symbols:
            writer.writerow([sym])
    return path


def build_fno() -> list[str]:
    """Unique NSE stock-future underlyings from the Angel scrip master.

    Kept only if the underlying also has a real NSE cash-equity ("-EQ")
    listing. This drops NSE test scrips (e.g. "011NSETEST") and guarantees
    the scanner's instrument resolver can map each symbol to a token.
    """
    data = requests.get(SCRIP_URL, timeout=90).json()
    nse_equities = {
        (inst.get("name") or "").upper()
        for inst in data
        if inst.get("exch_seg") == "NSE"
        and (inst.get("symbol") or "").upper().endswith("-EQ")
    }
    names = {
        (inst.get("name") or "").upper()
        for inst in data
        if inst.get("exch_seg") == "NFO" and inst.get("instrumenttype") == "FUTSTK"
    }
    return sorted(
        n for n in names
        if n and n in nse_equities and "NSETEST" not in n
    )


def build_nifty500() -> list[str]:
    """Nifty 500 constituents from NSE's published CSV (Symbol column)."""
    resp = requests.get(NIFTY500_URL, headers=_BROWSER_HEADERS, timeout=60)
    resp.raise_for_status()
    reader = csv.DictReader(io.StringIO(resp.text))
    return sorted({row["Symbol"].strip().upper() for row in reader if row.get("Symbol")})


def main() -> None:
    parser = argparse.ArgumentParser(description="Build universe CSVs")
    parser.add_argument("--only", choices=["fno", "nifty500"],
                        help="build just one universe (default: both)")
    args = parser.parse_args()
    targets = [args.only] if args.only else ["fno", "nifty500"]

    builders = {"fno": build_fno, "nifty500": build_nifty500}
    for name in targets:
        try:
            symbols = builders[name]()
            path = _write_universe(name, symbols)
            print(f"[ok]  {name}: wrote {len(symbols)} symbols -> {path}")
        except Exception as exc:
            print(f"[skip] {name}: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
