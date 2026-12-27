"""Initial schema (docs/architecture.md, approved at the end of Phase 1)."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

CASE_STATES = (
    "'NEW','AWAITING_CUSTOMER','AWAITING_CONFIRMATION','ACTION_PENDING',"
    "'NEEDS_OPS','RESOLVED','CLOSED'"
)
CLOSE_REASONS = "'opted_out','abuse','superseded','shipment_closed','ops_closed'"
ACTION_STATES = "'PENDING','IN_FLIGHT','ACKNOWLEDGED','VERIFIED','FAILED','UNKNOWN'"
ACTION_TYPES = "'reattempt','address','prepaid','rto','opt_out'"
LIVE = "'PENDING','IN_FLIGHT','ACKNOWLEDGED','UNKNOWN'"

STATEMENTS = [
    """CREATE TABLE tenants (
        id uuid PRIMARY KEY,
        key_hash text NOT NULL UNIQUE,
        tms_key text NOT NULL,
        webhook_token_hash text NOT NULL UNIQUE,
        created_at timestamptz NOT NULL DEFAULT now())""",
    f"""CREATE TABLE cases (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id),
        ndr_id text NOT NULL,
        awb text NOT NULL,
        brand text NOT NULL,
        reason_code text NOT NULL,
        attempt_no int NOT NULL,
        attempted_at timestamptz NOT NULL,
        language text,
        script text,
        city text NOT NULL,
        customer_name text NOT NULL,
        phone text NOT NULL,
        phone_hash text NOT NULL,
        address text NOT NULL,
        state text NOT NULL CHECK (state IN ({CASE_STATES})),
        close_reason text CHECK (close_reason IN ({CLOSE_REASONS})),
        pending_proposal jsonb,
        control_mode text NOT NULL DEFAULT 'ai' CHECK (control_mode IN ('ai','human')),
        reminder_count int NOT NULL DEFAULT 0,
        version int NOT NULL DEFAULT 0,
        UNIQUE (tenant_id, ndr_id),
        UNIQUE (id, tenant_id),
        UNIQUE (id, tenant_id, awb))""",
    """CREATE UNIQUE INDEX uq_active_case_per_awb ON cases (tenant_id, awb)
        WHERE state NOT IN ('CLOSED','RESOLVED')""",
    "CREATE INDEX ix_cases_state ON cases (tenant_id, state)",
    "CREATE INDEX ix_cases_awb ON cases (tenant_id, awb)",
    """CREATE TABLE messages (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        case_id uuid NOT NULL REFERENCES cases(id),
        direction text NOT NULL CHECK (direction IN ('in','out')),
        author text NOT NULL,
        text text NOT NULL,
        dedupe_key text NOT NULL UNIQUE,
        queued_at timestamptz NOT NULL DEFAULT now(),
        sent_at timestamptz,
        opened_at timestamptz)""",
    "CREATE INDEX ix_messages_case ON messages (case_id, queued_at)",
    f"""CREATE TABLE actions (
        id uuid PRIMARY KEY,
        case_id uuid NOT NULL,
        tenant_id uuid NOT NULL,
        awb text NOT NULL,
        proposal_id text NOT NULL,
        type text NOT NULL CHECK (type IN ({ACTION_TYPES})),
        body text NOT NULL,
        body_hash text NOT NULL,
        idempotency_key text NOT NULL UNIQUE,
        state text NOT NULL DEFAULT 'PENDING' CHECK (state IN ({ACTION_STATES})),
        attempts int NOT NULL DEFAULT 0,
        lease_until timestamptz,
        lease_generation int NOT NULL DEFAULT 0,
        result jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (case_id, proposal_id),
        FOREIGN KEY (case_id, tenant_id, awb) REFERENCES cases (id, tenant_id, awb))""",
    f"""CREATE UNIQUE INDEX uq_live_action_per_body ON actions (case_id, type, body_hash)
        WHERE state IN ({LIVE},'VERIFIED')""",
    f"""CREATE UNIQUE INDEX uq_live_reattempt_per_awb ON actions (tenant_id, awb)
        WHERE type = 'reattempt' AND state IN ({LIVE})""",
    "CREATE INDEX ix_actions_case ON actions (case_id, state)",
    """CREATE TABLE jobs (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        type text NOT NULL,
        dedupe_key text NOT NULL UNIQUE,
        payload jsonb NOT NULL DEFAULT '{}',
        status text NOT NULL DEFAULT 'queued'
            CHECK (status IN ('queued','leased','done','dead')),
        run_at timestamptz NOT NULL DEFAULT now(),
        lease_until timestamptz,
        lease_generation int NOT NULL DEFAULT 0,
        attempts int NOT NULL DEFAULT 0,
        last_error text,
        tenant_id uuid REFERENCES tenants(id),
        case_id uuid,
        action_id uuid REFERENCES actions(id),
        FOREIGN KEY (case_id, tenant_id) REFERENCES cases (id, tenant_id))""",
    "CREATE INDEX ix_jobs_due ON jobs (status, run_at)",
    "CREATE INDEX ix_jobs_lease ON jobs (lease_until)",
    """CREATE TABLE events (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        tenant_id uuid REFERENCES tenants(id),
        case_id uuid,
        type text NOT NULL,
        data jsonb NOT NULL DEFAULT '{}',
        actor text NOT NULL,
        at timestamptz NOT NULL DEFAULT now(),
        FOREIGN KEY (case_id, tenant_id) REFERENCES cases (id, tenant_id))""",
    "CREATE INDEX ix_events_case ON events (case_id, at)",
    """CREATE FUNCTION events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'events is append-only'; END $$""",
    """CREATE TRIGGER events_no_change BEFORE UPDATE OR DELETE ON events
        FOR EACH ROW EXECUTE FUNCTION events_append_only()""",
    """CREATE TABLE opt_outs (
        tenant_id uuid NOT NULL REFERENCES tenants(id),
        phone_hash text NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, phone_hash))""",
    """CREATE TABLE brand_config (
        tenant_id uuid NOT NULL REFERENCES tenants(id),
        brand text NOT NULL,
        tone text,
        allowed_actions jsonb,
        languages jsonb,
        paused boolean NOT NULL DEFAULT false,
        PRIMARY KEY (tenant_id, brand))""",
    """CREATE TABLE chat_links (
        token_hash text PRIMARY KEY,
        case_id uuid NOT NULL REFERENCES cases(id),
        expires_at timestamptz NOT NULL)""",
    """CREATE TABLE operators (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        username text NOT NULL UNIQUE,
        password_hash text NOT NULL)""",
    "CREATE TABLE settings (key text PRIMARY KEY, value text NOT NULL)",
]


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for table in (
        "settings",
        "operators",
        "chat_links",
        "brand_config",
        "opt_outs",
        "events",
        "jobs",
        "actions",
        "messages",
        "cases",
        "tenants",
    ):
        op.execute(f"DROP TABLE {table}")
    op.execute("DROP FUNCTION events_append_only")
