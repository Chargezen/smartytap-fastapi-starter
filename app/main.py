"""FastAPI + httpx starter for SmartyTap transactional email, events, and webhooks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import time
import uuid
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

load_dotenv()

API_BASE_URL = os.getenv("SMARTYTAP_API_BASE_URL", "https://api.chargezen.com").rstrip("/")
API_KEY = os.getenv("SMARTYTAP_API_KEY", "").strip()
FROM_EMAIL = os.getenv("SMARTYTAP_FROM_EMAIL", "notifications@yourdomain.com").strip()
REPLY_TO = os.getenv("SMARTYTAP_REPLY_TO", "").strip()
WEBHOOK_SECRET = os.getenv("SMARTYTAP_WEBHOOK_SECRET", "").strip()
WEBHOOK_TOLERANCE_SECONDS = 300

app = FastAPI(title="SmartyTap FastAPI Starter", version="1.0.0")
SEEN_WEBHOOK_IDS: set[str] = set()


class SignupRequest(BaseModel):
    user_id: str = Field(..., min_length=1, examples=["usr_42"])
    email: EmailStr
    name: str = Field(default="there", max_length=120)
    plan: str = Field(default="starter", max_length=64)


def _auth_headers(idempotency_key: str) -> dict[str, str]:
    if not API_KEY:
        raise HTTPException(status_code=500, detail="SMARTYTAP_API_KEY is not configured")
    return {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key,
    }


async def send_welcome_email(signup: SignupRequest, idempotency_key: str) -> dict[str, Any]:
    """Send a transactional welcome email over HTTPS (works on Railway/Render where port 25 is blocked)."""
    message: dict[str, Any] = {
        "from": FROM_EMAIL,
        "to": [str(signup.email)],
        "subject": f"Welcome to the workspace, {signup.name}",
        "body_text": f"Hi {signup.name},\n\nYour {signup.plan} workspace is live.\n",
        "body_html": f"<p>Hi {signup.name},</p><p>Your <strong>{signup.plan}</strong> workspace is live.</p>",
        "source_record_type": "user_signup",
        "source_record_id": signup.user_id,
        "idempotency_key": idempotency_key,
        "lane_type": "application_service",
        "metadata": {"user_id": signup.user_id, "plan": signup.plan, "flow": "welcome"},
    }
    if REPLY_TO:
        message["reply_to"] = [REPLY_TO]

    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.post(
            f"{API_BASE_URL}/api/v1/external/email/messages",
            headers=_auth_headers(idempotency_key),
            json={"message": message},
        )
    if res.status_code not in (200, 201, 202):
        raise HTTPException(status_code=res.status_code, detail=res.text)
    return res.json()


async def track_signup_event(signup: SignupRequest, idempotency_key: str) -> None:
    """Post a Custom Event to SmartyTap to trigger visual onboarding flows."""
    payload = {
        "events": [
            {
                "name": "User signed up",
                "user_id": signup.user_id,
                "email": str(signup.email),
                "properties": {"plan": signup.plan, "source": "fastapi-starter"},
            }
        ]
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.post(
            f"{API_BASE_URL}/api/v1/external/events",
            headers=_auth_headers(f"evt-{idempotency_key}"),
            json=payload,
        )
        res.raise_for_status()


def verify_standard_webhook(
    raw_body: bytes,
    webhook_id: str,
    webhook_timestamp: str,
    webhook_signature: str,
    secret: str,
    now_ts: int | None = None,
) -> bool:
    """Verify Standard Webhooks (whsec_<base64>) signature emitted by Chargezen WebhookEndpoint."""
    if not (webhook_id and webhook_timestamp and webhook_signature and secret):
        return False
    try:
        ts_int = int(webhook_timestamp)
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (ValueError, TypeError):
        return False

    current = int(time.time()) if now_ts is None else now_ts
    if abs(current - ts_int) > WEBHOOK_TOLERANCE_SECONDS:
        return False

    signed_payload = f"{webhook_id}.{webhook_timestamp}.".encode("utf-8") + raw_body
    expected_b64 = base64.b64encode(hmac.new(key, signed_payload, hashlib.sha256).digest()).decode("ascii")

    for token in webhook_signature.split():
        if token.startswith("v1,"):
            provided = token.removeprefix("v1,")
            if hmac.compare_digest(expected_b64, provided):
                return True
    return False


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/signup", status_code=201)
async def signup(payload: SignupRequest, background_tasks: BackgroundTasks) -> dict[str, Any]:
    idempotency_key = f"signup-{payload.user_id}-{uuid.uuid5(uuid.NAMESPACE_DNS, str(payload.email))}"
    email_result = await send_welcome_email(payload, idempotency_key)
    background_tasks.add_task(track_signup_event, payload, idempotency_key)
    return {"email": email_result, "event_queued": True, "idempotency_key": idempotency_key}


@app.post("/webhooks/smartytap")
async def smartytap_webhook(request: Request) -> dict[str, Any]:
    raw_body = await request.body()
    webhook_id = request.headers.get("webhook-id", "")
    webhook_timestamp = request.headers.get("webhook-timestamp", "")
    webhook_signature = request.headers.get("webhook-signature", "")

    if not verify_standard_webhook(raw_body, webhook_id, webhook_timestamp, webhook_signature, WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="Invalid SmartyTap webhook signature")

    if webhook_id in SEEN_WEBHOOK_IDS:
        return {"received": True, "duplicate": True, "webhook_id": webhook_id}
    SEEN_WEBHOOK_IDS.add(webhook_id)

    event = await request.json()
    return {
        "received": True,
        "duplicate": False,
        "webhook_id": webhook_id,
        "event_type": event.get("type"),
    }
