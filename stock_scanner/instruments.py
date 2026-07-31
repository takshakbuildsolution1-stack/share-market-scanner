# Lazy annotations so `str | None` return hints don't require Python 3.10+.
from __future__ import annotations

import json
import os
from pathlib import Path

import requests

SCRIP_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
CACHE_FILE = Path(__file__).resolve().parent.parent / "instruments_cache.json"


class InstrumentMaster:
    def __init__(self, instruments: list[dict]):
        self._by_key: dict[tuple[str, str], str] = {}
        for inst in instruments:
            exch = inst.get("exch_seg", "")
            name = (inst.get("name") or "").upper()
            symbol = (inst.get("symbol") or "").upper()
            token = str(inst.get("token", ""))
            # Prefer the cash-segment "-EQ" instrument for a given name.
            if exch == "NSE" and symbol.endswith("-EQ"):
                self._by_key[("NSE", name)] = token
            self._by_key.setdefault((exch, symbol), token)

    def resolve(self, symbol: str, exchange: str = "NSE") -> str | None:
        key_name = (exchange, symbol.upper())
        if key_name in self._by_key:
            return self._by_key[key_name]
        return self._by_key.get((exchange, symbol.upper() + "-EQ"))

    @classmethod
    def load(cls, refresh: bool = False) -> "InstrumentMaster":
        if CACHE_FILE.exists() and not refresh:
            data = json.loads(CACHE_FILE.read_text())
        else:
            data = requests.get(SCRIP_URL, timeout=60).json()
            # Atomic write: a crash mid-write must not leave a corrupt cache
            # that breaks every subsequent load().
            tmp = CACHE_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data))
            os.replace(tmp, CACHE_FILE)
        return cls(data)
