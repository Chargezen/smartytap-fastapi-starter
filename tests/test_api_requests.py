"""Checks the requests this starter sends to the Chargezen API, with the network replaced by httpx.MockTransport."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

import app.main as main


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/events"):
            return httpx.Response(202, json={"created_count": 1, "duplicate_count": 0})
        return httpx.Response(201, json={"created": True, "duplicate": False, "dispatched": True, "approval_required": False})

    monkeypatch.setattr(main, "KEY_ID", "ekid_test")
    monkeypatch.setattr(main, "API_KEY", "esk_test")
    monkeypatch.setattr(main, "API_BASE_URL", "https://api.chargezen.com/v1")
    monkeypatch.setattr(main, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return requests


def test_send_welcome_email_posts_to_v1_with_key_id_and_secret(captured: list[httpx.Request]) -> None:
    signup = main.SignupRequest(user_id="usr_42", email="ada@example.com", name="Ada", plan="pro")
    result = asyncio.run(main.send_welcome_email(signup, "signup-usr_42"))

    assert result["created"] is True
    request = captured[0]
    assert str(request.url) == "https://api.chargezen.com/v1/email/messages"
    assert request.headers["X-Chargezen-Key-Id"] == "ekid_test"
    assert request.headers["Authorization"] == "Bearer esk_test"
    message = json.loads(request.content)["message"]
    assert message["idempotency_key"] == "signup-usr_42"
    assert message["lane_type"] == "application_service"


def test_track_signup_event_posts_events_with_idempotency_key(captured: list[httpx.Request]) -> None:
    signup = main.SignupRequest(user_id="usr_42", email="ada@example.com")
    asyncio.run(main.track_signup_event(signup, "signup-usr_42"))

    request = captured[0]
    assert str(request.url) == "https://api.chargezen.com/v1/events"
    assert request.headers["X-Chargezen-Key-Id"] == "ekid_test"
    assert request.headers["Idempotency-Key"] == "evt-signup-usr_42"
    assert json.loads(request.content)["events"][0]["name"] == "User signed up"


def test_error_message_reads_both_error_shapes() -> None:
    email_error = httpx.Response(422, json={"error": "lane_type marketing is not allowed for this API key"})
    events_error = httpx.Response(
        403, json={"error": {"code": "API_KEY_SCOPE_REQUIRED", "message": "No events:write", "failure": "permanent"}}
    )
    assert main._error_message(email_error) == "lane_type marketing is not allowed for this API key"
    assert main._error_message(events_error) == "API_KEY_SCOPE_REQUIRED: No events:write"
