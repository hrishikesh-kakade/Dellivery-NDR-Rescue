"""Payment reversal requests, the TEAM label, operator changes to resolved cases, passwords."""
# ruff: noqa: F811  (pytest fixtures are imported, then named as arguments)
import pytest

from app import api

from .test_agent import app, frozen, start  # noqa: F401
from .test_fixes import case_id, login

AWB = "DLVCF74100684"  # the reported shipment, on the mock TMS only


def row(world):
    return world.sql("SELECT * FROM cases")[0]


def ledger(world):
    return [(a["type"], a["state"]) for a in
            world.sql("SELECT type, state FROM actions ORDER BY created_at")]


def get(client, path):
    r = client.get(f"/api/console{path}")
    assert r.status_code == 200, r.text
    return r.json()


def reported(client, world, *, booked=True):
    plain = world.tms.add

    def add(awb, **kwargs):
        item = plain(awb, **kwargs)
        item["reason_code"] = "COD_NOT_READY"
        return item

    world.tms.add = add
    try:
        say, _ = start(client, world, AWB)
    finally:
        world.tms.add = plain
    say("I want to pay by UPI")
    say("yes")
    if booked:
        say("tomorrow evening")
        say("yes")
    return say


@pytest.mark.parametrize("text", [
    "change my payment back to COD", "I want cash on delivery again",
    "Actually I will pay cash", "COD kar do", "कैश में दूंगा",
])
def test_going_back_to_cash_after_resolution_is_only_queued(app, world, text):
    client, _ = app
    say = reported(client, world)
    before = (ledger(world), len(world.tms.posts()), world.tms.shipments[AWB]["payment_mode"])
    assert row(world)["state"] == "RESOLVED" and len(before[0]) == 2
    assert say(text) and say(text)
    assert say("yes")  # repeats the booked result; never a reversal
    assert (ledger(world), len(world.tms.posts()),
            world.tms.shipments[AWB]["payment_mode"]) == before
    assert row(world)["state"] == "RESOLVED"
    assert world.sql("SELECT count(*) AS n FROM events WHERE type='change_request'")[0]["n"] == 1
    login(client)
    (item,) = get(client, "/attention")["items"]
    assert item["kind"] == "change_request" and "cash" in item["reason"]
    assert item["awb"] == AWB
    detail = get(client, f"/cases/{case_id(world, AWB)}")["case"]
    assert detail["change_requested"] and not detail["needs_review"]


def test_operator_marks_the_request_reviewed(app, world):
    client, _ = app
    say = reported(client, world)
    say("COD please")
    post = login(client)
    path = f"/cases/{case_id(world, AWB)}/reviewed"
    before = ledger(world)
    assert post(path, {}).status_code == 200
    assert get(client, "/attention")["total"] == 0 and ledger(world) == before
    assert post(path, {}).status_code == 409


def test_cash_before_the_delivery_is_booked_books_nothing(app, world):
    say = reported(app[0], world, booked=False)
    reply = say("cash on delivery tomorrow evening")[0]
    assert "not made" in reply
    assert ledger(world) == [("prepaid", "VERIFIED")] and not world.tms.posts("reattempt")


@pytest.mark.parametrize("text", [
    "I need help", "connect me to support", "can someone call me", "agent",
])
def test_help_in_other_words_does_not_label(app, world, text):
    client, _ = app
    say, _ = start(client, world)
    for _ in range(4):  # repeating it never ends in a handover either
        assert "TEAM" in say(text)[0]
    assert row(world)["state"] == "AWAITING_CUSTOMER"
    login(client)
    assert get(client, "/cases?state=NEEDS_REVIEW")["total"] == 0
    assert get(client, "/attention")["total"] == 0


def test_team_labels_needs_review_and_the_ai_stops(app, world):
    client, _ = app
    say, _ = start(client, world)
    say("team")
    assert say("hello") == [] and say("tomorrow evening") == [] and world.tms.posts() == []
    login(client)
    (listed,) = get(client, "/cases?state=NEEDS_REVIEW")["cases"]
    assert listed["needs_review"]
    assert get(client, "/cases?state=NEEDS_OPS")["total"] == 0
    assert get(client, "/cases?metric=escalated")["total"] == 1
    assert get(client, "/overview")["metrics"]["escalated"] == 1
    assert get(client, f"/cases/{listed['id']}")["case"]["needs_review"]


def test_a_system_handover_is_not_needs_review(app, world):
    client, _ = app
    say, _ = start(client, world)
    say("tomorrow evening")
    world.tms.fail("POST", "reattempt$", *["timeout"] * 40)
    say("yes")
    login(client)
    assert get(client, "/cases?state=NEEDS_OPS")["total"] == 1
    assert get(client, "/cases?state=NEEDS_REVIEW")["total"] == 0


@pytest.mark.parametrize("what,state", [("reopen", "NEEDS_OPS"), ("close", "CLOSED")])
def test_operator_can_change_a_resolved_case(app, world, what, state):
    client, _ = app
    say = reported(client, world)
    post = login(client)
    path = f"/cases/{case_id(world, AWB)}/{what}"
    before = (ledger(world), len(world.tms.posts()))
    assert post(path, {"text": ""}).status_code == 409
    assert post(path, {"text": "customer called"}).status_code == 200
    assert row(world)["state"] == state
    assert (ledger(world), len(world.tms.posts())) == before
    if what == "reopen":
        assert row(world)["control_mode"] == "human" and say("tomorrow evening") == []
    assert post(path, {"text": "again"}).status_code == 409


def test_an_open_case_cannot_be_closed_this_way(app, world):
    start(app[0], world)
    post = login(app[0])
    assert post(f"/cases/{case_id(world)}/close", {"text": "x"}).status_code == 409


def change(post, current="pw-for-test", new="new-password-1", confirm=None):
    return post("/password", {"current": current, "new": new,
                              "confirm": new if confirm is None else confirm})


def sign_in(client, password):
    api._hits.clear()
    return client.post("/api/console/login",
                       json={"username": "ops", "password": password}).status_code


@pytest.mark.parametrize("fields,status", [
    ({"current": "wrong"}, 403), ({"confirm": "something-else"}, 422),
    ({"new": "short"}, 422), ({"new": "pw-for-test"}, 422),
])
def test_a_refused_password_change_changes_nothing(app, fields, status):
    client, _ = app
    post = login(client)
    assert change(post, **fields).status_code == status
    assert sign_in(client, "pw-for-test") == 200


def test_the_new_password_replaces_the_old_and_stays(app, world):
    client, _ = app
    post = login(client)
    assert change(post).status_code == 200
    assert sign_in(client, "pw-for-test") == 401
    assert sign_in(client, "new-password-1") == 200
    assert sign_in(client, "new-password-1") == 200  # a second login does not reset it
    stored = str(world.sql("SELECT * FROM operators")) + str(world.sql("SELECT * FROM settings"))
    assert "new-password-1" not in stored and "pw-for-test" not in stored
    events = str(world.sql("SELECT data FROM events WHERE type='password_changed'"))
    assert "new-password" not in events


def test_a_new_environment_password_takes_over_again(app):
    client, s = app
    change(login(client))
    object.__setattr__(s.settings, "console_password", "reset-from-environment")
    assert sign_in(client, "reset-from-environment") == 200
    assert sign_in(client, "new-password-1") == 401


def test_changing_the_password_needs_a_login(app):
    assert app[0].post("/api/console/password", json={}, headers={"x-console": "1"}
                       ).status_code == 401
