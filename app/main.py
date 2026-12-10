"""FastAPI + httpx starter for SmartyTap transactional email, events, and webhooks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import time
import uuid
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

load_dotenv()

logger = logging.getLogger("smartytap")

API_BASE_URL = os.getenv("SMARTYTAP_API_BASE_URL", "https://api.chargezen.com/v1").rstrip("/")
KEY_ID = os.getenv("SMARTYTAP_KEY_ID", "").strip()
API_KEY = os.getenv("SMARTYTAP_API_KEY", "").strip()
FROM_EMAIL = os.getenv("SMARTYTAP_FROM_EMAIL", "notifications@yourdomain.com").strip()
REPLY_TO = os.getenv("SMARTYTAP_REPLY_TO", "").strip()
WEBHOOK_SECRET = os.getenv("SMARTYTAP_WEBHOOK_SECRET", "").strip()
WEBHOOK_TOLERANCE_SECONDS = 300

app = FastAPI(title="SmartyTap FastAPI Starter", version="1.1.0")

# Demo only: webhook ids already handled, kept in memory. This set grows without bound and is lost on restart,
# and each process has its own. In production, store handled ids in your database or Redis (with a TTL of a few
# days: Chargezen retries a delivery for about 4.4 hours, always with the same webhook-id).
SEEN_WEBHOOK_IDS: set[str] = set()


class SignupRequest(BaseModel):
    user_id: str = Field(..., min_length=1, examples=["usr_42"])
    email: EmailStr
    name: str = Field(default="there", max_length=120)
    plan: str = Field(default="starter", max_length=64)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=15.0)


def _auth_headers(idempotency_key: str | None = None) -> dict[str, str]:
    """Every request carries both parts of the API key: its key ID and its secret."""
    if not (KEY_ID and API_KEY):
        raise HTTPException(status_code=500, detail="Set SMARTYTAP_KEY_ID and SMARTYTAP_API_KEY")
    headers = {
        "X-Chargezen-Key-Id": KEY_ID,
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _error_message(res: httpx.Response) -> str:
    """Email errors are {"error": "message"}; events and people errors are {"error": {"code", "message", "failure"}}."""
    try:
        error = res.json().get("error")
    except ValueError:
        return res.text
    if isinstance(error, dict):
        return f"{error.get('code')}: {error.get('message')}"
    return str(error)


async def send_welcome_email(signup: SignupRequest, idempotency_key: str) -> dict[str, Any]:
    """Send a transactional welcome email over HTTPS (works on hosts that block outbound SMTP ports)."""
    message: dict[str, Any] = {
        "from": FROM_EMAIL,
        "to": [str(signup.email)],
        "subject": f"Welcome to the workspace, {signup.name}",
        "body_text": f"Hi {signup.name},\n\nYour {signup.plan} workspace is live.\n",
        "body_html": f"<p>Hi {signup.name},</p><p>Your <strong>{signup.plan}</strong> workspace is live.</p>",
        "source_record_type": "user_signup",
        "source_record_id": signup.user_id,
        # Resending with the same idempotency_key returns the first send (HTTP 200, duplicate: true).
        "idempotency_key": idempotency_key,
        "lane_type": "application_service",
        "metadata": {"user_id": signup.user_id, "plan": signup.plan, "flow": "welcome"},
    }
    if REPLY_TO:
        message["reply_to"] = [REPLY_TO]

    try:
        async with _client() as client:
            res = await client.post(
                f"{API_BASE_URL}/email/messages",
                headers=_auth_headers(),
                json={"message": message},
            )
    except httpx.HTTPError as error:
        # Retrying with the same idempotency_key is safe: a send that did go through comes back as 200.
        raise HTTPException(status_code=502, detail=f"Could not reach the Chargezen API: {error}") from error
    # 201 = queued, 200 = already sent with this idempotency_key, 202 = held for approval.
    if res.status_code not in (200, 201, 202):
        raise HTTPException(
            status_code=502,
            detail={"chargezen_status": res.status_code, "error": _error_message(res)},
        )
    return res.json()


async def track_signup_event(signup: SignupRequest, idempotency_key: str) -> None:
    """Record a custom event; flows that start on "Custom event" (user_signed_up) run for this person."""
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
    try:
        async with _client() as client:
            res = await client.post(
                f"{API_BASE_URL}/events",
                headers=_auth_headers(f"evt-{idempotency_key}"),
                json=payload,
            )
    except httpx.HTTPError as error:
        logger.error("Could not reach the Chargezen API for /events: %s", error)
        return
    if res.status_code != 202:
        # Runs as a background task, so log instead of failing the request that already answered.
        logger.error("SmartyTap /events refused (HTTP %s): %s", res.status_code, _error_message(res))


def verify_standard_webhook(
    raw_body: bytes,
    webhook_id: str,
    webhook_timestamp: str,
    webhook_signature: str,
    secret: str,
    now_ts: int | None = None,
) -> bool:
    """Verify a Standard Webhooks (whsec_<base64>) signature on a Chargezen webhook delivery."""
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

    # Body: {"id", "type", "timestamp", "data"}. Email events carry data.email.{id, message_id, idempotency_key,
    # from, to}; email.bounced adds data.bounce.{type, reason}.
    event = await request.json()
    data = event.get("data") or {}
    email = data.get("email") or {}
    return {
        "received": True,
        "duplicate": False,
        "webhook_id": webhook_id,
        "event_type": event.get("type"),
        "idempotency_key": email.get("idempotency_key"),
    }
