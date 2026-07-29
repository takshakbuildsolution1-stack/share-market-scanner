from stock_scanner.auth import login
from stock_scanner.config import Settings


class FakeSmart:
    def __init__(self, api_key):
        self.api_key = api_key
        self.session_args = None

    def generateSession(self, client_code, pin, totp):
        self.session_args = (client_code, pin, totp)
        return {"status": True, "data": {"jwtToken": "x"}}


def test_login_generates_session(monkeypatch):
    created = {}

    def fake_factory(api_key):
        created["key"] = api_key
        return FakeSmart(api_key)

    settings = Settings(api_key="K", client_code="C", pin="1234",
                        totp_secret="JBSWY3DPEHPK3PXP")
    smart = login(settings, smart_factory=fake_factory,
                  totp_now=lambda secret: "654321")
    assert created["key"] == "K"
    assert smart.session_args == ("C", "1234", "654321")
