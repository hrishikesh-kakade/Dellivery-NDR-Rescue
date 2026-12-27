"""Context, corrections, hedging, the model's role and the console's live data."""
import json
from datetime import date, datetime

import httpx
import pytest

from app import clock, nlu
from app.llm import Interpreter

from .test_agent import app, frozen, start  # noqa: F401
from .test_fixes import case_id, login, model

SUNDAY = datetime(2026, 12, 27, 1, 30, tzinfo=clock.IST)


@pytest.mark.parametrize("text,left", [
    ("kal nai parso", "parso"), ("kal nahi, parso", "parso"), ("Nahi, kal nahi", ""),
    ("not tomorrow, the day after", "day after"), ("कल नहीं, परसों", "परसों"),
    ("aaj nahi kal shaam", "kal shaam"),
])
def test_rejected_days_are_dropped(text, left):
    rest, rejected = nlu.drop_negated(text)
    assert rejected
    assert nlu.day(rest, SUNDAY.date()) == nlu.day(left, SUNDAY.date())


def test_past_absence_is_not_a_rejection():
    assert not nlu.drop_negated("main kal nahi tha, parso aao")[0] == "parso aao"
    assert nlu.drop_negated("kal nahi tha")[1] is False


def test_day_after_tomorrow_shorthand():
    assert nlu.day("day after", date(2026, 12, 27)) == date(2026, 12, 29)


@pytest.mark.parametrize("text", [
    "i think tomorrow should work", "maybe kal", "shayad parso", "kal ho sakta hai",
])
def test_hedged_replies_are_never_consent(text):
    assert nlu.is_tentative(text) and nlu.blocks_consent(text) and not nlu.is_yes(text)


@pytest.mark.parametrize("text", [
    "agle hafte", "Can I receive it next week?", "अगले हफ्ते", "அடுத்த வாரம்", "5 din baad",
])
def test_requests_beyond_the_window(text):
    assert nlu.beyond_window(text)


def test_model_retries_once_then_gives_up():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500)

    model = Interpreter("http://model/v1", "k", "m",
                        http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert model.read("hello there", []) is None
    assert len(calls) == 2 and model.last_ok is False


@pytest.mark.parametrize("offset", [True, -1, 99, "1"])
def test_model_day_offset_is_checked(offset):
    body = {"choices": [{"message": {"content": json.dumps(
        {"intent": "reattempt", "day_offset": offset, "slot": "night", "tentative": "yes"})}}]}
    model = Interpreter("http://model/v1", "", "m", http=httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))))
    assert model.read("x y z", []) == {"intent": "reattempt", "day_offset": None,
                                       "slot": None, "tentative": False}


@pytest.fixture
def sunday(app, world):  # noqa: F811
    clock.freeze(SUNDAY)
    world.tms.today = SUNDAY.date()
    return app


def last_turn(world):
    rows = world.sql("SELECT data FROM events WHERE type='turn' ORDER BY id DESC LIMIT 1")
    return rows[0]["data"]


def start_reason(client, world, reason):
    """Like start(), for a case that did not fail because nobody was reached."""
    plain = world.tms.add

    def add(awb, **kwargs):
        item = plain(awb, **kwargs)
        item["reason_code"] = reason
        return item

    world.tms.add = add
    try:
        return start(client, world)
    finally:
        world.tms.add = plain


def test_reported_conversation_keeps_context(sunday, world):
    say, _ = start_reason(sunday[0], world, "CUSTOMER_REFUSED")
    first = say("i think kal thik rahega")[0]
    assert "28 Dec" in first and "29 Dec" not in first
    assert "29 Dec" in say("kal nai parso")[0]
    assert "TEAM" in say("agle hafte ho sakta hai")[0]
    assert "29 Dec" in say("parso shaam")[0]
    assert world.tms.posts() == []
    assert say("haan")[0].startswith("Ho gaya")
    assert [(a, b["date"], b["slot"]) for _, a, b in world.tms.bodies] == [
        ("reattempt", "2026-12-29", "evening")]


def test_rejecting_the_proposed_day_never_books_it(sunday, world):
    say, _ = start(sunday[0], world)
    say("kal shaam")
    reply = say("nahi, kal nahi")[0]
    assert "Confirm" not in reply
    say("haan")
    assert world.tms.posts() == []


def test_correction_keeps_the_time(sunday, world):
    say, _ = start(sunday[0], world)
    say("tomorrow evening")
    reply = say("not tomorrow, day after")[0]
    assert "evening" in reply
    say("day after")
    assert world.tms.posts() == []


@pytest.mark.parametrize("text", ["Office se aane ke baad", "Deliver it after my shift"])
def test_after_work_is_evening_and_asks_the_day(sunday, world, text):
    say, _ = start(sunday[0], world)
    say(text)
    assert last_turn(world)["slot"] == "evening" and world.tms.posts() == []


def test_model_gets_context_and_records_the_turn(sunday, world):
    client, s = sunday
    say, _ = start(client, world)
    seen = []
    real = model("reattempt", day_offset=1, slot="evening", tentative=False)
    plain = real.read

    def spy(text, secrets, context=""):
        seen.append(context)
        return plain(text, secrets, context)

    real.read = spy
    s.agent.llm = real
    assert "28 Dec" in say("once my chores are wrapped up the following day")[0]
    assert "27 December 2026" in seen[0] and "which day and time" in seen[0]
    turn = last_turn(world)
    assert turn["llm"] == "ok" and turn["intent"] == "reattempt" and world.tms.posts() == []
    assert "chores" not in json.dumps(turn)


def test_model_beyond_window_is_refused(sunday, world):
    client, s = sunday
    say, _ = start(client, world)
    s.agent.llm = model("reattempt", day_offset=9, slot="morning")
    assert "TEAM" in say("once the festival is over")[0] and world.tms.posts() == []


def test_time_survives_a_request_beyond_the_window(sunday, world):
    say, _ = start(sunday[0], world)
    say("next week evening")
    assert "28 Dec" in say("tomorrow")[0]
    assert last_turn(world)["to"] == "AWAITING_CONFIRMATION" and world.tms.posts() == []


def test_address_case_asks_the_model_only_about_non_addresses(sunday, world):
    client, s = sunday
    say, _ = start_reason(client, world, "ADDRESS_ISSUE")
    seen = []
    fake = model("question")
    plain = fake.read
    fake.read = lambda text, *a: seen.append(text) or plain(text, *a)
    s.agent.llm = fake
    say("flat behind the big temple in Gandhi Nagar")
    assert seen == []
    assert "Courier" in say("kuch samajh nahi aaya ye sab kisliye")[0]
    assert len(seen) == 1


def test_overview_shows_live_truth(sunday, world):
    client, s = sunday
    say, _ = start(client, world)
    post = login(client)
    say("hello there friend")
    info = client.get("/api/console/overview").json()
    assert info["ai"]["status"] == "active" and info["ai"]["model"] is None
    assert info["latest_message"]["author"] == "agent"
    assert info["now"]["processing"] == [] and info["now"]["latest"]["handler"] == "ai"
    assert info["metrics"]["rupees_per_rescue"] is None
    cid = case_id(world)
    post(f"/cases/{cid}/send", {"text": "This is the desk"})
    info = client.get("/api/console/overview").json()
    assert info["latest_message"]["author"] == "human"
    since = info["now"]["latest"]["since"]
    post(f"/cases/{cid}/send", {"text": "Still here"})
    assert client.get("/api/console/overview").json()["now"]["latest"]["since"] == since
    post("/pause", {"on": True})
    assert client.get("/api/console/overview").json()["ai"]["status"] == "paused"


def test_recent_cases_put_new_activity_first(sunday, world):
    client, _ = sunday
    first, _g = start(client, world, "AWB1", phone="9000000001")
    start(client, world, "AWB2", phone="9000000002")
    login(client)
    first("tomorrow evening")
    first("yes")
    rows = client.get("/api/console/cases").json()["cases"]
    assert rows[0]["awb"] == "AWB1" and rows[0]["state"] == "RESOLVED"
    changed = world.sql("SELECT max(at) AS at FROM events WHERE type='case_state' AND case_id=%s",
                        rows[0]["id"])[0]["at"]
    assert datetime.fromisoformat(rows[0]["status_changed_at"]) == changed


def test_opt_out_list_is_read_only(sunday, world):
    client, _ = sunday
    say, _g = start(client, world)
    say("STOP")
    post = login(client)
    body = client.get("/api/console/optouts").json()
    assert body["phones"] == 1 and body["cases"][0]["awb"] == "AWB1"
    assert post("/optouts", {}).status_code in (404, 405)
