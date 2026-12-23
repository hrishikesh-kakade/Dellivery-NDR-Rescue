# Phase 2: TMS integration and reliability

Status: **NOT complete**. The gate tests pass against a mock TMS; CI, the Docker image, the
deploy and a live write have not been run.

## In plain words
The app now pulls failed deliveries (NDRs) from the TMS and makes one case for each. When a
customer says yes (simulated in tests; there is no chat yet), the app saves the action and a
job together, then a background worker sends it. Every retry re-sends the same key and body,
and success is only claimed after reading the shipment back. If the worker dies, another takes
the job over without writing twice. If nobody can tell what happened, the action is UNKNOWN
and a person is asked to look.

Path: TMS -> `ingestion.py` -> cases; `actions.confirm` -> actions + jobs (one transaction) ->
`worker.py` -> `Executor` -> `tms/client.py` -> TMS -> GET to verify -> case RESOLVED or NEEDS_OPS.

Read first for the walkthrough: `actions.py`, then `jobs.py`, then `tests/test_actions.py`.

## Files
- Added: `backend/alembic.ini`, `backend/migrations/`, `backend/ruff.toml`,
  `backend/app/{crypto,store,cases,jobs,actions,ingestion,worker,runtime}.py`,
  `backend/app/tms/`, `backend/tests/{__init__,conftest,mock_tms,test_actions,test_ingestion,test_limiter}.py`,
  `.github/workflows/ci.yml`, `scripts/live_action_check.py`, `docs/ai-usage.md`, this report.
- Changed: `app/{config,db,main}.py`, `requirements*.txt`, `Dockerfile`, `docker-compose.yml`,
  `.env.example`, `.gitignore`, `.dockerignore`, `README.md`, `PROGRESS.md`,
  `docs/{architecture,deploy}.md`.
- Deleted: none.

## Test results (run by Claude, local Postgres 16)
| Check | Result |
|---|---|
| `pytest` | PASSED: `51 passed in 4.01s` |
| Gate: exactly one write, incl. two simultaneous yes | PASSED (mock) |
| Gate: lost response (7 fault patterns) | PASSED (mock): one booking, VERIFIED |
| Gate: duplicate event | PASSED (mock): one case |
| Gate: crash after VERIFIED, and while IN_FLIGHT | PASSED (mock): no second booking |
| `ruff check` | PASSED: `All checks passed!` |
| Six deliberate breakages | PASSED: each caught by at least one test |
| 2,000 pilot rows through ingestion (mock) | PASSED: 2000 cases, 40 list calls, second poll 0 new |
| Real server against a local fake TMS | PASSED: /health, /ready, 60 cases polled, bad webhook token 404 |
| `live_action_check.py` against the local fake | PASSED: VERIFIED, RESOLVED, 1 booking |
| Migration down then up | PASSED |
| Frontend build | PASSED |
| Docker build, docker compose | NOT RUN (no Docker daemon) |
| CI on GitHub | NOT RUN |
| Deploy to Render + Neon | NOT RUN |
| Live write against the sandbox | NOT RUN |

## Commands (PowerShell, repo root)
```
python -m venv .venv; .venv\Scripts\activate
pip install -r backend\requirements.txt
$env:DATABASE_URL="<Neon string>"; $env:APP_SECRET="<same as Render>"
$env:ENCRYPTION_KEY="<same as Render>"; $env:DEMO_TMS_API_KEY="<tenant key>"
python scripts\live_action_check.py      # after the deploy; expect PASS
```
Deploy: set the variables in docs/deploy.md on Render, then push. In Neon's SQL editor
`select count(*) from cases;` should reach about 2,000 within a few minutes.

## Known limits and assumptions
- No messages are sent; new cases stay NEW. No opening jobs are queued until Phase 3.
- Phase 3 must wake the worker after `confirm` (the worker sleeps until signalled or due).
- The mock assumes the TMS does not cache 4xx/5xx under an idempotency key (not observed).
- The live TMS has never been seen calling a webhook. Polling does not depend on it.
- A webhook registration that exhausts its retries is not retried for the same URL.
- A case is not closed just because the shipment left the open list.
- Sunday rejection by the TMS is still unproven; our own date rule arrives in Phase 3.
- Free database hours are close to the limit at a 15-minute poll (docs/deploy.md).

## Needs your approval (safety and action states)
1. "Same write" ignores the reattempt note and rto reason.
2. Release to AI is also refused while an action is ACKNOWLEDGED (stricter than approved).
3. The kill switch also holds STOP's opt-out write. Messaging stops at once; the TMS is told
   when the switch is off.
4. An action older than 6 hours is never resent.
5. UNKNOWN is re-read 5 times, 15 minutes apart, and never turned into FAILED automatically.
6. A verified address or prepaid change resolves the case and records `no_attempt_booked`;
   the console (Phase 5) must list these for ops.

The schema is exactly what was approved.

## Next (Phase 3)
First working agent (not reachable, English): opening, proposal, yes, reattempt, verify, reply,
both eval hooks, first eval runner with a baseline.
