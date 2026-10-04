import pandas as pd
import requests

from stock_scanner.alerts import AlertStore
from stock_scanner.breakout import evaluate_breakout
from stock_scanner.telegram import TelegramNotifier, format_alert
from stock_scanner.worker import run_cycle
from tests.test_breakout import _breakout_frame, Resolver, DAY
from tests.test_worker import _ist


class FakeResp:
    def __init__(self, status_code=200, text="ok"):
        self.status_code, self.text = status_code, text


def _recording_post(resp=None, exc=None):
    calls = []

    def post(url, json, timeout):
        calls.append((url, json))
        if exc:
            raise exc
        return resp or FakeResp()
    post.calls = calls
    return post


def test_format_alert_uses_the_signal_candles_numbers():
    r = evaluate_breakout("TCS", _breakout_frame(), DAY)
    ts = r.signals[-1]
    text = format_alert(r, ts)
    assert text.startswith("🔔 TCS — Bullish breakout")
    assert "Candle 12:30 (02 Jul)" in text
    assert f"Volume {r.signal_details[ts]['volume_ratio']:.1f}× avg" in text


def test_send_posts_to_the_bot_chat():
    post = _recording_post()
    assert TelegramNotifier("TOKEN", "42", post=post).send("hi") is True
    url, body = post.calls[0]
    assert url == "https://api.telegram.org/botTOKEN/sendMessage"
    assert body == {"chat_id": "42", "text": "hi"}


def test_send_never_raises_and_hides_token(caplog):
    post = _recording_post(exc=requests.ConnectionError(
        "failed: https://api.telegram.org/botSECRET123/sendMessage"))
    assert TelegramNotifier("SECRET123", "42", post=post).send("hi") is False
    assert "SECRET123" not in caplog.text
    rejected = _recording_post(resp=FakeResp(400, "chat not found"))
    assert TelegramNotifier("T", "42", post=rejected).send("hi") is False


def test_from_env_is_off_unless_both_set(monkeypatch):
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "T")
    assert TelegramNotifier.from_env() is None
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    assert TelegramNotifier.from_env().chat_ids == ["42"]
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42, -1001234 ,")
    assert TelegramNotifier.from_env().chat_ids == ["42", "-1001234"]


def test_send_goes_to_every_chat_and_survives_one_failing():
    calls = []

    def post(url, json, timeout):
        calls.append(json["chat_id"])
        return FakeResp(403 if json["chat_id"] == "bad" else 200)
    assert TelegramNotifier("T", ["42", "bad", "-100"], post=post).send("hi")
    assert calls == ["42", "bad", "-100"]


def _fetcher(*a, **k):
    return _breakout_frame()


def test_worker_pushes_fresh_signal_once(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    sent = []
    now = _ist("2026-07-02 12:35:20")
    for _ in range(2):  # the second scan must not push it again
        run_cycle(store, object(), Resolver(), ["TCS"], now, fetcher=_fetcher,
                  sleep=lambda s: None,
                  notify=lambda r, ts: sent.append((r.symbol, ts)) or True)
    assert sent == [("TCS", pd.Timestamp("2026-07-02 12:30"))]
    assert store.status()["pushed"] == "0"  # second cycle pushed nothing


def test_worker_does_not_push_old_signals_after_restart(tmp_path):
    store = AlertStore(tmp_path / "a.db")
    sent = []
    # Worker (re)started at 14:00: the 12:30 signal is saved but not pushed.
    fresh = run_cycle(store, object(), Resolver(), ["TCS"],
                      _ist("2026-07-02 14:00:20"), fetcher=_fetcher,
                      sleep=lambda s: None,
                      notify=lambda r, ts: sent.append(ts) or True)
    assert fresh and sent == []
    assert store.alerts(day=DAY)
