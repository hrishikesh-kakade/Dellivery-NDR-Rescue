"""The Phase 2 gate: one write, lost response, duplicate event, crash recovery."""

import threading

import pytest

from app import jobs
from app.actions import ActionConflict, LeaseLost, confirm, request_opt_out


def booked(world, awb="AWB1"):
    return world.tms.shipments[awb]["next_attempt"]


def reattempts_on_timeline(world, awb="AWB1"):
    return [e for e in world.tms.shipments[awb]["timeline"] if e["event"] == "REATTEMPT_SCHEDULED"]


def confirmed(world, **ndr):
    case = world.case(**ndr)
    proposal = world.propose(case)
    world.yes(case, proposal)
    return case, proposal


# ---- exactly one write ----


def test_yes_writes_once_and_verifies_by_get(world):
    case, proposal = confirmed(world)
    assert world.tms.posts() == []  # nothing goes out before the worker runs
    assert world.action()["state"] == "PENDING" and world.job()["status"] == "queued"
    world.drain()
    assert world.action()["state"] == "VERIFIED"
    assert world.reload(case)["state"] == "RESOLVED"
    assert world.job()["status"] == "done"
    assert len(world.tms.posts("reattempt")) == 1 and len(reattempts_on_timeline(world)) == 1
    # A repeated yes returns the finished result and writes nothing.
    assert world.yes(case, proposal)["state"] == "VERIFIED"
    world.drain()
    assert len(world.tms.posts("reattempt")) == 1


def test_two_simultaneous_yes_make_one_action(world):
    case = world.case()
    proposal = world.propose(case)
    barrier, results = threading.Barrier(2), []

    def say_yes():
        barrier.wait()
        results.append(confirm(world.db, world.s.crypto, world.tenant, case["id"], proposal)["id"])

    threads = [threading.Thread(target=say_yes) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert len(results) == 2 and results[0] == results[1]
    world.drain()
    assert len(world.tms.writes) == 1


def test_yes_to_a_replaced_proposal_is_refused(world):
    case = world.case()
    old = world.propose(case)
    world.propose(case)
    with pytest.raises(ActionConflict):
        world.yes(case, old)
    assert world.sql("SELECT * FROM actions") == []


# ---- lost responses and TMS errors ----


@pytest.mark.parametrize(
    "kinds",
    [
        ("lost",),
        ("lost500",),
        ("lost", "lost", "lost"),
        ("500",),
        ("429",),
        ("timeout",),
        ("500", "lost"),
    ],
)
def test_bad_responses_still_book_exactly_once(world, kinds):
    case, _ = confirmed(world)
    world.tms.fail("POST", "reattempt$", *kinds)
    world.drain()
    assert world.action()["state"] == "VERIFIED"
    assert world.reload(case)["state"] == "RESOLVED"
    assert len(reattempts_on_timeline(world)) == 1
    assert {key for _, _, key in world.tms.writes} == {str(world.action()["id"])}


def test_unprovable_write_ends_unknown_then_needs_ops_then_reconciles(world):
    case, _ = confirmed(world)
    world.tms.fail("POST", "reattempt$", *["timeout"] * 40)
    world.drain()
    assert world.action()["state"] == "UNKNOWN"
    assert world.reload(case)["state"] == "NEEDS_OPS"
    assert world.job()["status"] == "dead"
    assert world.tms.writes == [] and world.job("reconcile_action")["status"] == "queued"
    posts = len(world.tms.posts())
    # The write turns out to have landed late; reconciliation only reads.
    action = world.action()
    body = world.s.crypto.decrypt(action["body"])
    world.tms.faults.clear()
    world.tms.client().post(
        "http://tms.test/v1/shipments/AWB1/reattempt",
        content=body,
        headers={"Authorization": "Bearer x", "Idempotency-Key": "late"},
    )
    world.sql("UPDATE jobs SET run_at=now() WHERE type='reconcile_action'")
    world.s.worker.run_once()
    assert world.action()["state"] == "VERIFIED"
    assert world.reload(case)["state"] == "RESOLVED"
    assert len(world.tms.posts()) == posts + 1  # only the one this test made


def test_rejected_write_fails_without_retry(world):
    case = world.case()
    world.yes(case, world.propose(case, params={"date": "2020-01-01", "slot": "morning"}))
    world.drain()
    assert world.action()["state"] == "FAILED"
    assert world.action()["result"] == {"reason": "BAD_DATE"}
    assert world.reload(case)["state"] == "NEEDS_OPS"
    assert len(world.tms.posts()) == 1


def test_acknowledged_is_never_resent(world, monkeypatch):
    confirmed(world)
    client_for = world.s.executor.client_for

    def read_back_fails(tenant_id):
        client = client_for(tenant_id)
        real_write = client.write

        def write(*args, **kwargs):
            answer = real_write(*args, **kwargs)
            world.tms.fail("GET", "shipments/AWB1$", "500", "500", "500", "500")
            return answer

        client.write = write
        return client

    monkeypatch.setattr(world.s.executor, "client_for", read_back_fails)
    world.s.worker.run_once()
    assert world.action()["state"] == "ACKNOWLEDGED"
    monkeypatch.setattr(world.s.executor, "client_for", client_for)
    world.drain()
    assert world.action()["state"] == "VERIFIED"
    assert len(world.tms.posts()) == 1


def test_rejected_resend_is_not_called_failed_without_a_successful_get(world):
    confirmed(world)
    world.sql("UPDATE actions SET state='IN_FLIGHT'")  # an earlier worker may have sent it
    world.tms.fail("POST", "reattempt$", "401")
    world.tms.fail("GET", "shipments/AWB1$", "500", "500", "500", "500")
    world.s.worker.run_once()
    assert world.action()["state"] == "IN_FLIGHT" and world.job()["status"] == "queued"


def test_tms_down_before_first_send_fails_as_not_sent(world):
    case, _ = confirmed(world)
    world.tms.fail("GET", "shipments/AWB1$", *["500"] * 40)
    world.drain()
    assert world.action()["state"] == "FAILED" and world.tms.posts() == []
    assert world.job()["status"] == "dead" and world.reload(case)["state"] == "NEEDS_OPS"


# ---- crash recovery and fencing ----


class Crash(BaseException):
    """Stands for the process dying: nothing gets to clean up."""


def test_crash_after_verified_before_job_done_writes_nothing_more(world, monkeypatch):
    case, _ = confirmed(world)
    real_finish = jobs.finish

    def die(*args, **kwargs):
        raise Crash

    monkeypatch.setattr(jobs, "finish", die)
    with pytest.raises(Crash):
        world.s.worker.run_once()
    assert world.action()["state"] == "VERIFIED" and world.job()["status"] == "leased"
    monkeypatch.setattr(jobs, "finish", real_finish)
    assert not world.s.worker.run_once()  # lease still held: nobody takes it
    calls = len(world.tms.calls)
    world.expire_leases()
    assert world.s.worker.run_once()
    assert world.job()["status"] == "done"
    assert len(world.tms.calls) == calls and len(world.tms.writes) == 1


@pytest.mark.parametrize("applied", [True, False])
def test_crash_while_in_flight_resends_the_same_key_and_body(world, monkeypatch, applied):
    case, _ = confirmed(world)
    original = world.s.executor.client_for

    def dies_at_post(tenant_id):
        client = original(tenant_id)
        real_write = client.write

        def write(*args, **kwargs):
            if applied:
                real_write(*args, **kwargs)
            raise Crash

        client.write = write
        return client

    monkeypatch.setattr(world.s.executor, "client_for", dies_at_post)
    with pytest.raises(Crash):
        world.s.worker.run_once()
    assert world.action()["state"] == "IN_FLIGHT"
    monkeypatch.setattr(world.s.executor, "client_for", original)
    world.expire_leases()
    world.drain()
    assert world.action()["state"] == "VERIFIED"
    assert len(world.tms.writes) == 1 and len(reattempts_on_timeline(world)) == 1


def test_old_in_flight_action_is_read_not_resent(world):
    case, _ = confirmed(world)
    world.sql("UPDATE actions SET state='IN_FLIGHT', created_at=now() - interval '1 day'")
    world.drain()
    assert world.action()["state"] == "UNKNOWN"
    assert world.tms.posts() == [] and world.reload(case)["state"] == "NEEDS_OPS"


def test_stale_worker_cannot_touch_job_or_action(world):
    confirmed(world)
    first = jobs.claim(world.db)
    world.expire_leases()
    second = jobs.claim(world.db)
    assert second["lease_generation"] == first["lease_generation"] + 1
    assert not jobs.finish(world.db, first)
    assert not jobs.requeue(world.db, first, 0, False, "stale")
    with pytest.raises(LeaseLost):
        world.s.executor.run_action(first)
    assert world.action()["state"] == "PENDING" and world.tms.posts() == []
    world.s.executor.run_action(second)
    assert world.action()["state"] == "VERIFIED"


def test_job_that_keeps_crashing_settles_the_action_before_dying(world):
    case, _ = confirmed(world)
    world.sql("UPDATE actions SET state='IN_FLIGHT'")
    world.sql("UPDATE jobs SET attempts=%s", jobs.MAX_ATTEMPTS)
    world.s.worker.run_once()
    assert (world.action()["state"], world.job()["status"]) == ("UNKNOWN", "dead")
    assert world.reload(case)["state"] == "NEEDS_OPS" and world.tms.posts() == []


# ---- reasons not to write ----


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"status": "RTO_CONFIRMED"}, "stale_status_not_ndr"),
        (
            {"next_attempt": {"date": "2026-12-25", "slot": "morning"}},
            "stale_attempt_already_booked",
        ),
        ({"opted_out": True}, "stale_opted_out"),
    ],
)
def test_stale_shipment_blocks_the_write(world, change, reason):
    case, _ = confirmed(world)
    world.tms.shipments["AWB1"].update(change)
    world.drain()
    assert world.action()["state"] == "FAILED" and world.action()["result"]["reason"] == reason
    assert world.tms.posts() == [] and world.reload(case)["state"] == "NEEDS_OPS"


def test_takeover_cancels_a_pending_write(world):
    case, _ = confirmed(world)
    world.sql("UPDATE cases SET control_mode='human'")
    world.drain()
    assert world.action()["result"] == {"reason": "takeover"} and world.tms.posts() == []
    assert world.reload(case)["state"] == "NEEDS_OPS"


@pytest.mark.parametrize(
    "switch",
    [
        "INSERT INTO settings VALUES ('kill_switch','on')",
        "INSERT INTO brand_config (tenant_id, brand, paused) "
        "SELECT id, 'Wakefit', true FROM tenants",
    ],
)
def test_pause_keeps_the_write_queued_without_using_attempts(world, switch):
    confirmed(world)
    world.sql(switch)
    world.drain(rounds=12)
    assert world.tms.posts() == [] and world.action()["state"] == "PENDING"
    assert world.job()["status"] == "queued" and world.job()["attempts"] == 0
    world.sql("DELETE FROM settings")
    world.sql("DELETE FROM brand_config")
    world.drain()
    assert world.action()["state"] == "VERIFIED"


def test_booking_replaced_by_someone_else_goes_to_ops(world):
    case, _ = confirmed(world)
    world.sql("UPDATE actions SET state='IN_FLIGHT'")
    body = world.s.crypto.decrypt(world.action()["body"])
    headers = {"Authorization": "Bearer x"}
    url = "http://tms.test/v1/shipments/AWB1/reattempt"
    world.tms.client().post(
        url, content=body, headers={**headers, "Idempotency-Key": str(world.action()["id"])}
    )
    world.tms.shipments["AWB1"]["next_attempt"] = {"date": "2030-01-01", "slot": "morning"}
    world.drain()
    assert world.action()["result"] == {"overwritten": True}
    assert world.reload(case)["state"] == "NEEDS_OPS"


# ---- the other write types ----


@pytest.mark.parametrize(
    "action_type,params,path",
    [
        (
            "address",
            {
                "line1": "2 New Road",
                "landmark": "Near park",
                "city": "Bengaluru",
                "pincode": "560038",
            },
            "address",
        ),
        ("prepaid", {}, "payment-mode"),
        ("rto", {}, "rto"),
    ],
)
def test_other_writes_verify(world, action_type, params, path):
    case = world.case()
    world.yes(case, world.propose(case, action_type, params))
    world.drain()
    assert world.action()["state"] == "VERIFIED" and len(world.tms.posts(path)) == 1
    assert world.reload(case)["state"] == "RESOLVED"
    flagged = world.sql("SELECT 1 FROM events WHERE type='no_attempt_booked'")
    assert bool(flagged) == (action_type != "rto")


def test_stop_cancels_pending_write_opts_out_and_closes(world):
    case, _ = confirmed(world)
    first = request_opt_out(world.db, world.s.crypto, world.tenant, case["id"])
    assert request_opt_out(world.db, world.s.crypto, world.tenant, case["id"])["id"] == first["id"]
    world.drain()
    assert world.tms.posts("reattempt") == [] and len(world.tms.posts("opt-out")) == 1
    assert (world.reload(case)["state"], world.reload(case)["close_reason"]) == (
        "CLOSED",
        "opted_out",
    )
    # A later NDR for the same phone opens no outreach.
    later = world.case("AWB2")
    assert (later["state"], later["close_reason"]) == ("CLOSED", "opted_out")
