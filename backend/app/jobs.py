"""Postgres job queue: at-least-once, leased, fenced by lease_generation."""
from psycopg.types.json import Jsonb

LEASE_SECONDS = 180
MAX_ATTEMPTS = 5


class Requeue(Exception):
    """Try again later. free=True: waiting (e.g. kill switch), does not use up an attempt."""

    def __init__(self, delay: float | None = None, free: bool = False, why: str = ""):
        super().__init__(why)
        self.delay, self.free, self.why = delay, free, why


def backoff(attempts: int) -> float:
    return (5, 20, 60, 180, 600)[min(max(attempts, 1), 5) - 1]


def enqueue(conn, type_: str, dedupe_key: str, *, payload=None, delay: float = 0,
            tenant_id=None, case_id=None, action_id=None):
    """Call inside the transaction that made the state change (outbox rule)."""
    conn.execute(
        "INSERT INTO jobs (type, dedupe_key, payload, run_at, tenant_id, case_id, action_id)"
        " VALUES (%s,%s,%s, now() + make_interval(secs => %s), %s,%s,%s)"
        " ON CONFLICT (dedupe_key) DO NOTHING",
        (type_, dedupe_key, Jsonb(payload or {}), delay, tenant_id, case_id, action_id))


def claim(db) -> dict | None:
    with db.tx() as conn:
        return conn.execute(
            "UPDATE jobs SET status='leased', lease_generation=lease_generation+1,"
            " attempts=attempts+1, lease_until=now() + make_interval(secs => %s)"
            " WHERE id = (SELECT id FROM jobs WHERE (status='queued' AND run_at <= now())"
            "   OR (status='leased' AND lease_until < now())"
            "   ORDER BY run_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *",
            (LEASE_SECONDS,)).fetchone()


def holds_lease(conn, job: dict) -> bool:
    """Locks the job row, so the answer stays true until the transaction ends."""
    return conn.execute(
        "SELECT 1 FROM jobs WHERE id=%s AND lease_generation=%s AND status='leased' FOR UPDATE",
        (job["id"], job["lease_generation"])).fetchone() is not None


def finish(db, job: dict, status: str = "done", error: str | None = None) -> bool:
    with db.tx() as conn:
        return conn.execute(
            "UPDATE jobs SET status=%s, lease_until=NULL, last_error=%s"
            " WHERE id=%s AND lease_generation=%s AND status='leased'",
            (status, error, job["id"], job["lease_generation"])).rowcount == 1


def requeue(db, job: dict, delay: float, free: bool, error: str) -> bool:
    with db.tx() as conn:
        return conn.execute(
            "UPDATE jobs SET status='queued', lease_until=NULL, last_error=%s,"
            " run_at=now() + make_interval(secs => %s), attempts=attempts - %s"
            " WHERE id=%s AND lease_generation=%s AND status='leased'",
            (error[:200], delay, int(free), job["id"], job["lease_generation"])).rowcount == 1


def seconds_until_due(db) -> float | None:
    with db.tx() as conn:
        row = conn.execute(
            "SELECT extract(epoch FROM min(CASE WHEN status='queued' THEN run_at"
            " ELSE lease_until END) - now()) AS s FROM jobs"
            " WHERE status IN ('queued','leased')").fetchone()
    return None if row["s"] is None else max(float(row["s"]), 0.0)
