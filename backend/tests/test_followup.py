"""Regressions: silence after a payment switch, the address loop, asking for a person."""
# ruff: noqa: F811  (pytest fixtures are imported, then named as arguments)
import pytest

from app import nlu

from .test_agent import app, frozen, start  # noqa: F401
from .test_context import start_reason
from .test_fixes import kill_switch


@pytest.mark.parametrize("text", [
    "I want to talk to customer care", "Connect me to a human", "I am not satisfied",
    "Let me speak to an agent", "mujhe insaan se baat karni hai", "I need help",
    "connect me to support", "can someone call me", "please call me", "help", "agent",
    "ग्राहक सेवा से बात करनी है", "வாடிக்கையாளர் சேவை வேண்டும்",
])
def test_other_requests_for_help_are_not_team(text):
    assert nlu.wants_help(text) and not nlu.wants_team(text)


@pytest.mark.parametrize("text", ["TEAM", "team", "Team", " TEAM. "])
def test_only_the_word_team_is_team(text):
    assert nlu.wants_team(text)


@pytest.mark.parametrize("text", ["TEAM please", "the team at office will take it", "teams"])
def test_team_inside_a_sentence_is_not_team(text):
    assert not nlu.wants_team(text)


def test_an_address_label_is_not_a_claim_of_completeness():
    text = "House no is missing. Full address: B-17, Green Park Extension, landmark SBI ATM, 400021"
    assert not nlu.says_complete(text)
    assert nlu.says_complete("this much only")
    assert "B-17" in nlu.drop_complete("B-17 Green Park 400021 that's all")


def state(world):
    return world.sql("SELECT state FROM cases")[0]["state"]


def paid_online(client, world):
    say, _ = start_reason(client, world, "COD_NOT_READY")
    say("I want to pay through UPI")
    replies = say("yes")
    assert len(world.tms.posts("payment-mode")) == 1
    return say, replies


def test_link_is_sent_in_chat_and_delivery_follows(app, world):
    say, done = paid_online(app[0], world)
    assert "https://pay.dellivery.example/AWB1" in done[0]
    assert "?" in done[0] or "day" in done[0].lower()
    asked = say("can you deliver after two days")[0]
    assert "24 Dec" in asked and "https://" not in asked
    assert "confirm" in say("evening")[0].lower()
    assert world.tms.posts("reattempt") == []
    assert say("yes")[0].startswith("Done")
    assert len(world.tms.posts("reattempt")) == 1
    assert len(world.tms.posts("payment-mode")) == 1 and state(world) == "RESOLVED"


@pytest.mark.parametrize("text", ["hello", "are you there?", "hello, are you there?"])
def test_a_greeting_after_payment_is_answered(app, world, text):
    say, _ = paid_online(app[0], world)
    reply = say(text)
    assert reply and "https://" not in reply[0]


def test_payment_is_never_reported_received_and_link_not_repeated(app, world):
    say, _ = paid_online(app[0], world)
    for text in ("I have already paid", "send me the UPI link"):
        reply = say(text)[0]
        assert "https://" not in reply and "received your payment" not in reply.lower()
    assert len(world.tms.posts("payment-mode")) == 1


@pytest.mark.parametrize("kind", ["day", "slot"])
def test_greeting_keeps_the_pending_question(app, world, kind):
    say, _ = start(app[0], world)
    say("tomorrow" if kind == "day" else "tomorrow evening")
    reply = say("hello?")[0]
    assert "23 Dec" in reply and world.tms.posts() == []
    if kind == "slot":
        assert say("yes")[0].startswith("Done")


def test_complete_address_without_landmark_is_accepted(app, world):
    say, _ = start_reason(app[0], world, "ADDRESS_ISSUE")
    first = say("Madhuban Society, Pune 560038")[0]
    assert "Madhuban Society" in first and "landmark" in first.lower()
    proposal = say("that's all, this much only")[0]
    assert "Madhuban Society" in proposal and world.tms.posts() == []
    say("yes")
    ((_, action, body),) = world.tms.bodies
    assert action == "address" and body["landmark"] == ""
    assert "Madhuban Society" in body["line1"] and body["pincode"] == "560038"


def test_later_details_add_to_the_address(app, world):
    say, _ = start_reason(app[0], world, "ADDRESS_ISSUE")
    say("Madhuban Society, Pune 560038")
    say("Lane 4 MG Road")
    proposal = say("near City Mall")[0]
    assert "Lane 4" in proposal and "Madhuban Society" in proposal and "City Mall" in proposal
    assert world.tms.posts() == []


def test_missing_pincode_is_the_only_thing_asked(app, world):
    say, _ = start_reason(app[0], world, "ADDRESS_ISSUE")
    reply = say("Flat 3, Madhuban Society, Kothrud")[0]
    assert "pincode" in reply.lower() and "house number" not in reply.lower()
    assert "TEAM" in reply
    assert "pincode" in say("that is all")[0].lower() and world.tms.posts() == []


@pytest.mark.parametrize("when", ["before", "while_confirming", "after_payment"])
def test_team_hands_over_and_the_ai_stops(app, world, when):
    client, _ = app
    if when == "after_payment":
        say, _ = paid_online(client, world)
    else:
        say, _ = start(client, world)
        if when == "while_confirming":
            say("tomorrow evening")
    writes = len(world.tms.posts())
    assert "team" in say("TEAM")[0].lower()
    assert state(world) == "NEEDS_OPS"
    assert say("hello") == [] and say("yes") == [] and say("tomorrow evening") == []
    assert len(world.tms.posts()) == writes
    assert world.sql("SELECT count(*) AS n FROM events WHERE type='escalated'")[0]["n"] == 1


def test_stop_mid_conversation(app, world):
    say, _ = start(app[0], world)
    say("tomorrow evening")
    say("STOP")
    assert say("yes") == [] and world.tms.posts("reattempt") == []


def test_kill_switch_with_a_pending_proposal(app, world):
    say, _ = start(app[0], world)
    say("tomorrow evening")
    kill_switch(world, "on")
    assert say("yes") and world.tms.posts() == []
    kill_switch(world, "off")
    # The confirmed request now waits for an operator: switching AI on never writes it.
    assert "with our team" in say("yes")[0] and world.tms.posts() == []


def test_repeated_delivery_of_a_message_acts_once(app, world):
    say, _ = start(app[0], world)
    say("tomorrow evening")
    link = world.sql("SELECT id FROM cases")[0]["id"]
    s = app[1]
    assert s.agent.handle(link, "yes", "m-1")
    assert s.agent.handle(link, "yes", "m-1") == []
    assert len(world.tms.posts("reattempt")) == 1


@pytest.mark.parametrize("text", ["maybe", "I think so, not sure", "hello", "what?"])
def test_unclear_replies_never_write(app, world, text):
    say, _ = start(app[0], world)
    say("tomorrow evening")
    say(text)
    assert world.tms.posts() == []
