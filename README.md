# Dellivery NDR Rescue

A delivery exception (NDR) rescue application for cash-on-delivery
shipments. It contacts customers through a **web chat** (not WhatsApp),
helps them choose a resolution, records explicit consent, writes an
approved action to the mock Transport Management System (TMS), verifies
the result by reading the shipment back, and gives operators an
auditable console to manage exceptions.

Supported customer languages: English, Hindi, Hinglish, and Tamil.

## Contents

-   [Product scope](#product-scope)
-   [Customer experience](#customer-experience)
-   [Operator console and manual
    mode](#operator-console-and-manual-mode)
-   [Safety and write guarantees](#safety-and-write-guarantees)
-   [Case states](#case-states)
-   [Architecture](#architecture)
-   [Conversation and AI design](#conversation-and-ai-design)
-   [Requirements coverage](#requirements-coverage)
-   [Run locally](#run-locally)
-   [Configuration](#configuration)
-   [Testing and evaluation](#testing-and-evaluation)
-   [Deployment](#deployment)
-   [Known limitations](#known-limitations)
-   [Project documentation](#project-documentation)

## Product scope

The application supports five customer resolution paths:

1.  **Re-attempt delivery** --- collect a delivery date and time slot,
    show the proposal, and wait for an explicit confirmation.
2.  **Address correction** --- collect a street/address line, optional
    landmark, and six-digit pincode; show the proposed address and ask
    the customer to confirm it.
3.  **COD to prepaid** --- request a payment-mode change. The payment
    link is shown in chat after the TMS confirms the mode change; the
    app does not claim that payment has been made.
4.  **Return to origin (RTO)** --- capture the request and route it for
    operations handling where the TMS or policy does not support an
    automatic action.
5.  **Opt out** --- `STOP` or a recognised opt-out request blocks the
    phone number across shipments.

A customer can ask for a person by sending exactly `TEAM`. An operator
can also take over a case from the console.

## Customer experience

-   An opening message is selected for the shipment's NDR reason.
-   The agent gathers the details required for the selected flow.
-   The proposed change is shown back to the customer.
-   A write is not created until the customer clearly agrees to that
    proposal. Hesitation, questions, and a changed request are not
    treated as consent.
-   One reminder is scheduled when a customer does not reply. If the
    customer still does not respond, the case is handed to operations
    rather than being treated as rescued.
-   Refusal and abuse are handled without inventing a successful
    delivery outcome.
-   After a verified prepaid switch, the payment link can be shown;
    delivery can still be booked separately.

## Operator console and manual mode

The console is the human control surface for exceptions and for work
that cannot safely be completed automatically.

### Console areas

-   **Dashboard:** operational metrics, clickable metric cards, recent
    cases, and a rotating view of open AI-held cases with the related
    conversation.
-   **NDR cases:** search and filters, case details, conversation,
    shipment/TMS information, action status, and event history.
-   **Attention:** `TEAM` escalations, customer change requests,
    unresolved or failed writes, and failed, retrying, or stalled jobs.
-   **Analytics:** contact and resolution metrics, recovery/rescue
    proxy, response and confirmation rates, action types, ageing, and
    job outcomes.
-   **Controls:** global AI kill switch, model selection/token
    information where the provider exposes it, brand pause controls, and
    dashboard-card selection.
-   **Profile:** operator login information, password change, and
    logout.
-   **Help:** in-console operating instructions, including STOP and
    manual resolution guidance.

### What happens when AI is switched off

The global kill switch (and applicable brand pause) is intended to stop
autonomous activity:

-   No model calls.
-   No automatic opening messages or reminders.
-   No automatic TMS writes.
-   Customer messages can still receive supported rule-based replies.
-   A customer confirmation received while AI is off is retained for an
    operator; it is **not** written to the TMS automatically.

Operators can continue working while AI is off. The console identifies
AI-off cases and confirmed customer requests that are waiting for an
operator.

### Operator actions

-   **Take over:** switches the case to human control. The AI stops
    replying on its own; the operator can communicate with the customer.
-   **Send opening message / Contact now:** sends the opening message
    immediately for an eligible new case. It is deduplicated so repeated
    clicks do not send repeated openings.
-   **Send to TMS:** an operator can submit an eligible,
    customer-confirmed request from a case that needs operations. The
    write is labelled as an operator action and is read back from the
    TMS before it is shown as verified.
-   **Resolve without a write:** an operator can resolve an eligible
    case after recording what was checked and selecting the
    TMS-verification confirmation. The application reads the shipment
    again and records a verification event with `write: false`; this
    does not create a TMS write.
-   **Reconcile an uncertain write:** an unknown or unproven action must
    be checked against the TMS. An operator cannot simply mark an
    unproven write as resolved.
-   **Reopen / close:** an eligible resolved case can be reopened or
    closed by an operator with a note.
-   **Release to AI:** returns an eligible `NEEDS_OPS` case to AI
    handling only when AI is enabled and there are no unresolved
    actions. The control is disabled while AI is off.

The console records the operator identity and relevant events in the
case timeline. Operator writes and agent writes are distinguishable.

### STOP protection

-   STOP takes effect without customer confirmation.
-   The opt-out is stored at phone-number level, not just on one
    shipment.
-   Other shipments associated with that phone number are also blocked.
-   Opening messages, reminders, automated replies, and operator
    outreach are blocked for an opted-out number.
-   The console exposes a read-only, masked opt-out list. There is
    deliberately no console action to lift a STOP.

## Safety and write guarantees

  -----------------------------------------------------------------------
  Rule                                Enforcement
  ----------------------------------- -----------------------------------
  No write without consent            A customer must confirm the
                                      specific proposal shown to them. A
                                      changed proposal needs a new
                                      confirmation.

  No duplicate reschedule             Actions use a frozen request body,
                                      action-based idempotency,
                                      deduplication, and database
                                      constraints.

  Do not claim success without proof  The worker reads the shipment back.
                                      A write is marked `VERIFIED` only
                                      when the TMS state matches;
                                      otherwise it remains
                                      unresolved/unknown and is surfaced
                                      to operations.

  Retry safely                        Retries reuse the same action
                                      identity and request body; the
                                      system does not create a new
                                      booking merely because a response
                                      was lost.

  Do not claim payment                The app changes payment mode and
                                      may show a payment link. It does
                                      not claim the customer paid.

  No automatic payment reversal       A request to return from prepaid to
                                      COD is surfaced for operator
                                      handling; the app does not silently
                                      reverse payment or bookings.

  STOP is immediate                   Phone-level opt-out is persisted
                                      and checked across shipments and
                                      outbound paths.

  Human control wins                  `TEAM`, operator takeover, and the
                                      kill switch prevent autonomous
                                      handling as applicable.

  Operator resolution needs evidence  The operator records a note and the
                                      app re-reads the TMS; unresolved
                                      writes cannot be overridden by a
                                      manual resolve.

  PII minimisation                    Personal data is masked before
                                      model interpretation and is not
                                      included in structured event
                                      descriptions. Sensitive case data
                                      is encrypted at rest.
  -----------------------------------------------------------------------

## Case states

  -----------------------------------------------------------------------
  State / label                       Meaning
  ----------------------------------- -----------------------------------
  `NEW` / New                         The case has not yet been
                                      contacted.

  `AWAITING_CUSTOMER` / Awaiting      The agent is waiting for
  customer                            information or a reply.

  `AWAITING_CONFIRMATION` / Awaiting  A proposal has been shown and the
  confirmation                        agent is waiting for explicit
                                      consent.

  `ACTION_PENDING` / Action pending   A confirmed action is being written
                                      and verified.

  `NEEDS_REVIEW` / Needs review       The customer asked for a person
                                      (for example, by sending `TEAM`).

  `NEEDS_OPS` / Needs ops             The case requires an operator, for
                                      example because AI is off, a write
                                      is uncertain, or the requested
                                      action needs manual handling.

  `RESOLVED` / Resolved               A verified outcome is recorded, or
                                      an eligible operator resolution is
                                      recorded after a fresh TMS read.
                                      Operators can reopen or close
                                      eligible resolved cases.

  `CLOSED` / Closed                   The case is opted out, abusive,
                                      superseded, shipment-closed, or
                                      closed by operations.
  -----------------------------------------------------------------------

The console also shows the control owner (AI or human) and action/job
statuses. A case state alone is not proof that a TMS write succeeded;
check the action verification and timeline.

## Architecture

``` mermaid
flowchart LR
  TMS[(Mock TMS)] <-->|poll, webhook, read| I[FastAPI ingestion and TMS client]
  I --> DB[(PostgreSQL)]
  CHAT[Customer web chat] --> A[Conversation agent]
  A --> DB
  A --> J[(Actions and jobs)]
  J --> W[Background worker]
  W -->|idempotent write| TMS
  TMS -->|read-back verification| W
  O[React operator console] <--> API[FastAPI console API]
  API <--> DB
```

The application is a single FastAPI process with a background worker,
one PostgreSQL database, and one React application. The TMS rate limiter
is in memory, so the deployment is designed for one application
instance.

### Main components

-   `backend/app/ingestion.py` --- webhook/poll ingestion and case
    creation.
-   `backend/app/client.py` --- TMS HTTP client, request
    retries/backoff, rate limiting, pagination helpers, and write
    idempotency headers.
-   `backend/app/agent.py` --- conversation state, customer flows,
    proposals, reminders, escalation, and hand-off behavior.
-   `backend/app/nlu.py` --- deterministic message parsing for intent,
    agreement, dates, slots, address parts, and STOP.
-   `backend/app/templates.py` --- fixed multilingual customer-facing
    replies.
-   `backend/app/actions.py` --- action creation, idempotent write
    execution, retry/reconciliation, and TMS read-back verification.
-   `backend/app/worker.py` and `backend/app/jobs.py` --- background job
    execution and scheduling.
-   `backend/app/cases.py` --- case-state transitions and operator
    resolution/release rules.
-   `backend/app/api.py` and `backend/app/console.py` ---
    customer/evaluation and operator APIs.
-   `frontend/` --- React customer chat and operator console.
-   `backend/migrations/` --- database schema migrations.

## Conversation and AI design

Written rules interpret every message first. They handle supported
intents, dates, time slots, address fragments, confirmation, refusal,
and opt-out. If the rules cannot confidently interpret a message, an
optional OpenAI-compatible model may be called.

The model: - receives masked text; - is asked to return a constrained
intent/interpretation; - does not have tools or permission to write to
the TMS; - cannot override the consent, policy, action, or verification
checks.

Customer replies are rendered from fixed templates. The application can
run without a configured model, using rules alone.

An example OpenAI-compatible configuration is Groq with
`openai/gpt-oss-20b`; any provider/model must be configured by the
operator and support the expected chat-completions interface.

## Requirements coverage

This table maps the project brief to the implemented scope and calls out
known gaps rather than implying that every requested item is complete.

  -------------------------------------------------------------------------------
  Requirement                         Current implementation / status
  ----------------------------------- -------------------------------------------
  **M1 --- Discovery and scoping**    `docs/discovery.md` documents users,
                                      current process, scope, success measures,
                                      and risks.

  **M2 --- TMS integration**          TMS client includes retries/backoff, rate
                                      limiting, pagination support, and
                                      idempotent write requests. The worker
                                      verifies writes by reading the shipment
                                      back.

  **M3 --- Conversation agent**       Reason-based openings, multilingual
                                      templates, structured
                                      re-attempt/address/prepaid/return/opt-out
                                      handling, explicit confirmation, one
                                      reminder, and refusal/abuse handling.
                                      Address collection includes line, optional
                                      landmark, and six-digit pincode with a TMS
                                      serviceability check.

  **M4 --- Write-back and timeline**  Supported actions update the TMS; events,
                                      action states, verification, operator
                                      activity, and shipment timeline are visible
                                      in the console.

  **M5 --- Operations console**       Search/filter, conversation view, takeover,
                                      attention queue, dashboard, analytics,
                                      manual resolution, operator writes, and
                                      audit history.

  **M6 --- Safety**                   Masked model input, encrypted personal
                                      data, no refund/discount promises,
                                      consent-gated writes, read-back
                                      verification, and phone-level STOP.

  **G1 --- Evaluation harness**       Evaluation runner and pilot conversation
                                      data are included. A reliable ₹
                                      cost-per-rescued-shipment measure is not
                                      currently implemented.

  **G2 --- Per-brand configuration**  Brand pause/configuration support exists in
                                      the backend, but full per-brand tone,
                                      allowed-action, and language configuration
                                      is not exposed as a complete operator
                                      feature.


  **Bonus --- Pincode                 TMS pincode serviceability check is used
  serviceability**                    during address collection. It confirms
                                      validity/serviceability, not a trusted city
                                      mapping.

  **Bonus --- Hindi/Tamil scripts**   Hindi and Tamil templates include
                                      native-script variants; wording has not
                                      been reviewed by a native-language
                                      reviewer.
  -------------------------------------------------------------------------------

## Run locally

### Prerequisites

-   Git
-   Docker Desktop with Docker Compose (recommended for PostgreSQL and
    the full app)
-   Node.js 22 for the frontend build
-   Python version compatible with the project environment (see
    `.python-version` and `pyproject.toml`)
-   `uv` for Python dependency and command management

### 1. Configure environment

Copy `.env.example` to `.env` and fill in the required values:

``` powershell
Copy-Item .env.example .env
```

At minimum, configure: - `APP_SECRET` --- a strong random secret for
sessions and signing. - `ENCRYPTION_KEY` --- a strong encryption key. -
`DEMO_TMS_API_KEY` --- API key for the assigned mock TMS tenant. -
`CONSOLE_PASSWORD` --- operator console password.

Do not commit `.env`. Do not change `APP_SECRET` or `ENCRYPTION_KEY`
after data has been created, or existing sessions/encrypted data may
become unusable.

### 2. Start the application with Docker

From the repository root:

``` powershell
docker compose up --build
```

The app is exposed at `http://localhost:8000`. PostgreSQL is exposed on
host port `5433` by the provided Compose file.

Stop the stack with:

``` powershell
docker compose down
```

To preserve local database data, do not add `-v`. To intentionally
remove the local database volume, understand that this deletes local
test data before running `docker compose down -v`.

### 3. Run the frontend and backend separately (optional)

Start the database:

``` powershell
docker compose up -d db
```

Build the frontend:

``` powershell
cd frontend
npm ci
npm run build
cd ..
```

Install and run the backend using the project's locked environment:

``` powershell
uv sync --locked
uv run --locked alembic -c backend/alembic.ini upgrade head
uv run --locked uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8001
```

If your local environment uses a different Python setup, follow the
versions pinned in `.python-version` and `pyproject.toml`. Open
`http://127.0.0.1:8001`.

### Operator login

Use `CONSOLE_USER` (default: `ops`) and `CONSOLE_PASSWORD` from `.env`.
A password changed in the console is persisted. Changing the environment
variable can be used to reset the configured password on startup
according to the application's bootstrap behavior.

## Configuration

  -----------------------------------------------------------------------
  Variable                            Purpose
  ----------------------------------- -----------------------------------
  `DATABASE_URL`                      PostgreSQL connection string.

  `APP_SECRET`, `ENCRYPTION_KEY`      Session/signing and encryption
                                      secrets. Keep stable after data
                                      exists.

  `DEMO_TMS_API_KEY`, `TMS_BASE_URL`  Mock TMS tenant credentials and API
                                      base URL.

  `PUBLIC_BASE_URL`                   Public HTTPS base URL used for
                                      webhook registration; Render
                                      provides its external URL.

  `CONSOLE_USER`, `CONSOLE_PASSWORD`  Operator login.

  `ENABLE_EVAL_HOOKS`                 Enables `/api/eval/...` endpoints
                                      for evaluation/grading. Keep
                                      disabled unless required.

  `LLM_BASE_URL`, `LLM_API_KEY`,      Optional OpenAI-compatible model.
  `LLM_MODEL`                         Leave empty for rules-only mode.

  `POLL_INTERVAL_SECONDS`             TMS polling interval.

  `WORKER_ENABLED`                    Enables the background worker.

  `OUTREACH_LIMIT`                    Maximum backlog outreach batch
                                      size.

  `REMINDER_MINUTES`                  Delay before the single customer
                                      reminder.
  -----------------------------------------------------------------------

See `.env.example` for the current defaults and comments.

## Testing and evaluation

Run commands from the repository root.

### Backend tests

``` powershell
uv sync --locked
uv run --locked pytest backend/tests
```

### Backend lint

``` powershell
uv run --locked ruff check backend
```

### Frontend production build

``` powershell
cd frontend
npm ci
npm run build
cd ..
```

### Evaluation harness

The evaluation runner uses the configured test/evaluation environment
and writes a report under `docs/`:

``` powershell
uv run --locked python -m evals.run
```

If the runner requires a dedicated test database or environment
variables in your setup, configure those explicitly before running it.
Never point test or evaluation database settings at production data.

**Important:** tests and evaluation may create, update, or delete test
records. Use an isolated local/test database and mock TMS credentials.
Never run destructive test commands against the live Render/Neon
database or real shipment data.

## Deployment

The project is deployed as a single web service with PostgreSQL
(Render + Neon in the current deployment setup). See
[`docs/deploy.md`](docs/deploy.md) for environment variables, service
configuration, and deployment steps.

Operational notes: - Render Auto-Deploy may be disabled; use an
intentional manual deploy when required. - Deploy a reviewed commit from
`main`, and verify the deployed commit hash. - Check `/health` and
`/ready` after deployment. - The free hosting tier may sleep when idle.
A monitor can keep the service active, but account for provider
limits. - Keep one app instance because the TMS rate limiter is in
memory. - Do not run test suites or destructive scripts against
production.

## Known limitations and risks

-   This is a web chat, not WhatsApp; no real WhatsApp integration
    exists.
-   It is a single-instance application. The TMS rate limiter is in
    memory and is not coordinated across multiple app instances.
-   STOP is phone-level: all test shipments sharing the same phone
    number are blocked. There is no console action to reverse an
    opt-out.
-   `TEAM` must be the whole message to trigger the explicit TEAM path;
    other help requests may provide guidance or be routed according to
    the conversation rules.
-   A request to reverse prepaid back to COD is handled by operations;
    the app does not perform a payment reversal.
-   Operator takeover silences autonomous replies for that case.
    Operators must handle the conversation until it is appropriately
    released.
-   When AI is off, customer confirmations are held for an operator;
    they are not automatically written to the TMS.
-   An operator cannot resolve a case with a pending or unproven write.
    The action must first be reconciled against the TMS.
-   Address validation checks the six-digit pincode with the TMS for
    validity/serviceability, but it does **not** independently verify
    that the supplied city/locality belongs to that pincode. The
    existing shipment city may be retained. This is a known limitation;
    verify city and pincode together before approving an address
    correction.
-   Address text is collected from the customer and confirmed in chat,
    but the application does not independently verify that a street or
    society exists. A missing landmark may be sent as an empty value.
-   A pincode serviceability check can fail or be unavailable; the
    application should not treat an unchecked pincode as verified.
-   Hindi and Tamil wording has not been reviewed by a native-language
    reviewer.
-   Only OpenAI-compatible chat-completions providers are supported.
    Provider quota/specification details appear only if the provider
    exposes them.
-   The analytics "rescued" measure is a proxy based on verified
    recovery actions; delivery completion after a re-attempt is not
    measured.
-   Cost per rescued shipment is not yet calculated.
-   Full per-brand tone, allowed-action, and language configuration is
    not exposed as a complete console feature.
-   No outbound voice calls, quiet-hours scheduler, automated
    data-retention job, or documented automated backup procedure is
    included.
-   Password changes do not immediately invalidate already-open
    sessions; sessions expire according to the configured session
    lifetime.

## Project documentation

-   [`docs/discovery.md`](docs/discovery.md) --- discovery, scope,
    metrics, and risks.
-   [`docs/architecture.md`](docs/architecture.md) --- architecture and
    design decisions.
-   [`docs/runbook.md`](docs/runbook.md) --- operations runbook.
-   [`docs/deploy.md`](docs/deploy.md) --- deployment instructions.
-   [`docs/walkthrough.md`](docs/walkthrough.md) --- demo/walkthrough
    guide.
-   [`docs/ai-usage.md`](docs/ai-usage.md) --- AI usage and boundaries.
-   [`docs/eval-report.md`](docs/eval-report.md) --- saved evaluation
    report, if generated by the latest evaluation run.

------------------------------------------------------------------------

