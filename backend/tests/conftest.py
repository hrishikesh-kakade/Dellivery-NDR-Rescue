"""Database tests need TEST_DATABASE_URL: an EMPTY database that may be wiped."""

import base64
import os
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest

from app import cases, store
from app.actions import confirm
from app.config import Settings
from app.runtime import Services
from app.tms.limiter import RateLimiter

from .mock_tms import MockTms

BACKEND = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL", "")
TABLES = (
    "tenants, cases, messages, actions, jobs, events, opt_outs, brand_config,"
    " chat_links, operators, settings"
)


@pytest.fixture(scope="session")
def migrated():
    if not URL:
        pytest.skip("TEST_DATABASE_URL not set")
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND,
        check=True,
        env={**os.environ, "DATABASE_URL": URL},
        capture_output=True,
    )


def make_settings(**extra):
    values = {
        "database_url": URL,
        "app_secret": "test-secret-0123456789",
        "encryption_key": base64.urlsafe_b64encode(b"k" * 32).decode(),
        "tms_base_url": "http://tms.test",
        "demo_tms_api_key": "test-tms-key",
        "public_base_url": "https://app.test",
        "worker_enabled": False,
    }
    return Settings(**{**values, **extra})


class World:
    """One mock TMS, one set of services, one tenant."""

    def __init__(self):
        self.tms = MockTms()
        # Limiter off: its own tests cover it. No real back-off sleeps.
        limiter = RateLimiter()
        limiter.acquire = lambda *a, **k: True
        limiter.penalize = lambda *a, **k: None
        self.s = Services(
            make_settings(), http=self.tms.client(), limiter=limiter, sleep=lambda _: None
        )
        self.db = self.s.db
        self.tenant = store.ensure_tenant(self.db, self.s.crypto, "test-tms-key")

    def sql(self, query, *args):
        with self.db.tx() as conn:
            cur = conn.execute(query, args)
            return cur.fetchall() if cur.description else None

    def case(self, awb="AWB1", **ndr):
        self.tms.add(awb, **ndr)
        self.s.ingestor.ingest_awb(self.tenant, awb)
        return self.sql("SELECT * FROM cases WHERE awb=%s ORDER BY attempted_at DESC", awb)[0]

    def reload(self, case):
        return self.sql("SELECT * FROM cases WHERE id=%s", case["id"])[0]

    def propose(self, case, action_type="reattempt", params=None):
        if params is None:
            params = {"date": (self.tms.today + timedelta(days=1)).isoformat(), "slot": "evening"}
        proposal_id = str(uuid.uuid4())
        with self.db.tx() as conn:
            locked = cases.lock_case(conn, self.tenant, case["id"])
            if locked["state"] == "NEW":
                cases.transition(conn, locked, "AWAITING_CUSTOMER")
            cases.propose(conn, locked, proposal_id, action_type, params)
        return proposal_id

    def yes(self, case, proposal_id):
        return confirm(self.db, self.s.crypto, self.tenant, case["id"], proposal_id)

    def action(self):
        (row,) = self.sql("SELECT * FROM actions")
        return row

    def job(self, type_="run_action"):
        (row,) = self.sql("SELECT * FROM jobs WHERE type=%s", type_)
        return row

    def drain(self, rounds=10):
        """Run everything, pulling delayed retries forward."""
        for _ in range(rounds):
            self.sql("UPDATE jobs SET run_at=now() WHERE status='queued' AND type='run_action'")
            if not self.s.worker.run_once():
                return

    def expire_leases(self):
        self.sql("UPDATE jobs SET lease_until=now() - interval '1 second' WHERE status='leased'")


@pytest.fixture
def world(migrated):
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    w = World()
    yield w
    w.db.close()
