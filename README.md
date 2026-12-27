# Dellivery NDR Rescue

When a cash-on-delivery parcel cannot be delivered, this app contacts the customer in a web chat
(English, Hindi, Hinglish, Tamil), agrees a fix, writes it to the TMS once, proves it by reading
the shipment back, and shows the operations team everything.

This is a web chat, not WhatsApp.

## What it does

**For the customer**
- Five flows: book a re-attempt, correct an address, switch cash on delivery to prepaid, return the
  parcel, opt out.
- Every change needs a clear "yes" first. STOP takes effect at once.
- After a prepaid switch the payment link appears in the chat, and delivery can still be booked.
- Sending exactly `TEAM` hands the chat to a person, and the AI stays silent from then on.

**For the operator**
- **Dashboard:** clickable metric cards, recent cases, a rotating view of the open cases the AI
  holds, with the matching conversation beside it.
- **NDR cases:** search, filters, case details, conversation, TMS verification, writes, history.
- **Attention:** customers who sent TEAM, change requests, unproven or failed writes, failed or
  retrying jobs.
- **Analytics:** recovery, response and confirmation rates, writes by type, ageing, job results.
- **Controls:** kill switch, AI model selection and token usage, homepage card choice.
- **Profile menu:** login time, change password, log out.

## Safety rules

| Rule | How it is enforced |
|---|---|
| No write without consent | A write needs a "yes" to a proposal the customer was shown. Hesitation is not a yes |
| No double booking | One action per proposal, a frozen request body, the action id as idempotency key, database constraints |
| "Done" only with proof | A write is VERIFIED only after reading the shipment back; otherwise it is UNKNOWN and goes to operations |
| Never claim payment | The app only switches the payment mode and shows the link |
| No automatic reversal | A request to go back to cash is listed under Attention; payment and bookings stay as they are |
| STOP | Blocks the phone number for every shipment |
| Human in control | TEAM or a takeover stops the AI; the kill switch stops model calls and automatic messages and writes; rule replies continue and operators can book confirmed requests |

## Case labels

| Label | Meaning |
|---|---|
| New | Not contacted yet |
| Awaiting customer / Awaiting confirmation | The AI is waiting for a reply or a "yes" |
| Action pending | A confirmed change is being written and checked |
| Needs review | The customer sent `TEAM` |
| Needs ops | The system handed over, for example an unproven write or a return it may not make |
| Resolved | A verified outcome, or resolved by an operator after the app re-reads the TMS. An operator can reopen or close it |
| Closed | Opted out, abuse, superseded by a newer attempt, shipment closed, or closed by operations |

## How it works

```mermaid
flowchart LR
  TMS[(TMS)] -- poll and webhook --> I[Ingestion] --> C[(Postgres: cases)]
  W[Customer web chat] --> A[Agent: safety, rules, optional model, policy]
  A --> C
  A -- yes --> J[(actions + jobs)] --> K[Worker] -- idempotent write --> TMS
  TMS -- read back --> K --> C
  O[Operator console] <--> C
```

One FastAPI process with a background worker, one Postgres database, one React app.

**Where AI is used.** Written rules (`backend/app/nlu.py`) read every message first: intent,
dates, time slots, addresses, agreement and opt-out. Only when they cannot, an OpenAI-compatible
model (for example `openai/gpt-oss-20b` on Groq) may be asked. It receives masked text, returns one
intent from a fixed list and cannot write. Replies are fixed templates. Without a model the app
runs on rules alone.

## Run it

You need a `.env` file made from `.env.example`. Never commit it. `APP_SECRET` and
`ENCRYPTION_KEY` must not change once data exists.

**With Docker** (app on http://localhost:8000):

```
docker compose up --build
```

**Without Docker for the app** (Windows PowerShell, from the project folder):

```powershell
docker compose up -d db
Get-Content .env | Where-Object { $_ -match '^\s*[A-Z_]+=.' } | ForEach-Object {
  $name, $value = $_ -split '=', 2
  Set-Item "env:$($name.Trim())" $value.Trim().Trim('"')
}
cd frontend; npm ci; npm run build; cd ..
cd backend
uv venv; uv pip install -r requirements.txt
uv run --no-project alembic upgrade head
uv run --no-project uvicorn app.main:app --port 8001
```

Open http://127.0.0.1:8001 and log in with `CONSOLE_USER` (default `ops`) and
`CONSOLE_PASSWORD`. A password changed in the console stays; if you later change
`CONSOLE_PASSWORD`, the new value takes over (use this if the password is forgotten).

## Settings

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection |
| `APP_SECRET`, `ENCRYPTION_KEY` | Sessions, hashes and encryption of personal data |
| `DEMO_TMS_API_KEY`, `TMS_BASE_URL` | The TMS tenant the app works for |
| `PUBLIC_BASE_URL` | Public https address for the webhook (Render sets its own) |
| `CONSOLE_USER`, `CONSOLE_PASSWORD` | Operator login |
| `ENABLE_EVAL_HOOKS` | Turns on `/api/eval/...` for grading |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Optional model |
| `POLL_INTERVAL_SECONDS`, `OUTREACH_LIMIT`, `REMINDER_MINUTES`, `WORKER_ENABLED` | Background work |

## Eval hooks

```
POST /api/eval/conversations                 {"awb": "...", "tms_api_key": "..."}
POST /api/eval/conversations/{id}/messages   {"text": "..."}
```

## Test

```
cd backend
TEST_DATABASE_URL=... ruff check . && pytest -q     # the database is wiped
TEST_DATABASE_URL=... python -m evals.run           # writes docs/eval-report.md
```

Never point `TEST_DATABASE_URL` at real data.

### Last results (27 Dec 2026)

| Check | Result |
|---|---|
| Backend tests | 209 passed |
| Lint (backend) | passed |
| Eval, 55 pilot conversations (a subset) | 100% |
| Eval, 102 paraphrases | 100% |
| Wrong writes in the eval | 0 |
| Frontend production build | passed |
| Browser checks against a mock TMS | passed |

The paraphrase set was written by the same AI that wrote the rules, so it is optimistic. The full
300-conversation file, a real model and the Docker build were not part of these runs.

## Deploy

See `docs/deploy.md` (Render and Neon free tiers). Free hosting sleeps without a monitor on
`/health`.

## Known limits

- Web chat only. One instance, because the TMS rate limiter is in memory.
- STOP blocks a phone number, so test shipments sharing a number all go silent.
- `TEAM` must be the whole message; other requests for help only get guidance.
- A payment reversal or a change after booking is not made by the app; an operator handles it.
- Changing the password does not end sessions already open (they expire within 8 hours).
- No operator names or photos; the profile shows initials.
- Only OpenAI-compatible models. Specifications and quota show only if the provider sends them.
- "Delivered after re-attempt" is not measured; rescued % is a proxy.
- Hindi and Tamil wording is not reviewed by a native reader.
- A new address is stored as typed; the customer confirms it first. A missing landmark is sent
  empty, which has not been checked against the live TMS.
- Pausing one brand exists in the backend but is no longer offered on the Controls page.
- No quiet hours, data retention job or backup procedure.

## More

`docs/architecture.md`, `docs/discovery.md`, `docs/runbook.md`, `docs/walkthrough.md`,
`docs/ai-usage.md`.
