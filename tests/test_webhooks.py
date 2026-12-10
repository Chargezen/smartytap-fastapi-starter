"""Tests for SmartyTap Standard Webhooks signature verification."""

from __future__ import annotations

import base64
import hashlib
import hmac

from app.main import verify_standard_webhook


def _sign(secret: str, webhook_id: str, timestamp: str, body: bytes) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    payload = f"{webhook_id}.{timestamp}.".encode("utf-8") + body
    digest = base64.b64encode(hmac.new(key, payload, hashlib.sha256).digest()).decode("ascii")
    return f"v1,{digest}"


def test_verify_standard_webhook_accepts_valid_signature() -> None:
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
    body = b'{"type":"email.delivered","data":{"message_id":"msg_123"}}'
    ts = "1765300000"
    sig = _sign(secret, "evt_1", ts, body)

    assert verify_standard_webhook(body, "evt_1", ts, sig, secret, now_ts=1765300010) is True


def test_verify_standard_webhook_rejects_tampered_body_and_expired_timestamp() -> None:
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
    body = b'{"type":"email.bounced"}'
    ts = "1765300000"
    sig = _sign(secret, "evt_2", ts, body)

    assert verify_standard_webhook(b'{"type":"tampered"}', "evt_2", ts, sig, secret, now_ts=1765300010) is False
    assert verify_standard_webhook(body, "evt_2", ts, sig, secret, now_ts=1765300999) is False
