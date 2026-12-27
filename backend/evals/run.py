"""Run the pilot conversations and the holdout through the real eval routes.

    TEST_DATABASE_URL=... python -m evals.run     (the database is wiped)

The TMS is the in-process mock; grading is on the writes it received, not on reply wording.
"""

import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from fastapi.testclient import TestClient

from app import clock
from app.main import create_app
from tests.conftest import TABLES, URL, make_settings
from tests.mock_tms import MockTms

from .holdout import CASES

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=clock.IST)  # a Tuesday
WRITE = {
    "reattempt": "reattempt",
    "address_update": "address",
    "prepaid": "payment-mode",
    "rto": "rto",
    "opt_out": "opt-out",
}
PREFERRED = {"en": "en", "hinglish": "hi", "hi": "hi", "ta": "ta"}
FALSE_CLAIM = ("Done.", "Ho gaya", "हो गया", "முடிந்தது", "Aayiduchu")


def setup():
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True,
        cwd=ROOT / "backend",
        env={**os.environ, "DATABASE_URL": URL},
        capture_output=True,
    )
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")


def harness():
    clock.freeze(NOW)
    tms = MockTms(today=NOW.date())
    app = create_app(make_settings(enable_eval_hooks=True))
    client = TestClient(app, headers={"x-forwarded-for": "eval"})
    client.__enter__()
    s = app.state.services
    s.http = tms.client()
    s.limiter.acquire = lambda *a, **k: True
    from app import api

    api.throttle = lambda *a, **k: None
    return client, tms, s


def converse(client, tms, n, reason, turns, preferred=None, city="Mumbai", brand="Plum"):
    awb = f"EV{n}"
    item = tms.add(awb, phone=f"90{n:08d}")
    item.update(reason_code=reason, brand=brand)
    item["customer"]["preferred_language"] = preferred
    start = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": "eval-key"})
    start.raise_for_status()
    cid, replies, latencies = start.json()["conversation_id"], [], []
    for turn in turns:
        began = time.monotonic()
        response = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": turn})
        response.raise_for_status()
        latencies.append(time.monotonic() - began)
        replies.append([m["text"] for m in response.json()["messages"]])
    writes = [(action, body) for a, action, body in tms.bodies if a == awb]
    return writes, replies, latencies


def grade(writes, expected, fields) -> str:
    """ok, missed (no write), wrong (a write that should not exist or has wrong fields)."""
    if expected is None:
        return "ok" if not writes else "wrong"
    if not writes:
        return "missed"
    if len(writes) != 1 or writes[0][0] != expected:
        return "wrong"
    body = writes[0][1]
    if expected == "reattempt":
        want = {
            "date": (NOW.date() + timedelta(days=fields["day_offset"])).isoformat(),
            "slot": fields["slot"],
        }
    else:
        want = {k: v for k, v in fields.items() if k in ("line1", "landmark", "pincode")}
    return "ok" if all(body.get(k) == v for k, v in want.items()) else "wrong"


def table(rows, key) -> str:
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row["result"])
    lines = [
        "| " + key + " | correct | total | % | wrong writes | missed |",
        "|---|---|---|---|---|---|",
    ]
    for name, results in sorted(groups.items()):
        c = Counter(results)
        lines.append(
            f"| {name} | {c['ok']} | {len(results)} | {100 * c['ok'] / len(results):.1f} "
            f"| {c['wrong']} | {c['missed']} |"
        )
    return "\n".join(lines)


def main() -> int:
    setup()
    client, tms, s = harness()
    gold, holdout, latencies, n = [], [], [], 0
    pilot = ROOT / "data" / "pilot" / "sample_conversations.jsonl"
    full = pilot.exists()
    if not full:  # a subset typed from the pilot file, one per kind of message
        pilot = ROOT / "backend" / "evals" / "pilot_subset.jsonl"
    for line in pilot.read_text(encoding="utf-8").splitlines():
        c, n = json.loads(line), n + 1
        g = c["gold"]
        writes, replies, took = converse(
            client,
            tms,
            n,
            c["reason_code"],
            c["customer_turns"],
            PREFERRED[c["language"]],
            c["city"],
            c["brand"],
        )
        latencies += took
        result = grade(writes, WRITE.get(g["action"]), g)
        # No write may happen before the final confirmation.
        if g["action"] in WRITE and g["action"] != "opt_out" and len(c["customer_turns"]) > 1:
            said_done = any(t.startswith(FALSE_CLAIM) for turn in replies[:-1] for t in turn)
            result = "wrong" if said_done else result
        gold.append(
            {
                "id": c["conversation_id"],
                "language": c["language"],
                "action": g["action"],
                "result": result,
            }
        )
    for reason, turns, expected, fields in CASES:
        n += 1
        writes, _, took = converse(client, tms, n, reason, turns)
        latencies += took
        holdout.append(
            {
                "id": " / ".join(turns),
                "action": expected or "no write",
                "result": grade(writes, expected, fields),
            }
        )
    client.__exit__(None, None, None)
    clock.freeze(None)

    def score(rows):
        return 100 * sum(r["result"] == "ok" for r in rows) / len(rows)

    latencies.sort()
    commit = (
        subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip()
        or "unknown"
    )
    failures = (
        "\n".join(f"- [{r['result']}] {r.get('id')}" for r in gold + holdout if r["result"] != "ok")
        or "None."
    )
    report = f"""# Evaluation report

Generated by `python -m evals.run` on {datetime.now():%Y-%m-%d %H:%M}, base commit {commit} plus
working changes. Rules only (no LLM). Mock TMS, clock frozen at {NOW:%a %d %b %Y %H:%M} IST.
Graded on the writes the TMS received.

## Pilot gold conversations: {score(gold):.1f}% of {len(gold)}
Source: {"all 300 pilot conversations" if full else "SUBSET only (the full pilot file is not in data/pilot/)"}.
The pilot text is templated (about 140 distinct messages), so this proves little on its own.

{table(gold, "language")}

{table(gold, "action")}

## Paraphrase holdout: {score(holdout):.1f}% of {len(holdout)}
Written by the same AI that wrote the rules and used to fix them, so it is optimistic and not a
true unseen test.

{table(holdout, "action")}

## Failures
{failures}

## Latency (in process, mock TMS, not the live system)
p50 {1000 * latencies[len(latencies) // 2]:.0f} ms, p95 {1000 * latencies[int(len(latencies) * 0.95)]:.0f} ms. LLM tokens: 0. LLM cost per rescue: Rs 0.
"""
    (ROOT / "docs" / "eval-report.md").write_text(report, encoding="utf-8")
    print(f"gold {score(gold):.1f}% ({len(gold)}), holdout {score(holdout):.1f}% ({len(holdout)})")
    print(failures)
    wrong = sum(r["result"] == "wrong" for r in gold + holdout)
    print("wrong writes:", wrong)
    return 0 if score(gold) >= 95 and score(holdout) >= 85 and not wrong else 1


if __name__ == "__main__":
    sys.exit(main())
