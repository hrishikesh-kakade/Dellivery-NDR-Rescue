"""AI switched off: rule replies, operator booking and resolution, STOP, contact and release."""
import pytest

from tests.test_agent import app, frozen, start  # noqa: F401
from tests.test_fixes import case_id, kill_switch, login


class Spy:
    enabled, model, base_url, last_ok, last_error = True, "spy", "http://model/v1", None, ""

    def __init__(self):
        self.calls = 0

    def read(self, *a, **k):
        self.calls += 1


def off(app, world, **kwargs):  # noqa: F811
    say, _ = start(app[0], world, **kwargs)
    app[1].agent.llm = spy = Spy()
    kill_switch(world, "on")
    return say, spy


def state(world):
    return world.sql("SELECT state FROM cases ORDER BY awb")[0]["state"]


def resolve(post, cid, **more):
    return post(f"/cases/{cid}/resolve",
                {"text": "checked the TMS", "outcome": "other", "verified_in_tms": True, **more})


@pytest.mark.parametrize("text,expected", [
    ("when do i get delivery", "No new delivery attempt is booked"),
    ("delivery", "No new delivery attempt is booked"),
    ("who do i contact", "reply TEAM"),
    ("connect me to customer support", "reply TEAM"),
    ("tomorrow evening", "Please confirm"),
    ("tomorrow", "morning"),
    ("evening", "day"),
    ("qwerty zzz", "only help with this delivery"),
    ("TEAM please", "only help with this delivery"),
])
def test_rules_answer_with_ai_off(app, world, text, expected):  # noqa: F811
    say, spy = off(app, world)
    reply = " ".join(say(text))
    assert expected in reply and "cannot make changes" not in reply
    assert spy.calls == 0 and world.tms.posts() == []
    assert not world.sql("SELECT 1 FROM events WHERE type='escalated'")


def test_team_word_and_stop_with_ai_off(app, world):  # noqa: F811
    say, spy = off(app, world)
    assert "support team" in say("TEAM")[0]
    assert world.sql("SELECT 1 FROM events WHERE type='escalated'")
    assert "opted out" in say("STOP")[0]
    assert world.sql("SELECT 1 FROM opt_outs") and spy.calls == 0


def test_payment_request_is_confirmed_then_held(app, world):  # noqa: F811
    say, _ = off(app, world)
    world.sql("UPDATE cases SET reason_code='COD_NOT_READY'")
    assert "online payment" in say("I want to pay online")[0]
    assert "Nothing is booked" in say("yes")[0]
    assert state(world) == "NEEDS_OPS" and world.tms.posts() == []


def test_needs_ops_case_still_takes_a_day_and_confirms(app, world):  # noqa: F811
    say, _ = off(app, world)
    world.sql("UPDATE cases SET state='NEEDS_OPS'")
    assert "Please confirm" in say("yes deliver it tomorrow evening")[0]
    assert "Nothing is booked" in say("yes")[0]
    assert world.tms.posts() == []


def test_operator_books_the_confirmed_slot_once(app, world):  # noqa: F811
    say, _ = off(app, world)
    say("tomorrow evening")
    say("yes")
    post, cid = login(app[0]), case_id(world)
    detail = app[0].get(f"/api/console/cases/{cid}").json()
    assert detail["ai_off"] and detail["confirmed_request"]["slot"] == "evening"
    done = post(f"/cases/{cid}/book", {})
    assert done.status_code == 200 and done.json()["verified"], done.text
    assert post(f"/cases/{cid}/book", {}).status_code == 409
    assert len(world.tms.posts("reattempt")) == 1 and state(world) == "RESOLVED"
    write = app[0].get(f"/api/console/cases/{cid}").json()["actions"][0]
    assert write["origin"] == "operator" and write["actor"].startswith("operator:")


def test_agent_write_is_labelled_agent(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    say("yes")
    login(app[0])
    write = app[0].get(f"/api/console/cases/{case_id(world)}").json()["actions"][0]
    assert write["origin"] == "agent" and write["actor"] is None


@pytest.mark.parametrize("from_state", ["NEW", "NEEDS_OPS"])
def test_resolve_records_a_verification_and_no_write(app, world, from_state):  # noqa: F811
    off(app, world)
    world.sql("UPDATE cases SET state=%s", from_state)
    post, cid = login(app[0]), case_id(world)
    assert resolve(post, cid).status_code == 200
    event = world.sql("SELECT actor, data FROM events WHERE type='tms_verification'")[0]
    assert event["actor"].startswith("operator:") and event["data"]["write"] is False
    assert state(world) == "RESOLVED" and world.tms.posts() == []
    assert not world.sql("SELECT 1 FROM actions")
    listed = app[0].get("/api/console/cases?state=RESOLVED").json()
    assert listed["total"] == 1


@pytest.mark.parametrize("body", [
    {"text": " "}, {"verified_in_tms": False}, {"outcome": ""},
    {"outcome": "reattempt_booked", "date": "2030-01-01", "slot": "evening"},
    {"outcome": "prepaid_switched"}, {"outcome": "return_confirmed"},
    {"outcome": "address_corrected"}, {"outcome": "customer_contacted"},
])
def test_resolve_without_evidence_is_refused(app, world, body):  # noqa: F811
    off(app, world)
    post, cid = login(app[0]), case_id(world)
    before = state(world)
    assert resolve(post, cid, **body).status_code == 409
    assert state(world) == before and not world.sql(
        "SELECT 1 FROM events WHERE type='tms_verification'")


def test_resolve_with_a_matching_booking(app, world):  # noqa: F811
    off(app, world)
    world.tms.shipments["AWB1"]["next_attempt"] = {"date": "2030-01-01", "slot": "evening"}
    post, cid = login(app[0]), case_id(world)
    assert resolve(post, cid, outcome="reattempt_booked", date="2030-01-01",
                   slot="evening").status_code == 200


def test_tms_opt_out_blocks_the_phone_everywhere(app, world):  # noqa: F811
    start(app[0], world, "AWB1")
    start(app[0], world, "AWB2")  # same phone
    world.tms.shipments["AWB1"]["opted_out"] = True
    post = login(app[0])
    cid = str(world.sql("SELECT id FROM cases WHERE awb='AWB1'")[0]["id"])
    assert resolve(post, cid).status_code == 409
    body = app[0].get("/api/console/optouts").json()
    assert body["phones"] == 1 and {c["awb"] for c in body["cases"]} == {"AWB1", "AWB2"}
    assert body["cases"][0]["phone"].startswith("******")
    other = str(world.sql("SELECT id FROM cases WHERE awb='AWB2'")[0]["id"])
    for what, data in (("send", {"text": "hello"}), ("outreach", {}), ("release", {})):
        assert post(f"/cases/{other}/{what}", data).status_code == 409, what


def test_old_opted_out_cases_are_backfilled(app, world):  # noqa: F811
    from app import store
    start(app[0], world)
    world.sql("UPDATE cases SET state='CLOSED', close_reason='opted_out'")
    s = app[1]
    store.backfill_opt_outs(s.db, world.tenant)
    store.backfill_opt_outs(s.db, world.tenant)
    assert len(world.sql("SELECT 1 FROM opt_outs")) == 1


@pytest.mark.parametrize("ai_off", [True, False])
def test_contact_now_sends_once(app, world, ai_off):  # noqa: F811
    start(app[0], world)
    world.sql("UPDATE cases SET state='NEW'")
    world.sql("DELETE FROM messages")
    # A queued job must not swallow the click.
    world.sql("INSERT INTO jobs (type, dedupe_key, tenant_id, case_id, run_at) SELECT 'outreach',"
              " 'outreach:' || id, tenant_id, id, now() + interval '1 day' FROM cases")
    if ai_off:
        kill_switch(world, "on")
    post, cid = login(app[0]), case_id(world)
    assert post(f"/cases/{cid}/outreach", {}).status_code == 200
    assert post(f"/cases/{cid}/outreach", {}).status_code == 409
    assert len(world.sql("SELECT 1 FROM messages WHERE direction='out'")) == 1


def test_release_is_refused_while_ai_is_off(app, world):  # noqa: F811
    off(app, world)
    post, cid = login(app[0]), case_id(world)
    post(f"/cases/{cid}/takeover", {})
    refused = post(f"/cases/{cid}/release", {})
    assert refused.status_code == 409 and "Enable AI" in refused.json()["detail"]
    world.sql("UPDATE cases SET state='NEEDS_OPS'")
    assert post(f"/cases/{cid}/release", {}).status_code == 409
    kill_switch(world, "off")
    assert post(f"/cases/{cid}/release", {}).status_code == 200
