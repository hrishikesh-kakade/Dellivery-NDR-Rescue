"""Console: filtered lists, attention, analytics, operator, models and home cards."""
# ruff: noqa: F811  (pytest fixtures are imported, then named as arguments)
import json

import httpx
import pytest

from app.llm import Interpreter

from .test_agent import app, frozen, start  # noqa: F401
from .test_fixes import kill_switch, login
from .test_followup import paid_online

PAGES = ["/me", "/attention", "/analytics", "/models", "/controls", "/overview"]


def get(client, path):
    r = client.get(f"/api/console{path}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("path", PAGES)
def test_every_page_needs_a_login(app, path):
    assert app[0].get(f"/api/console{path}").status_code == 401


def test_operator_comes_from_the_session(app):
    login(app[0])
    me = get(app[0], "/me")
    assert me["username"] == "ops" and me["name"] is None and me["login_at"] < me["expires_at"]


def test_cards_and_filtered_lists_agree(app, world):
    client, _ = app
    say, _ = start(client, world, "AWB1")
    say("tomorrow evening")
    say("yes")
    start(client, world, "AWB2", phone="9876500002")
    login(client)
    numbers = get(client, "/overview")["metrics"]
    for metric, key in (("contacted", "contacted"), ("opened", "opened"),
                        ("resolved", "resolved_verified"), ("rescued", "rescued")):
        assert get(client, f"/cases?metric={metric}")["total"] == numbers[key], metric
    assert numbers["contacted"] == 2 and numbers["resolved_verified"] == 1
    assert client.get("/api/console/cases?metric=nonsense").status_code == 422


def test_attention_lists_requests_and_ignores_verified_work(app, world):
    client, _ = app
    say, _ = start(client, world, "AWB1")
    say("tomorrow evening")
    say("yes")
    other, _ = start(client, world, "AWB2", phone="9876500002")
    login(client)
    assert get(client, "/attention")["total"] == 0
    other("TEAM")
    (item,) = get(client, "/attention")["items"]
    assert item["kind"] == "customer_request" and item["awb"] == "AWB2" and item["at"]
    overview = get(client, "/overview")
    assert overview["attention_total"] == 1 and overview["active"] == []


def test_attention_shows_unproven_writes(app, world):
    client, _ = app
    say, _ = start(client, world)
    say("tomorrow evening")
    world.tms.fail("POST", "reattempt$", *["timeout"] * 40)
    say("yes")
    login(client)
    kinds = {i["kind"] for i in get(client, "/attention")["items"]}
    assert "unproven_write" in kinds and "needs_operator" in kinds
    result = get(client, "/analytics")
    reattempt = result["actions"][0]
    assert reattempt["verified"] == 0 and reattempt["unproven"] == 1
    assert result["recovery"]["part"] == 0


def test_analytics_counts_only_verified_work(app, world):
    client, _ = app
    say, _ = start(client, world, "AWB1")
    say("tomorrow evening")
    say("yes")
    start(client, world, "AWB2", phone="9876500002")
    login(client)
    result = get(client, "/analytics?days=30")
    assert result["recovery"] == {"part": 1, "whole": 2, "percent": 50.0}
    assert result["response"]["part"] == 1 and result["confirmation"]["percent"] == 100.0
    assert result["by_reason"][0]["whole"] == 2 and result["verify_seconds"] is not None
    assert get(client, "/analytics")["contacted"] == 2


def test_old_payment_link_is_recovered_once(app, world):
    client, _ = app
    paid_online(client, world)
    world.sql("UPDATE actions SET result = result - 'payment_link'")
    cid = world.sql("SELECT id FROM cases")[0]["id"]
    login(client)
    link = "https://pay.dellivery.example/AWB1"
    assert get(client, f"/cases/{cid}?shipment=true")["payment_link"] == link
    assert get(client, f"/cases/{cid}")["payment_link"] == link
    assert len(world.tms.posts("payment-mode")) == 1
    assert world.sql("SELECT count(*) AS n FROM actions")[0]["n"] == 1


def fake_provider(seen, status=200):
    def handle(request):
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": "secret detail"})
        if request.method == "GET":
            return httpx.Response(200, json={"id": "m2", "context_window": 8192})
        answer = {"intent": "reattempt", "day_offset": 1, "slot": "evening"}
        return httpx.Response(
            200, headers={"x-ratelimit-remaining-tokens": "900"},
            json={"choices": [{"message": {"content": json.dumps(answer)}}],
                  "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}})

    return httpx.Client(transport=httpx.MockTransport(handle))


def add_model(post, **extra):
    body = {"label": "Second", "base_url": "https://llm.example/v1", "model": "m2",
            "api_key": "sk-very-secret", **extra}
    return post("/models", body)


def test_models_are_added_checked_and_switched(app, world, monkeypatch):
    client, s = app
    post = login(client)
    seen = []
    provider = fake_provider(seen)
    monkeypatch.setattr("app.llm.httpx.Client", lambda **kw: provider)
    s.http = provider
    model_id = add_model(post).json()["id"]
    assert "sk-very-secret" not in world.sql("SELECT value FROM settings")[0]["value"]
    assert post(f"/models/{model_id}/activate", {}).status_code == 200
    listed = client.get("/api/console/models")
    assert "sk-very-secret" not in listed.text and "key_enc" not in listed.text
    (row,) = [m for m in listed.json()["models"] if m["id"] == model_id]
    assert row["active"] and row["status"] == "working" and row["has_key"]
    assert row["usage"]["total"] == 15 and row["usage"]["quota"]["remaining_tokens"] == "900"
    assert get(client, f"/models/{model_id}/specs")["specs"] == {"context_window": 8192}
    assert all(r.headers["authorization"] == "Bearer sk-very-secret" for r in seen)
    s.load_model()
    assert s.agent.llm.model_id == model_id
    assert client.delete(f"/api/console/models/{model_id}",
                         headers={"x-console": "1"}).status_code == 409


def test_a_model_that_fails_its_test_is_not_activated(app, monkeypatch):
    client, s = app
    post = login(client)
    provider = fake_provider([], status=401)
    monkeypatch.setattr("app.llm.httpx.Client", lambda **kw: provider)
    before = s.agent.llm
    model_id = add_model(post).json()["id"]
    refused = post(f"/models/{model_id}/activate", {})
    assert refused.status_code == 409 and "HTTP 401" in refused.text
    assert "secret" not in refused.text and s.agent.llm is before


@pytest.mark.parametrize("url", ["http://evil.example/v1", "ftp://x/v1",
                                 "https://user:pw@host/v1", "https://host/v1?key=1"])
def test_unsafe_model_urls_are_refused(app, url):
    assert add_model(login(app[0]), base_url=url).status_code == 422


def test_header_status_tells_the_truth(app, world):
    client, s = app
    login(client)
    assert get(client, "/overview")["ai"]["status"] == "active"
    s.agent.llm = Interpreter("http://model/v1", "", "m")
    s.agent.llm.last_ok, s.agent.llm.last_error = False, "HTTP 401"
    status = get(client, "/overview")["ai"]
    assert status["status"] == "error" and "401" in status["detail"]
    kill_switch(world, "on")
    assert get(client, "/overview")["ai"]["status"] == "paused"


def test_home_card_choice_is_saved(app):
    client, _ = app
    post = login(client)
    assert len(get(client, "/overview")["home_cards"]) == 5
    assert post("/home-cards", {"cards": ["opened", "escalated"]}).status_code == 200
    assert get(client, "/overview")["home_cards"] == ["opened", "escalated"]
    assert get(client, "/controls")["home_cards"] == ["opened", "escalated"]
    assert post("/home-cards", {"cards": ["made_up"]}).status_code == 422
