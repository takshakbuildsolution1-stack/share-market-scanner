import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

INTERVALS = {"5m": "FIVE_MINUTE", "1h": "ONE_HOUR"}
UNIVERSE_DIR = Path(__file__).resolve().parent.parent / "universes"


@dataclass
class Settings:
    api_key: str
    client_code: str
    pin: str
    totp_secret: str
    scan_interval_sec: int = 300
    exchange: str = "NSE"
    candle_lookback_days: int = 10

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            api_key=os.environ["ANGEL_API_KEY"],
            client_code=os.environ["ANGEL_CLIENT_CODE"],
            pin=os.environ["ANGEL_PIN"],
            totp_secret=os.environ["ANGEL_TOTP_SECRET"],
            scan_interval_sec=int(os.environ.get("SCAN_INTERVAL_SEC", 300)),
        )
