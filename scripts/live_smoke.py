"""Smoke test of the DEPLOYED app against the live sandbox. Standard library only.

    python scripts/live_smoke.py https://your-app.onrender.com
Needs DEMO_TMS_API_KEY in the environment (or type it when asked). Creates its own test NDRs.
"""
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

TMS = os.environ.get("TMS_BASE_URL") or "https://d2fx6o52qv8n2b.cloudfront.net"
IST = timezone(timedelta(hours=5, minutes=30))


def call(url, body=None, key=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            return response.status, json.loads(response.read() or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def main(app: str) -> int:
    key = os.environ.get("DEMO_TMS_API_KEY") or getpass.getpass("TMS key (hidden): ")
    today = datetime.now(IST).date()
    offset = 1 if (today + timedelta(days=1)).weekday() != 6 else 2
    say = {
        "en": {1: "tomorrow evening", 2: "day after tomorrow evening", "yes": "Yes, correct"},
        "hinglish": {1: "kal shaam ko bhej do", 2: "parso shaam ko bhej do", "yes": "Haan sahi hai"},
        "hi": {1: "कल शाम को भेज दीजिए", 2: "परसों शाम को भेज दीजिए", "yes": "हाँ, सही है"},
        "ta": {1: "நாளை மாலை அனுப்புங்கள்", 2: "நாளை மறுநாள் மாலை அனுப்புங்கள்", "yes": "ஆம், சரி"},
    }
    cases = [(lang, "reattempt", [t[offset], t["yes"]]) for lang, t in say.items()]
    # STOP blocks the test phone number, which silences later test shipments: opt in to test it.
    if "--with-stop" in sys.argv:
        cases.append(("en", "opt-out", ["STOP"]))
    failed = 0
    print("Takes about 4 minutes: the TMS allows 30 requests a minute.")
    for number, (lang, kind, turns) in enumerate(cases):
        if number:
            time.sleep(45)
        status, ndr = call(TMS + "/v1/sandbox/ndr", {
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "language": "hi" if lang == "hinglish" else lang, "customer_name": "Smoke Check"}, key)
        awb = ndr.get("awb")
        status, start = call(app + "/api/eval/conversations", {"awb": awb, "tms_api_key": key})
        if status != 200:
            print(f"FAIL {lang} {kind}: start returned {status}")
            failed += 1
            continue
        url = f"{app}/api/eval/conversations/{start['conversation_id']}/messages"
        for index, text in enumerate(turns):
            status, reply = call(url, {"text": text})
            shown = [m["text"][:90] for m in reply.get("messages", [])]
            print(f"  {lang} turn {index + 1}: {status} {shown}")
        _, shipment = call(f"{TMS}/v1/shipments/{awb}", key=key)
        bookings = [e for e in shipment.get("timeline", []) if e["event"] == "REATTEMPT_SCHEDULED"]
        ok = shipment.get("opted_out") is True if kind == "opt-out" else len(bookings) == 1
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'} {lang} {kind} {awb}")
    print("ALL PASS" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python scripts/live_smoke.py <app url> [--with-stop]")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1].rstrip("/")))
