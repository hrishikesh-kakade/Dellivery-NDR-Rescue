"""Regressions for the issues found in manual QA, and natural phrasing."""
import json

import httpx
import pytest

from app import nlu
from app.llm import Interpreter

from .test_agent import NOW, app, frozen, start  # noqa: F401


def login(client):
    client.post("/api/console/login", json={"username": "ops", "password": "pw-for-test"})

    def post(path, body):
        return client.post(f"/api/console{path}", json=body, headers={"x-console": "1"})

    return post


def case_id(world, awb="AWB1"):
    return str(world.sql("SELECT id FROM cases WHERE awb=%s", awb)[0]["id"])


def kill_switch(world, value):
    world.sql("INSERT INTO settings VALUES ('kill_switch', %s) ON CONFLICT (key)"
              " DO UPDATE SET value=excluded.value", value)


@pytest.mark.parametrize("text", ["Sure, that's fine", "That sounds good.", "Yes, go ahead.",
                                  "works for me", "ok go ahead please"])
def test_natural_agreement(text):
    assert nlu.is_yes(text)


@pytest.mark.parametrize("text", ["that is not fine", "sounds good but make it morning",
                                  "is that fine?", "maybe", "fine but later"])
def test_hesitation_is_not_agreement(text):
    assert not nlu.is_yes(text)


@pytest.mark.parametrize("text", ["Please don't contact me again", "Don't call me again.",
                                  "no more messages", "never call me"])
def test_natural_opt_out(text):
    assert nlu.is_stop_paraphrase(text)


@pytest.mark.parametrize("text", ["don't call me, just message", "I am near the bus stop"])
def test_not_an_opt_out(text):
    assert not nlu.is_stop(text) and not nlu.is_stop_paraphrase(text)


def test_natural_delivery_time(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    reply = say("Can you deliver it on Wednesday after 6?")[0]
    assert "23 Dec" in reply and "evening" in reply and world.tms.posts() == []
    assert say("That sounds good.")[0].startswith("Done")


def test_a_day_they_are_away_is_never_proposed(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    reply = say("I won't be available tomorrow")[0]
    assert reply.startswith("Which day")
    assert "24 Dec" in say("I am not home tomorrow, come day after tomorrow evening")[0]
    assert world.tms.posts() == []


def test_question_is_answered(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    assert "courier" in say("Can you explain what happened?")[0].lower()


def test_repeat_yes_says_already_confirmed(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    say("yes")
    assert "already confirmed" in say("yes")[0]


def test_failing_write_respects_retry_delays(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    world.tms.fail("POST", "reattempt$", *["500"] * 60)
    assert "could not confirm" in say("yes")[0]
    assert len(world.tms.posts("reattempt")) == 6  # two rounds, 5 s apart, not fifteen
    assert world.action()["state"] == "UNKNOWN"


def test_kill_switch_answers_and_keeps_the_proposal(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    kill_switch(world, "on")
    assert "Nothing is booked" in say("yes")[0]
    assert world.tms.posts() == [] and world.sql("SELECT * FROM actions") == []
    kill_switch(world, "off")
    assert "with our team" in say("yes")[0]  # held for a person; never written by itself
    assert world.tms.posts() == []


def test_brand_pause_uses_real_spelling(app, world):  # noqa: F811
    start(app[0], world)
    post = login(app[0])
    assert post("/pause", {"on": True, "brand": "wakefit"}).status_code == 200
    assert world.sql("SELECT brand FROM brand_config WHERE paused")[0]["brand"] == "Wakefit"
    assert post("/pause", {"on": True, "brand": "nobody"}).status_code == 404


def test_search_is_partial_and_ignores_case(app, world):  # noqa: F811
    start(app[0], world)
    login(app[0])
    for query in ("q=wake", "q=awb1", "brand=WAKEFIT", "awb=wb"):
        assert app[0].get(f"/api/console/cases?{query}").json()["total"] == 1, query
    assert app[0].get("/api/console/cases?q=%25").json()["total"] == 0


def test_operator_guards_on_unknown_write(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    world.tms.fail("POST", "reattempt$", *["500"] * 60)
    say("yes")
    post, cid = login(app[0]), case_id(world)
    assert post(f"/cases/{cid}/release", {}).status_code == 409
    assert post(f"/cases/{cid}/resolve", {"text": "called"}).status_code == 409
    check = post(f"/cases/{cid}/reconcile", {}).json()
    assert check["verified"] is False and "Still unproven" in check["message"]
    # An unproven write can no longer be resolved over, even with a full verification.
    refused = post(f"/cases/{cid}/resolve", {"text": "called", "outcome": "other",
                                             "verified_in_tms": True, "confirm_unproven": True})
    assert refused.status_code == 409 and "unproven" in refused.json()["detail"]
    assert world.sql("SELECT state FROM cases")[0]["state"] == "NEEDS_OPS"


def test_console_overview_and_timeline(app, world):  # noqa: F811
    say, _ = start(app[0], world)
    say("tomorrow evening")
    say("yes")
    login(app[0])
    info = app[0].get("/api/console/overview").json()
    assert info["brands"] == ["Wakefit"] and len(info["series"]) == 24
    detail = app[0].get(f"/api/console/cases/{case_id(world)}?shipment=true").json()
    assert detail["shipment"]["timeline"][-1]["event"] == "REATTEMPT_SCHEDULED"
    assert detail["phone_opted_out"] is False


def model(intent, **extra):
    answer = {"intent": intent, "day_offset": None, "slot": None, **extra}

    def handle(request):
        return httpx.Response(200, json={"choices": [{"message": {"content":
                                                                  json.dumps(answer)}}]})

    return Interpreter("http://llm.test", "", "m",
                       httpx.Client(transport=httpx.MockTransport(handle)))


def test_model_reads_what_rules_cannot(app, world):  # noqa: F811
    client, s = app
    say, _ = start(client, world)
    s.agent.llm = model("reattempt", day_offset=2, slot="morning")
    assert "24 Dec" in say("whenever the sun is up in two sleeps")[0]
    s.agent.llm = model("confirm")
    assert say("hmm maybe")[0] and world.tms.posts() == []  # guard beats the model
    assert say("make it so")[0].startswith("Done")


def test_model_confirm_without_a_proposal_writes_nothing(app, world):  # noqa: F811
    client, s = app
    say, _ = start(client, world)
    s.agent.llm = model("confirm")
    say("make it so")
    assert world.tms.posts() == [] and world.sql("SELECT * FROM actions") == []


assert NOW.weekday() == 1  # Tuesday: the dates above depend on it
