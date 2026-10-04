"""Telegram alerts for breakout signals.

Setup: create a bot with @BotFather, press Start in its chat, then put
TELEGRAM_BOT_TOKEN in .env and run

    python -m stock_scanner.telegram

It prints your chat id (add it as TELEGRAM_CHAT_ID), and once both are set it
sends a test message.
"""
# Lazy annotations so this module loads on Python 3.9.
from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)

API = "https://api.telegram.org/bot{token}/{method}"


def format_alert(result, candle) -> str:
    d = result.signal_details.get(candle) or {
        "price": result.price, "adx": result.adx,
        "volume_ratio": result.volume_ratio}
    return (f"🔔 {result.symbol} — Bullish breakout\n"
            f"Candle {candle:%H:%M} ({candle:%d %b}) · Price ₹{d['price']:,.2f}\n"
            f"PDH ₹{result.pdh:,.2f} · 1st candle high ₹{result.first_high:,.2f}\n"
            f"ADX {d['adx']:.1f} · Volume {d['volume_ratio']:.1f}× avg")


class TelegramNotifier:
    def __init__(self, token: str, chat_id: str, post=requests.post):
        self.token, self.chat_id, self._post = token, chat_id, post

    @classmethod
    def from_env(cls):
        """A notifier if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set,
        else None (Telegram is optional)."""
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        return cls(token, chat_id) if token and chat_id else None

    def send(self, text: str) -> bool:
        """Send a message. Never raises: a Telegram outage must not stop the
        scanner. Returns whether Telegram accepted it."""
        try:
            resp = self._post(API.format(token=self.token, method="sendMessage"),
                              json={"chat_id": self.chat_id, "text": text},
                              timeout=10)
            if resp.status_code == 200:
                return True
            log.warning("Telegram rejected message: %s %s",
                        resp.status_code, resp.text[:200])
        except Exception as exc:
            # Request errors echo the URL, which contains the bot token.
            log.warning("Telegram send failed: %s",
                        str(exc).replace(self.token, "<token>"))
        return False

    def __call__(self, result, candle) -> bool:
        return self.send(format_alert(result, candle))


def main():  # pragma: no cover - interactive setup helper
    from . import config  # noqa: F401  (loads .env)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Put TELEGRAM_BOT_TOKEN=<token from @BotFather> in .env first.")
        return
    notifier = TelegramNotifier.from_env()
    if notifier:
        ok = notifier.send("✅ Stock scanner connected. Breakout alerts will "
                           "arrive here during market hours.")
        print("Test message sent — check Telegram." if ok else
              "Telegram refused the message — check the token and chat id.")
        return
    resp = requests.get(API.format(token=token, method="getUpdates"), timeout=10)
    if resp.status_code != 200:
        print("Telegram did not accept that bot token. Copy it again from "
              "@BotFather.")
        return
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "")
             for u in resp.json().get("result", []) if "message" in u}
    if not chats:
        print("No messages yet. Open your bot in Telegram, press Start (or "
              "send it 'hi'), then run this again.")
    for chat_id, name in chats.items():
        print(f"Found chat with {name or 'you'}: add  TELEGRAM_CHAT_ID={chat_id}  "
              "to .env, then run this again to send a test message.")


if __name__ == "__main__":
    main()
