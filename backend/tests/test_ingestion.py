import psycopg
import pytest
from fastapi.testclient import TestClient

from app import cases, store
from app.main import create_app

from .conftest import make_settings


def states(world):
    return {
        r["ndr_id"]: (r["state"], r["close_reason"])
        for r in world.sql("SELECT ndr_id, state, close_reason FROM cases")
    }


def test_duplicate_events_make_one_case(world):
    world.tms.add("AWB1")
    assert world.s.ingestor.poll_all(world.tenant) == 1
    assert world.s.ingestor.poll_all(world.tenant) == 0
    assert world.s.ingestor.poll_recent(world.tenant) == 0
    assert world.s.ingestor.ingest_awb(world.tenant, "AWB1") == 0
    assert len(world.sql("SELECT 1 FROM cases")) == 1
    assert len(world.sql("SELECT 1 FROM events WHERE type='ingested'")) == 1


def test_poll_follows_every_page(world):
    for i in range(120):
        world.tms.add(f"AWB{i}", phone=f"98765{i:05d}")
    assert world.s.ingestor.poll_all(world.tenant) == 120
    assert [p for m, p in world.tms.calls].count("/v1/ndr") == 3


def test_newer_ndr_supersedes_and_older_one_is_ignored(world):
    old = world.case(ndr_id="N1")
    proposal = world.propose(old)
    world.yes(old, proposal)
    world.case(ndr_id="N2", attempt_no=2, attempted_at="2026-12-23T10:00:00+05:30")
    assert states(world) == {"N1": ("CLOSED", "superseded"), "N2": ("NEW", None)}
    assert world.action()["result"] == {"reason": "superseded"}
    world.drain()
    assert world.tms.posts() == []
    world.tms.add("AWB1", ndr_id="N0", attempted_at="2026-12-20T10:00:00+05:30")
    world.s.ingestor.ingest_awb(world.tenant, "AWB1")
    assert states(world)["N0"] == ("CLOSED", "superseded")
    assert states(world)["N2"] == ("NEW", None)


def test_item_with_missing_fields_is_skipped(world):
    world.tms.add("AWB1")
    del world.tms.ndrs[0]["customer"]["phone"]
    assert world.s.ingestor.poll_all(world.tenant) == 0


def test_no_plaintext_personal_data_or_keys_at_rest(world):
    case = world.case()
    world.yes(
        case,
        world.propose(
            case,
            "address",
            {
                "line1": "77 Secret Lane",
                "landmark": "Blue gate",
                "city": "Bengaluru",
                "pincode": "560038",
            },
        ),
    )
    world.drain()
    dump = ""
    for table in ("tenants", "cases", "actions", "jobs", "events"):
        dump += str(world.sql(f"SELECT t::text FROM {table} t"))
    for secret in (
        "9876500001",
        "Test Person",
        "1 Test Street",
        "77 Secret Lane",
        "Blue gate",
        "test-tms-key",
    ):
        assert secret not in dump


def test_events_are_append_only(world):
    world.case()
    for statement in ("UPDATE events SET actor='x'", "DELETE FROM events"):
        with pytest.raises(psycopg.errors.RaiseException):
            world.sql(statement)


def test_job_cannot_point_at_another_tenants_case(world):
    case = world.case()
    other = store.ensure_tenant(world.db, world.s.crypto, "other-key")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        world.sql(
            "INSERT INTO jobs (type, dedupe_key, tenant_id, case_id) VALUES ('x','x',%s,%s)",
            other,
            case["id"],
        )


def test_one_live_reattempt_per_awb(world):
    case = world.case()
    world.yes(case, world.propose(case))
    with pytest.raises(psycopg.errors.UniqueViolation):
        world.sql(
            "INSERT INTO actions (id, case_id, tenant_id, awb, proposal_id, type, body,"
            " body_hash, idempotency_key) SELECT gen_random_uuid(), case_id, tenant_id, awb,"
            " 'p2', type, body, 'other', 'k2' FROM actions"
        )


def test_operator_release_is_refused_while_unresolved(world):
    case = world.case()
    world.yes(case, world.propose(case))
    world.sql("UPDATE cases SET state='NEEDS_OPS'")
    with pytest.raises(cases.NotAllowed):
        cases.release_to_ai(world.db, world.tenant, case["id"], "op1")
    world.sql("UPDATE actions SET state='FAILED'")
    cases.release_to_ai(world.db, world.tenant, case["id"], "op1")
    assert world.reload(case)["state"] == "AWAITING_CUSTOMER"


def test_webhook_needs_the_secret_token_and_only_hints(world, tmp_path, caplog):
    app = create_app(make_settings(static_dir=tmp_path / "none"))
    with TestClient(app) as client:
        token = world.s.webhook_url(world.tenant).rsplit("/", 1)[1]
        assert client.post("/api/webhooks/tms/wrong").status_code == 404
        assert (
            client.post(f"/api/webhooks/tms/{token}", content=b"not even json").status_code == 202
        )
    assert world.sql("SELECT 1 FROM cases") == []


def test_webhook_is_registered_once(world):
    world.s.setup_demo_tenant()
    world.s.setup_demo_tenant()
    world.drain()
    assert len(world.tms.webhooks) == 1 and world.tms.webhooks[0].startswith("https://app.test/")


def test_logs_hold_no_personal_data_or_keys(world, caplog):
    caplog.set_level("DEBUG", logger="tms")
    caplog.set_level("DEBUG", logger="worker")
    case = world.case()
    world.yes(case, world.propose(case))
    world.tms.fail("POST", "reattempt$", "500")
    world.drain()
    assert "reattempt" in caplog.text
    for secret in ("9876500001", "Test Person", "1 Test Street", "test-tms-key"):
        assert secret not in caplog.text
