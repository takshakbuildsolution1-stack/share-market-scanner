import logging

log = logging.getLogger(__name__)


def _default_factory(api_key):
    from SmartApi import SmartConnect  # smartapi-python
    return SmartConnect(api_key=api_key)


def _default_totp(secret: str) -> str:
    import pyotp
    return pyotp.TOTP(secret).now()


def login(settings, smart_factory=_default_factory, totp_now=_default_totp):
    smart = smart_factory(settings.api_key)
    totp = totp_now(settings.totp_secret)
    resp = smart.generateSession(settings.client_code, settings.pin, totp)
    if not resp or not resp.get("status"):
        raise RuntimeError(f"SmartAPI login failed: {resp}")
    log.info("SmartAPI session established for %s", settings.client_code)
    return smart
