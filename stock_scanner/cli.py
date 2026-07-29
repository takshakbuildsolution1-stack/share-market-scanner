import argparse
import time
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

from rich.console import Console
from rich.live import Live
from rich.table import Table

from .auth import login
from .config import Settings, load_universe
from .instruments import InstrumentMaster
from .scanner import scan

console = Console()
# NSE hours are IST; evaluate against IST regardless of host timezone so the
# guard is correct on a UTC cloud server too.
_IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = dtime(9, 15)
MARKET_CLOSE = dtime(15, 30)


def build_table(results) -> Table:
    table = Table(title="Matches — Price>EMA50 · RSI x50 · MACD>signal (5m & 1h)")
    table.add_column("Symbol")
    table.add_column("Price 5m", justify="right")
    table.add_column("RSI 5m", justify="right")
    table.add_column("RSI 1h", justify="right")
    for r in results:
        if r.matched:
            table.add_row(r.symbol, f"{r.price_5m:.2f}",
                          f"{r.rsi_5m:.1f}", f"{r.rsi_1h:.1f}")
    return table


def market_open(now=None) -> bool:
    now = now or datetime.now(_IST)
    if now.weekday() >= 5:  # Saturday/Sunday
        return False
    return MARKET_OPEN <= now.time() <= MARKET_CLOSE


def main():
    parser = argparse.ArgumentParser(description="Angel One live stock scanner")
    parser.add_argument("--universe", default="nifty50")
    parser.add_argument("--interval", type=int, default=None,
                        help="scan interval seconds (default from settings)")
    args = parser.parse_args()

    settings = Settings.from_env()
    interval = args.interval or settings.scan_interval_sec
    symbols = load_universe(args.universe)
    smart = login(settings)
    instruments = InstrumentMaster.load()

    with Live(console=console, refresh_per_second=1) as live:
        while True:
            if not market_open():
                live.update(console.render_str(
                    "[yellow]Market closed (09:15–15:30 IST). Waiting…[/]"))
                time.sleep(interval)
                continue
            results = scan(symbols, smart, instruments)
            live.update(build_table(results))
            time.sleep(interval)


if __name__ == "__main__":
    main()
