# Phase 1 report (updated 23 Dec 2026)

Status: **complete**. Deployed by you; you reported /health and /ready working (not checked by me).

## What was built, in plain words
We asked the real TMS how it behaves before designing around it. A repeated write with the
same key is applied once, so retries are safe. But the same key with different content is
accepted and ignored, so we only trust a GET. We designed the tables and three state
machines around that, and stood up an empty app: one FastAPI service that serves a React
page and checks Postgres.

## Files
Added: `backend/`, `frontend/`, `Dockerfile`, `docker-compose.yml`, `.dockerignore`,
`.env.example`, `README.md`, `docs/{architecture,discovery,sandbox-findings,deploy,phase-1-report}.md`.
Changed: `scripts/sandbox_checks.py` (correct payment-mode body, new check 5), `.gitignore`, `PROGRESS.md`.
Deleted: none.

## Connections
Browser -> FastAPI (`/ready` -> Postgres; `/` -> built React files). Nothing calls the TMS
yet except the check script.

## Tests
| Check | Result |
|---|---|
| Live checks 2, 3, 4 | RUN by you; recorded in sandbox-findings.md |
| Live check 1: reattempt, address, rto, opt-out repeat | PASSED |
| Live check 1: payment-mode repeat | PASSED |
| Live check 5 (run by you) | RECORDED; passed slot accepted by TMS |
| Live check 5: Sunday inside window | NOT RUN (run `--only 5` on 24 to 26 Dec; optional) |
| Script with check 5 against local fake | PASSED for safety mechanics |
| Backend tests with local Postgres 16 | PASSED (4) |
| Server: /health, /ready, / | PASSED |
| Frontend build | PASSED |
| Page rendered in a browser | NOT RUN |
| Docker build and deploy on Render | PASSED (reported by you, 23 Dec) |
| docker compose locally | NOT RUN |
| Keep-awake monitor | NOT CONFIRMED |

```
4 passed, 1 warning in 1.23s
GET /health: {"status":"ok"} [200]
GET /ready: {"database":"ok"} [200]
GET /: <!doctype html> <html lang="en">   <head>     <meta charset="utf-8" />     <meta name="viewport" content="width=device-width, initial-scale=1" />     <title>Del
```

## Commands
```
python scripts/sandbox_checks.py --only 5      # optional, 24 to 26 Dec, for the Sunday rule
docker compose up --build
cd backend && pytest
```
Deploy: docs/deploy.md.

## Needs your approval
1. Schema in architecture.md, including chat_links, operators, settings.
2. Case transitions NEW -> CLOSED and NEW -> NEEDS_OPS.
3. Cancelled writes recorded as action FAILED with a reason (no CANCELLED state).
4. Address correction and prepaid: that one write only (matches the gold data), promise no
   date, flag to ops. The TMS books nothing by itself. Alternative: also ask for a date (a second write).
5. Changing a booked re-attempt: agent hands to ops; only an operator sends a new one.
6. Stale check blocks writes when status is not NDR, next_attempt is set or opted_out.
7. Action reference inside reattempt note and rto reason.
8. Eval request budget 25 s, TMS timeout 8 s, poll cycle 15 min.
9. Free hosting (Render + Neon) with a keep-awake ping, and a worker that stays quiet when idle.

10. Schema review: the five refinements and indexes, except operators stay global (unique
    username). Keep one live re-attempt per (tenant_id, awb) and one live action per
    (case_id, type, body_hash). jobs and events get nullable case_id and tenant_id.
11. Case review: an operator may release NEEDS_OPS to the AI, but not while an action is
    PENDING, IN_FLIGHT or UNKNOWN, nor for an opted-out customer. STOP and verification still
    work in NEEDS_OPS. Operator resolution needs a TMS check or note. An expired proposal
    returns to AWAITING_CUSTOMER.

Items 10 and 11 override architecture.md where they differ; Phase 2 updates that file.

## Known limits and assumptions
Deduplication proven only within seconds; retention unknown. Courier app behaviour on a
replaced booking is unverifiable. Webhook payload unknown. One instance only.
"Rescued" would count address fixes that nobody has rebooked; we will show them separately.

## Next (Phase 2)
Migrations, TMS client, limiter, retries, idempotency, ingestion, actions, jobs, worker,
lease fencing, mock TMS from these recordings, fault tests, CI.
