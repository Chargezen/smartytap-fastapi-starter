"""Tests for SmartyTap Standard Webhooks signature verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

from fastapi.testclient import TestClient

import app.main as main
from app.main import verify_standard_webhook

SECRET = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")


def _sign(secret: str, webhook_id: str, timestamp: str, body: bytes) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_"))
    payload = f"{webhook_id}.{timestamp}.".encode("utf-8") + body
    digest = base64.b64encode(hmac.new(key, payload, hashlib.sha256).digest()).decode("ascii")
    return f"v1,{digest}"


def test_verify_standard_webhook_accepts_valid_signature() -> None:
    secret = "whsec_" + base64.b64encode(b"0123456789abcdef0123456789abcdef").decode("ascii")
    body = b'{"id":"evt_1","type":"email.delivered","timestamp":"2025-12-09T17:06:40Z","data":{"email":{"id":1,"message_id":"<m1@example.com>","idempotency_key":"signup-usr_42","from":"notifications@yourdomain.com","to":"ada@example.com"}}}'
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


def test_webhook_endpoint_verifies_and_drops_repeats(monkeypatch) -> None:
    monkeypatch.setattr(main, "WEBHOOK_SECRET", SECRET)
    main.SEEN_WEBHOOK_IDS.clear()
    body = (
        b'{"id":"email_event_9","type":"email.bounced","timestamp":"2025-12-09T17:06:40Z","data":{"email":'
        b'{"id":7,"message_id":"<m7@example.com>","idempotency_key":"signup-usr_42","from":"a@yourdomain.com",'
        b'"to":"ada@example.com"},"bounce":{"type":"hard","reason":"550 5.1.1 no such user"}}}'
    )
    ts = str(int(time.time()))
    headers = {
        "webhook-id": "email_event_9",
        "webhook-timestamp": ts,
        "webhook-signature": _sign(SECRET, "email_event_9", ts, body),
        "content-type": "application/json",
    }
    client = TestClient(main.app)

    first = client.post("/webhooks/smartytap", content=body, headers=headers)
    assert first.status_code == 200
    assert first.json()["event_type"] == "email.bounced"
    assert first.json()["idempotency_key"] == "signup-usr_42"

    repeat = client.post("/webhooks/smartytap", content=body, headers=headers)
    assert repeat.json()["duplicate"] is True

    unsigned = client.post("/webhooks/smartytap", content=body, headers={**headers, "webhook-signature": "v1,bad"})
    assert unsigned.status_code == 401
