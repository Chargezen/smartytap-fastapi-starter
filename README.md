# SmartyTap FastAPI Starter (Python 3.12 + httpx)

Python 3.12 + FastAPI starter for sending transactional email (`POST https://api.chargezen.com/v1/email/messages`), recording a custom event that starts onboarding flows (`POST https://api.chargezen.com/v1/events`), and verifying Standard Webhooks (`whsec_*`) signatures. Everything goes over HTTPS port 443, so it works on Railway, Render and Fly.io, where outbound SMTP ports are often blocked. SmartyTap Starter is **US$20/mo** with 25,000 emails a month and unlimited contacts (see https://chargezen.com/pricing).

## Environment Variables (`.env.example`)

Create an API key in Chargezen under **Settings > API keys**. Its **key ID** (`ekid_...`) and **secret** (`esk_...`) are shown once; every request sends both.

| Variable | Required | API key scope | Description |
|---|---|---|---|
| `SMARTYTAP_KEY_ID` | Yes | — | The API key's key ID (`ekid_...`), sent as `X-Chargezen-Key-Id`. |
| `SMARTYTAP_API_KEY` | Yes | `email:send`, `events:write` | The API key's secret (`esk_...`), sent as `Authorization: Bearer`. |
| `SMARTYTAP_API_BASE_URL` | No | — | Defaults to `https://api.chargezen.com/v1`. |
| `SMARTYTAP_FROM_EMAIL` | Yes | — | Sender address on a domain the key is allowed to send from. |
| `SMARTYTAP_REPLY_TO` | No | — | Optional reply-to address. |
| `SMARTYTAP_WEBHOOK_SECRET` | Yes (webhooks) | — | Standard Webhooks signing secret (`whsec_<base64>`), shown once when you add the endpoint under Settings > API keys > Webhooks. |

## 60-Second Quickstart

```bash
git clone https://github.com/Chargezen/smartytap-fastapi-starter.git
cd smartytap-fastapi-starter
cp .env.example .env
# Edit .env: SMARTYTAP_KEY_ID, SMARTYTAP_API_KEY and SMARTYTAP_FROM_EMAIL

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest
uvicorn app.main:app --reload --port 8000
```

`pytest` needs no API key: it replaces the network with a mock and checks the URLs, headers and webhook verification.

Send a welcome email and record the `User signed up` event through your running app:

```bash
curl -X POST http://localhost:8000/signup \
  -H "Content-Type: application/json" \
  -d '{"user_id":"usr_42","email":"ada@example.com","name":"Ada","plan":"pro"}'
```

The same email straight to the Chargezen API:

```bash
curl -X POST https://api.chargezen.com/v1/email/messages \
  -H "X-Chargezen-Key-Id: $SMARTYTAP_KEY_ID" \
  -H "Authorization: Bearer $SMARTYTAP_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"message":{"lane_type":"application_service","from":"notifications@yourdomain.com","to":["ada@example.com"],"subject":"Hello from FastAPI","body_text":"Hi Ada","source_record_type":"user_signup","source_record_id":"usr_42","idempotency_key":"signup-usr_42"}}'
```

To receive webhooks, add an endpoint pointing at `https://<your-app>/webhooks/smartytap` under Settings > API keys > Webhooks, choose the `email.*` events you want, and put its secret in `SMARTYTAP_WEBHOOK_SECRET`. Each delivery is `{"id", "type", "timestamp", "data"}`; email events carry `data.email.{id, message_id, idempotency_key, from, to}`, and `email.bounced` adds `data.bounce.{type, reason}`.

## Canonical Docs, Markdown Mirrors & Agent Skills

- FastAPI guide: https://chargezen.com/docs/smartytap/guides/fastapi ([Markdown mirror](https://chargezen.com/docs/smartytap/guides/fastapi.md))
- Compact AI developer reference: https://chargezen.com/llms-smartytap-dev.md
- Hosted SmartyTap MCP for Claude Code: `claude mcp add --transport http smartytap https://mcp.chargezen.com/mcp/smartytap`
- Open Agent Skills: `npx skills add Chargezen/skills` (index at https://chargezen.com/.well-known/agent-skills/index.json)

## Troubleshooting & Deliverability

- **`404 Not Found`:** the base URL must end in `/v1` (`https://api.chargezen.com/v1/email/messages`).
- **SMTP instead of HTTPS:** each workspace sends over SMTP through its own host, `smtp.<your-sending-domain>`, shown under Settings > API keys > "Use this key over SMTP" once the domain's `smtp` DNS record passes. Copy the host and port from that screen (port 465 uses TLS from the first byte; 587 or 2525 with STARTTLS are listed there when offered). Username `apikey`, password = the key's secret.
- **SPF / DKIM / DMARC:** connect and authenticate your sending domain in Chargezen before high-volume sends.
- **Email responses (`/email/messages`):** `201` = queued; `200` = already sent with this `idempotency_key` (`duplicate: true`), safe to treat as success; `202` = held for approval; `422` = refused (for example a sender domain the key can't use or a `lane_type` it doesn't allow), body `{"error": "message"}`.
- **Event responses (`/events`):** `202` with `created_count` and `duplicate_count`; refusals are `{"error": {"code", "message", "failure"}}`, where `failure: "permanent"` means retrying won't help.
- **`401`:** the key ID or secret is missing (`API_KEY_REQUIRED`) or wrong, revoked or expired (`API_KEY_INVALID`). Send both headers.
- **`403`:** the key lacks the scope (`API_KEY_SCOPE_REQUIRED`); give it `email:send` and `events:write` in Settings > API keys.
- **`409 PERSON_CONFLICT`:** only from `POST /v1/people`, when the email or phone belongs to another person. Don't retry automatically.

## Honest Scope Note

If you only need transactional email with React Email templates and no lifecycle flows, SMS or shared reply inbox, **Resend** is a good minimalist fit. SmartyTap fits when you want transactional email, custom-event onboarding flows, SMS and a shared reply inbox in one flat-rate stack.

This starter keeps handled webhook ids in memory, which is fine for a demo; store them in your database or Redis in production.

## License

MIT — see [LICENSE](LICENSE).
