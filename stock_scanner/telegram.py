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
    def __init__(self, token: str, chat_ids, post=requests.post):
        """`chat_ids`: one id or a list — people, groups (negative ids) or
        channels (@name or -100... ids)."""
        if isinstance(chat_ids, str):
            chat_ids = [chat_ids]
        self.token, self.chat_ids, self._post = token, list(chat_ids), post

    @classmethod
    def from_env(cls):
        """A notifier if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set,
        else None (Telegram is optional). TELEGRAM_CHAT_ID may list several
        ids separated by commas."""
        token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        chat_ids = [c.strip() for c in
                    os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
        return cls(token, chat_ids) if token and chat_ids else None

    def send(self, text: str) -> bool:
        """Send to every chat. Never raises: a Telegram outage must not stop
        the scanner. Returns whether at least one chat accepted it."""
        return sum(self._send_one(c, text) for c in self.chat_ids) > 0

    def _send_one(self, chat_id: str, text: str) -> bool:
        try:
            resp = self._post(API.format(token=self.token, method="sendMessage"),
                              json={"chat_id": chat_id, "text": text},
                              timeout=10)
            if resp.status_code == 200:
                return True
            log.warning("Telegram rejected message to %s: %s %s",
                        chat_id, resp.status_code, resp.text[:200])
        except Exception as exc:
            # Request errors echo the URL, which contains the bot token.
            log.warning("Telegram send to %s failed: %s", chat_id,
                        str(exc).replace(self.token, "<token>"))
        return False

    def __call__(self, result, candle) -> bool:
        return self.send(format_alert(result, candle))


def _chats_seen(token: str) -> dict:
    """{chat id: label} for every person, group or channel that has messaged
    the bot or added it recently. None if the token is not accepted."""
    resp = requests.get(API.format(token=token, method="getUpdates"), timeout=10)
    if resp.status_code != 200:
        return None
    chats = {}
    for update in resp.json().get("result", []):
        for kind in ("message", "channel_post", "my_chat_member"):
            chat = (update.get(kind) or {}).get("chat")
            if chat:
                label = chat.get("title") or " ".join(
                    filter(None, [chat.get("first_name"), chat.get("last_name")]))
                chats[str(chat["id"])] = f"{chat.get('type', 'chat')}: {label or '?'}"
    return chats


def main():  # pragma: no cover - interactive setup helper
    from . import config  # noqa: F401  (loads .env)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Put TELEGRAM_BOT_TOKEN=<token from @BotFather> in .env first.")
        return
    chats = _chats_seen(token)
    if chats is None:
        print("Telegram did not accept that bot token. Copy it again from "
              "@BotFather.")
        return
    notifier = TelegramNotifier.from_env()
    configured = set(notifier.chat_ids) if notifier else set()
    new = {c: label for c, label in chats.items() if c not in configured}
    for chat_id, label in new.items():
        print(f"Found {label}  ->  id {chat_id}")
    if new:
        print("To alert these too, add their ids to TELEGRAM_CHAT_ID in .env, "
              "separated by commas, then run this again.")
    if notifier:
        for chat_id in notifier.chat_ids:
            ok = notifier._send_one(
                chat_id, "✅ Stock scanner connected. Breakout alerts will "
                         "arrive here during market hours.")
            print(f"Test message to {chat_id}: "
                  + ("sent" if ok else "FAILED — has this chat pressed Start "
                                       "/ added the bot?"))
    elif not new:
        print("No messages yet. Open your bot in Telegram, press Start (or "
              "send it 'hi'), then run this again.")


if __name__ == "__main__":
    main()
