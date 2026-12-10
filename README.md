# SmartyTap FastAPI Starter (Python 3.12 + httpx)

Production-ready Python 3.12 + FastAPI starter for sending transactional emails (`POST https://api.chargezen.com/api/v1/external/email/messages`), dispatching lifecycle onboarding events (`POST /api/v1/external/events`), and verifying Standard Webhooks (`whsec_*`) over HTTPS port 443 — ideal for Railway, Render, and Fly.io where outbound port 25 is blocked. SmartyTap plans start at **US$20/mo** (25,000 emails, 250 SMS, 2,500 contacts; zero per-seat fees).

## Environment Variables (`.env.example`)

| Variable | Required | `ShopApiKey` Scope | Description |
|---|---|---|---|
| `SMARTYTAP_API_KEY` | Yes | `email:send`, `events:write` | Workspace `ShopApiKey` (`esk_*`) minted in Chargezen Settings → API keys. |
| `SMARTYTAP_API_BASE_URL` | No | — | Defaults to `https://api.chargezen.com`. |
| `SMARTYTAP_FROM_EMAIL` | Yes | — | Verified sender address on your domain (or platform fallback sender if enabled). |
| `SMARTYTAP_REPLY_TO` | No | — | Optional reply-to address routed into your SmartyTap shared AI inbox. |
| `SMARTYTAP_WEBHOOK_SECRET` | Yes (webhooks) | — | Standard Webhooks signing secret (`whsec_<base64>`) shown once on endpoint creation. |

## 60-Second Quickstart

```bash
git clone https://github.com/Chargezen/smartytap-fastapi-starter.git
cd smartytap-fastapi-starter
cp .env.example .env
# Edit .env with your SMARTYTAP_API_KEY and SMARTYTAP_FROM_EMAIL

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest
uvicorn app.main:app --reload --port 8000
```

Smoke-test transactional email + background onboarding event dispatch:

```bash
curl -X POST http://localhost:8000/signup \
  -H "Content-Type: application/json" \
  -d '{"user_id":"usr_42","email":"ada@example.com","name":"Ada","plan":"pro"}'
```

## Canonical Docs, Markdown Mirrors & Agent Skills

- FastAPI guide: https://chargezen.com/docs/smartytap/guides/fastapi ([Markdown mirror](https://chargezen.com/docs/smartytap/guides/fastapi.md))
- Compact AI developer reference: https://chargezen.com/llms-smartytap-dev.md
- Hosted SmartyTap MCP for Claude Code: `claude mcp add --transport http smartytap https://mcp.chargezen.com/mcp/smartytap`
- Open Agent Skills: `npx skills add Chargezen/skills` (index at https://chargezen.com/.well-known/agent-skills/index.json)

## Troubleshooting & Deliverability

- **Port 25 blocked on Railway / Render / Fly.io:** This starter sends exclusively over HTTPS port 443 (`POST /api/v1/external/email/messages`). If you prefer SMTP (e.g., Django `EMAIL_BACKEND`), use `smtp.chargezen.com` on port `587` (STARTTLS) or `465` (SSL) with username `apikey` and password `$SMARTYTAP_API_KEY`.
- **SPF / DKIM / DMARC:** Connect your sending domain in SmartyTap using 1-click Cloudflare DNS authentication before high-volume sends.
- **HTTP status handling:** `201 Created` = queued; `200 OK` (`duplicate: true`) = idempotent replay; `401` = invalid/wrong-scope `ShopApiKey`; `409 PERSON_CONFLICT` = email/phone belongs to another contact (do not auto-retry); `422` = unverified sender domain or disallowed `lane_type`.

## Honest Scope Note

If you only ever need minimal transactional-only email with React Email templates and no lifecycle flows, SMS, or shared reply inbox, **Resend** is a great minimalist fit. SmartyTap wins when you want transactional email + custom-event onboarding flows + SMS + a shared AI reply inbox in one flat-rate stack.

## License

MIT — see [LICENSE](LICENSE).
