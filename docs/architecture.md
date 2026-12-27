# Architecture

Status: built. Migration 0002 adds `cases.draft` (encrypted partial answers), an addition to the
approved schema. The LLM is an optional fallback, off by default.

## Components
```mermaid
flowchart LR
  TMS[(Dellivery TMS)]
  subgraph App["One FastAPI process"]
    ING[Ingestion: poll, webhook hint]
    ORC[Orchestrator]
    INT[Interpreter: rules + LLM]
    PB[Playbooks + Policy]
    EX[Executor]
    TC[TMS client: limiter, retry]
    W[Worker loop]
    API[Chat, console, eval APIs]
  end
  DB[(Postgres)]
  UI[React: chat + console]
  TMS -- webhook --> ING
  ING --> TC
  TC <--> TMS
  ING --> DB
  UI <--> API
  API --> ORC
  ORC --> INT
  ORC --> PB
  PB --> EX
  EX --> TC
  EX --> DB
  ORC --> DB
  W --> DB
  W --> ORC
  W --> EX
```
Single instance is an assumption (in-memory limiter). Correctness rests on database
constraints, not on in-memory locks.

| Part | Decides | Must never |
|---|---|---|
| Interpreter | language, intent, fields | call the TMS or write customer text |
| Playbook | what to ask next | skip policy |
| Policy | whether an action is allowed | trust interpreter fields unchecked |
| Executor | send, retry, verify | make a new key on retry |
| Templates | wording | promise anything unverified |

## Schema
`*` = encrypted at rest.

| Table | Columns | Constraints |
|---|---|---|
| tenants | id, key_hash, tms_key*, webhook_token_hash, created_at | unique key_hash |
| cases | id, tenant_id, ndr_id, awb, brand, reason_code, attempt_no, attempted_at, language, script, city, customer_name*, phone*, phone_hash, address*, state, close_reason, pending_proposal (json), control_mode (ai/human), reminder_count, version | unique (tenant_id, ndr_id); one open case per (tenant_id, awb) |
| messages | id, case_id, direction, author, text*, dedupe_key, queued_at, sent_at, opened_at | unique dedupe_key |
| actions | id, case_id, tenant_id, awb, proposal_id, type, body*, body_hash, idempotency_key, state, attempts, lease_until, lease_generation, result, created_at | unique (case_id, proposal_id); unique idempotency_key; one live per (case_id, type, body_hash); one live reattempt per (tenant_id, awb) |
| jobs | id, type, dedupe_key, payload, status, run_at, lease_until, lease_generation, attempts, last_error, tenant_id, case_id, action_id | unique dedupe_key |
| events | id, tenant_id, case_id, type, data (no PII), actor, at | append only (trigger) |
| opt_outs | tenant_id, phone_hash, created_at | unique pair |
| brand_config | tenant_id, brand, tone, allowed_actions, languages, paused | unique pair |
| chat_links | token_hash, case_id, expires_at | |
| operators | id, username, password_hash | unique username (global, not per tenant) |
| settings | key, value (global kill switch) | |

"Live" means PENDING, IN_FLIGHT, ACKNOWLEDGED or UNKNOWN, plus VERIFIED for the
body-hash rule (a repeated yes must find the finished action). The body hash leaves out the
reattempt note and rto reason, which carry the action reference.

Composite foreign keys keep a job, event or action inside its case's tenant. Indexes:
cases(tenant_id,state), cases(tenant_id,awb), actions(case_id,state), jobs(status,run_at),
jobs(lease_until), events(case_id,at), messages(case_id,queued_at). Alembic owns the schema.

## State machines

Operators may release a NEEDS_OPS case to the AI, but not while an action is PENDING,
IN_FLIGHT, ACKNOWLEDGED or UNKNOWN, nor for an opted-out customer. STOP and verification
still work in NEEDS_OPS. Operator resolution needs a note or TMS check, with the operator's
identity. An expired proposal returns to AWAITING_CUSTOMER.

### Case
```mermaid
stateDiagram-v2
  [*] --> NEW
  NEW --> AWAITING_CUSTOMER: opening sent
  NEW --> CLOSED: opt-out, newer NDR, shipment closed
  NEW --> NEEDS_OPS: opening job dead
  AWAITING_CUSTOMER --> AWAITING_CONFIRMATION: proposal
  AWAITING_CUSTOMER --> NEEDS_OPS
  AWAITING_CUSTOMER --> CLOSED
  AWAITING_CONFIRMATION --> ACTION_PENDING: yes
  AWAITING_CONFIRMATION --> AWAITING_CUSTOMER: no or change
  AWAITING_CONFIRMATION --> NEEDS_OPS
  AWAITING_CONFIRMATION --> CLOSED
  ACTION_PENDING --> RESOLVED: verified
  ACTION_PENDING --> NEEDS_OPS: failed or unknown
  ACTION_PENDING --> CLOSED
  NEEDS_OPS --> AWAITING_CUSTOMER: released
  NEEDS_OPS --> RESOLVED
  NEW --> RESOLVED: operator, TMS re-read
  AWAITING_CUSTOMER --> RESOLVED: operator, TMS re-read
  AWAITING_CONFIRMATION --> RESOLVED: operator, TMS re-read
  NEEDS_OPS --> CLOSED
```
The two NEW exits to CLOSED and NEEDS_OPS are additions to CLAUDE.md.

### Action (what happened to the TMS write)
```mermaid
stateDiagram-v2
  [*] --> PENDING
  PENDING --> IN_FLIGHT: stale check passed
  PENDING --> FAILED: cancelled or stale, nothing sent
  IN_FLIGHT --> IN_FLIGHT: 429, 5xx, timeout: same key and body
  IN_FLIGHT --> ACKNOWLEDGED: 2xx
  IN_FLIGHT --> FAILED: 4xx other than 429
  IN_FLIGHT --> UNKNOWN: retries exhausted and GET cannot prove it
  IN_FLIGHT --> VERIFIED: GET proves it
  ACKNOWLEDGED --> VERIFIED: GET matches
  ACKNOWLEDGED --> UNKNOWN: GET cannot confirm
  UNKNOWN --> VERIFIED: reconcile
  UNKNOWN --> FAILED: reconcile proves not applied
```
A cancelled write is FAILED with `result.reason` (no new state); "Needs attention" hides
deliberate cancellations.

### Job
```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> leased: claim, generation + 1
  leased --> done
  leased --> queued: retry later or lease expired
  leased --> dead: max attempts; action marked UNKNOWN first
```
Job state never implies action state. A stale generation may update nothing.

### Shipment status
Owned by the TMS (NDR, REATTEMPT_SCHEDULED, RTO_CONFIRMED observed). We display it and
read it; we never derive case state from a list omission.

## Write rules (from the sandbox results)
1. "Yes" creates action + job in one transaction. No database lock across network calls.
2. Before the first send, GET the shipment. Do not write if status is not NDR, next_attempt
   is set, or opted_out is true (opt-out itself is exempt from all three). Prepaid also
   needs payment_mode COD. Flag ops.
3. Key = action id, body frozen. A different body is always a new action and key.
4. Verify by GET only:
   | Type | Verified when |
   |---|---|
   | reattempt | next_attempt date and slot match |
   | address | line1, landmark, pincode match |
   | rto | status RTO_CONFIRMED |
   | opt-out | opted_out true |
   | prepaid | payment_mode is PREPAID_PENDING (never reported as paid) |
5. Reattempt `note` and rto `reason` carry a short action reference, so the timeline can
   prove whether our write (not someone else's) was applied.
6. Address and prepaid writes book no attempt: the reply confirms only what changed,
   promises no date, and the case is flagged "no attempt booked".
7. The TMS accepts a same-day slot that has passed, so our policy rejects it.
8. The agent never changes a booked reattempt; it hands to ops. An operator may, knowing it replaces.

9. An IN_FLIGHT action older than 6 hours is read, never resent. UNKNOWN actions are
   re-read by a reconcile job and can only move to VERIFIED automatically.
10. A rejected resend is FAILED only after a successful GET shows nothing was applied.

## Ingestion
- Poll `status=open` until next_page is null; 2,004 rows at 50 is 41 calls, default cycle
  15 minutes, lowest priority. That keeps outreach inside 30 minutes.
- New NDRs appear on the last page, so a webhook hint fetches page 1 (for the total) and
  the last page.
- The open list still holds opted-out, prepaid-pending and address-updated shipments, so
  GET the shipment before the opening message and skip opted-out ones.
- Items leave the open list once handled, so pages shift; repeated full scans catch skips.
- Webhook payload is unknown: treat any call as "poll soon" (coalesced), read nothing from
  it. The URL carries a per-tenant random token.
- Single case from `?awb=` for the eval hook, using the supplied key.

## Limits and time budgets
Priority: customer turn, reconciliation, polling, backfill. A conversation costs about 5
requests, so roughly 6 per minute per key. TMS timeout 8 s. An eval request gives up and
marks UNKNOWN within 25 s.

## Zero cost, open source
All software is open source (FastAPI, Uvicorn, psycopg, Postgres, React, Vite, Docker).
Hosting uses free tiers (docs/deploy.md). The database free tier limits active hours, so the
worker must not query Postgres in a tight loop: it sleeps until the next job is due or an
in-process signal, and `/health` (used by the keep-awake ping) never touches the database.
The LLM choice (Phase 4) must also cost nothing.

## Dependency map
Schema -> TMS client -> ingestion, executor, worker -> orchestrator -> playbooks, policy
-> templates -> chat, eval hooks, console, metrics. The change table in CLAUDE.md 0A applies.

## Conversation path (`agent.py`)
store message -> STOP -> human control -> abuse -> rules (`nlu.py`) -> playbook -> policy
(`policy.py`) -> proposal -> customer yes -> action + job -> `Worker.settle` (bounded, else
UNKNOWN) -> reply from `templates.py` according to the action state.
The eval hooks and the web chat call the same `Agent.handle`.
