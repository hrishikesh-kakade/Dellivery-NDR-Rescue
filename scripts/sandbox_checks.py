#!/usr/bin/env python3
"""Phase 1A live sandbox checks (CLAUDE.md section 1). Standard library only.

  python scripts/sandbox_checks.py --docs-only     # just save the TMS docs page
  python scripts/sandbox_checks.py                 # all checks
  python scripts/sandbox_checks.py --only 3,4      # rerun some checks

Safety: writes only to test NDRs this run created, stays under 30 req/min,
honours Retry-After, never retries a write, never prints keys, redacts PII.
The "same key twice" sends are the experiment itself, not retries.

Key: uses TMS_API_KEY if set; otherwise creates a sandbox tenant and keeps the
key in memory only.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

DEFAULT_BASE = "https://d2fx6o52qv8n2b.cloudfront.net"
MIN_INTERVAL = 2.5  # seconds between requests = at most 24 per minute
TIMEOUT = 20
READ_ATTEMPTS = 4
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

SENSITIVE = re.compile(
    r"name|phone|mobile|email|line1|line2|landmark|address|api_?key|token|secret|authorization",
    re.IGNORECASE,
)
PHONE = re.compile(r"(?<!\w)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
# Pincodes are taken from the supplied pack's gold answers. Acceptance is what we are testing.
CITY_PIN = {
    "Bengaluru": "560038",
    "Mumbai": "400021",
    "Lucknow": "226010",
    "Delhi": "110016",
    "Pune": "411021",
    "Chennai": "600020",
    "Coimbatore": "641012",
    "Hyderabad": "500032",
    "Patna": "800012",
}


class Stop(Exception):
    """A check cannot continue. The reason is recorded."""


class Redactor:
    def __init__(self):
        self.secrets = set()  # keys: scrubbed everywhere
        self.pii = set()  # values seen under sensitive fields

    def learn(self, obj, key=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                self.learn(v, k if not SENSITIVE.search(key) else key)
        elif isinstance(obj, list):
            for v in obj:
                self.learn(v, key)
        elif (
            isinstance(obj, str)
            and SENSITIVE.search(key)
            and len(obj) >= 4
            and "SBXCHK" not in obj
        ):  # our own synthetic marker stays visible
            self.pii.add(obj)

    def text(self, s):
        for secret in self.secrets:
            s = s.replace(secret, "[KEY]")
        for value in sorted(self.pii, key=len, reverse=True):
            s = s.replace(value, "[REDACTED]")
        return EMAIL.sub("[EMAIL]", PHONE.sub("[PHONE]", s))

    def obj(self, o, key=""):
        if isinstance(o, dict):
            return {k: self.obj(v, k) for k, v in o.items()}
        if isinstance(o, list):
            return [self.obj(v, key) for v in o]
        if o is not None and not isinstance(o, bool) and SENSITIVE.search(key):
            return "[REDACTED]"
        return self.text(o) if isinstance(o, str) else o


def find(obj, pattern):
    """All (key, value) pairs whose key fully matches pattern, at any depth."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if re.fullmatch(pattern, k, re.IGNORECASE) and isinstance(v, (str, int)):
                out.append((k, v))
            out += find(v, pattern)
    elif isinstance(obj, list):
        for v in obj:
            out += find(v, pattern)
    return out


def diff(a, b, path="$"):
    """Changed paths between two JSON values."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            out += diff(a.get(k, "<absent>"), b.get(k, "<absent>"), f"{path}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        out = []
        for i in range(max(len(a), len(b))):
            out += diff(
                a[i] if i < len(a) else "<absent>",
                b[i] if i < len(b) else "<absent>",
                f"{path}[{i}]",
            )
        return out
    return [] if a == b else [{"path": path, "before": a, "after": b}]


class Client:
    def __init__(self, base, min_interval, redactor):
        self.base = base.rstrip("/")
        self.min_interval = min_interval
        self.r = redactor
        self.key = None
        self.next_at = 0.0
        self.log = []
        self.created = set()  # the only AWBs we may write to

    def _send(self, method, path, body, headers):
        time.sleep(max(0.0, self.next_at - time.monotonic()))
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            self.base + path, data=data, method=method, headers=headers
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                status, hdrs, raw = res.status, res.headers, res.read()
        except urllib.error.HTTPError as e:
            status, hdrs, raw = e.code, e.headers, e.read()
        except OSError as e:  # timeout, reset, DNS
            status, hdrs, raw = None, {}, str(e).encode()
        self.next_at = time.monotonic() + self.min_interval
        text = raw.decode("utf-8", "replace")
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = text
        retry_after = hdrs.get("Retry-After") if status else None
        if status == 429 or retry_after:
            wait = float(retry_after) if str(retry_after).isdigit() else 60.0
            self.next_at = time.monotonic() + max(wait, self.min_interval)
        return status, hdrs, parsed, round((time.monotonic() - started) * 1000)

    def call(self, label, method, path, body=None, idem=None, auth="key", keep=True):
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if auth == "key" and self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        elif auth == "bad":
            headers["Authorization"] = "Bearer invalid-key-for-error-check"
        if idem:
            headers["Idempotency-Key"] = idem
        attempts = READ_ATTEMPTS if method == "GET" else 1  # writes: exactly one
        for attempt in range(1, attempts + 1):
            status, hdrs, parsed, ms = self._send(method, path, body, headers)
            self.r.learn(parsed)
            self.r.learn(body)
            if keep:
                shown = parsed
                if isinstance(shown, dict):  # keep list responses small
                    shown = {
                        k: (
                            v[:2] + [f"...{len(v) - 2} more"]
                            if isinstance(v, list) and len(v) > 5 and k != "timeline"
                            else v
                        )
                        for k, v in shown.items()
                    }
                self.log.append(
                    {
                        "label": label,
                        "method": method,
                        "path": path,
                        "idempotency_key": idem,
                        "request_body": body,
                        "status": status,
                        "ms": ms,
                        "response_headers": {
                            k: v
                            for k, v in dict(hdrs).items()
                            if k.lower()
                            in ("content-type", "retry-after", "idempotent-replayed")
                            or k.lower().startswith(("x-ratelimit", "x-idempot"))
                        },
                        "response": shown,
                        "attempt": attempt,
                    }
                )
            print(self.r.text(f"  {label}: {method} {path} -> {status} ({ms} ms)"))
            transient = status is None or status == 429 or status >= 500
            if not transient or attempt == attempts:
                return status, parsed
            time.sleep(min(2**attempt, 10) if self.min_interval else 0)

    def write(self, label, awb, action, body, idem=None):
        if awb not in self.created:
            raise RuntimeError(
                "refusing to write to a shipment this run did not create"
            )
        return self.call(
            label,
            "POST",
            f"/v1/shipments/{urllib.parse.quote(awb)}/{action}",
            body,
            idem or str(uuid.uuid4()),
        )

    def new_ndr(self, label, reason):
        status, res = self.call(
            label + " create test NDR",
            "POST",
            "/v1/sandbox/ndr",
            {"reason_code": reason, "language": "en", "customer_name": "Sandbox Check"},
        )
        awbs = find(res, "awb")
        if not status or status >= 300 or not awbs:
            raise Stop(
                f"could not create a test NDR (status {status}, awb found: {bool(awbs)})"
            )
        awb = str(awbs[0][1])
        self.created.add(awb)
        return awb

    def shipment(self, label, awb):
        status, res = self.call(
            label, "GET", f"/v1/shipments/{urllib.parse.quote(awb)}"
        )
        if status != 200:
            raise Stop(f"GET shipment failed (status {status})")
        return res


def future_dates(n):
    """The next n non-Sunday dates after today, IST."""
    day, out = dt.datetime.now(IST).date(), []
    while len(out) < n:
        day += dt.timedelta(days=1)
        if day.weekday() != 6:
            out.append(day.isoformat())
    return out


def ok(status):
    return status is not None and 200 <= status < 300


def address_body(shipment, marker):
    cities = [v for _, v in find(shipment, "city")]
    city = cities[0] if cities and cities[0] in CITY_PIN else "Bengaluru"
    return {
        "line1": f"Flat 1, Test Block {marker}",
        "landmark": "Test Landmark",
        "city": city,
        "pincode": CITY_PIN[city],
    }


def idempotency_case(c, run, action, reason, make_bodies):
    """Same key + body twice, then same key + different body, with a GET after each."""
    tag = f"C1 {action}"
    awb = c.new_ndr(tag, reason)
    before = c.shipment(tag + " before", awb)
    body_a, body_b = make_bodies(before)
    key = str(uuid.uuid4())
    s1, r1 = c.write(tag + " send 1", awb, action, body_a, key)
    after1 = c.shipment(tag + " after send 1", awb)
    out = {"send1_status": s1, "changed_by_send1": diff(before, after1)}
    if not ok(s1):
        out["verdict"] = (
            "INCONCLUSIVE: first send was not 2xx; not retried. Rerun with --only 1"
        )
        return out
    s2, r2 = c.write(tag + " send 2 same key+body", awb, action, body_a, key)
    after2 = c.shipment(tag + " after send 2", awb)
    out.update(
        send2_status=s2, same_response=r1 == r2, changed_by_send2=diff(after1, after2)
    )
    if body_b is not None:
        s3, r3 = c.write(tag + " send 3 same key, new body", awb, action, body_b, key)
        after3 = c.shipment(tag + " after send 3", awb)
        out.update(
            send3_status=s3, send3_response=r3, changed_by_send3=diff(after2, after3)
        )
    if not ok(s2):
        out["verdict"] = "REVIEW: repeat send was not 2xx"
    elif out["changed_by_send2"]:
        out["verdict"] = "REVIEW: shipment changed after the repeat send"
    else:
        out["verdict"] = (
            "REVIEW: repeat send accepted, no change seen (confirm with check 4)"
        )
    return out


def check1(c, run, args):
    d1, d2 = future_dates(2)
    cases = [
        (
            "reattempt",
            "CUSTOMER_NOT_REACHABLE",
            lambda s: (
                {"date": d1, "slot": "morning", "note": f"{run} A"},
                {"date": d2, "slot": "evening", "note": f"{run} B"},
            ),
        ),
        (
            "address",
            "ADDRESS_ISSUE",
            lambda s: (address_body(s, run + "A"), address_body(s, run + "B")),
        ),
        (
            "rto",
            "CUSTOMER_REFUSED",
            lambda s: ({"reason": f"{run} A"}, {"reason": f"{run} B"}),
        ),
        ("payment-mode", "COD_NOT_READY", lambda s: (args.payment_body, None)),
        ("opt-out", "CUSTOMER_NOT_REACHABLE", lambda s: (args.optout_body, None)),
    ]
    out = {}
    for action, reason, bodies in cases:
        try:
            out[action] = idempotency_case(c, run, action, reason, bodies)
        except Stop as e:
            out[action] = {"verdict": f"NOT RUN: {e}"}
    return out


def check2(c, run, args):
    """Record real success and error responses."""
    awb = c.new_ndr("C2", "CUSTOMER_NOT_REACHABLE")
    c.shipment("C2 shipment", awb)
    q = urllib.parse.quote(awb)
    c.call("C2 list page 1", "GET", "/v1/ndr?page=1&per_page=50")
    c.call("C2 list by awb", "GET", f"/v1/ndr?awb={q}")
    c.call("C2 list past end", "GET", "/v1/ndr?page=9999&per_page=50")
    c.call("C2 bad key", "GET", "/v1/ndr?page=1&per_page=1", auth="bad")
    c.call("C2 no key", "GET", "/v1/ndr?page=1&per_page=1", auth="none")
    c.call("C2 unknown awb", "GET", "/v1/shipments/NOSUCHAWB000")
    for label, pin in [
        ("valid", "560038"),
        ("5 digits", "41102"),
        ("unlikely", "999999"),
    ]:
        c.call(f"C2 pincode {label}", "GET", f"/v1/pincodes/{pin}")
    today = dt.datetime.now(IST).date()
    sunday = today + dt.timedelta(days=(6 - today.weekday()) % 7 or 7)
    # Each of these should be rejected. A 2xx is a finding: the TMS does not enforce that rule.
    for label, body in [
        ("empty body", {}),
        ("Sunday", {"date": sunday.isoformat(), "slot": "morning", "note": run}),
        (
            "10 days ahead",
            {
                "date": (today + dt.timedelta(days=10)).isoformat(),
                "slot": "morning",
                "note": run,
            },
        ),
    ]:
        c.write(f"C2 reattempt {label}", awb, "reattempt", body)
    c.write(
        "C2 address bad pincode",
        awb,
        "address",
        {"line1": "Flat 1", "landmark": "x", "city": "Bengaluru", "pincode": "41102"},
    )
    c.write("C2 payment-mode empty", awb, "payment-mode", {})
    c.call("C2 webhook register", "POST", "/v1/webhooks", args.webhook_body)
    c.shipment("C2 shipment after error probes", awb)
    seen = sorted({e["status"] for e in c.log if e["status"]})
    return {
        "statuses_seen_so_far": seen,
        "note": "429 and 5xx are not forced; they are recorded only if they occur",
        "verdict": "RECORDED",
    }


def check3(c, run, args):
    """Does an address write schedule the next attempt by itself?"""
    awb = c.new_ndr("C3", "ADDRESS_ISSUE")
    before = c.shipment("C3 before", awb)
    status, _ = c.write("C3 address write", awb, "address", address_body(before, run))
    out = {"write_status": status}
    waited = 0
    for at in (0, args.observe // 3, args.observe):
        time.sleep(max(0, at - waited))
        waited = at
        out[f"changes_after_{at}s"] = diff(before, c.shipment(f"C3 +{at}s", awb))
    out["verdict"] = (
        "REVIEW the changed paths for a new scheduled attempt"
        if ok(status)
        else "INCONCLUSIVE: write not 2xx. Rerun with --only 3"
    )
    return out


def check4(c, run, args):
    """Does a second reattempt replace the first, or double-book?"""
    d1, d2 = future_dates(2)
    awb = c.new_ndr("C4", "CUSTOMER_NOT_REACHABLE")
    before = c.shipment("C4 before", awb)
    s1, _ = c.write(
        "C4 reattempt first date",
        awb,
        "reattempt",
        {"date": d1, "slot": "morning", "note": f"{run} FIRST"},
    )
    one = c.shipment("C4 after first", awb)
    if not ok(s1):
        return {
            "first_status": s1,
            "changes": diff(before, one),
            "verdict": "INCONCLUSIVE: first write not 2xx. Rerun with --only 4",
        }
    s2, _ = c.write(
        "C4 reattempt second date",
        awb,
        "reattempt",
        {"date": d2, "slot": "evening", "note": f"{run} SECOND"},
    )
    two = c.shipment("C4 after second", awb)
    text = json.dumps(two)
    return {
        "first_status": s1,
        "second_status": s2,
        "dates": [d1, d2],
        "first_changes": diff(before, one),
        "second_changes": diff(one, two),
        "first_date_still_present": d1 in text,
        "second_date_present": d2 in text,
        "verdict": "REVIEW: history may keep the old date; check which booking is active",
    }


def check5(c, run, args):
    """Follow-ups from the first run: list filters, pincode and slot enforcement."""
    out = {}

    def fresh(name, reason):
        return c.new_ndr("C5 " + name, reason)

    def record(name, fn):
        try:
            out[name] = fn()
        except Stop as e:
            out[name] = {"verdict": f"NOT RUN: {e}"}

    def closed_listing():
        awb = fresh("closed", "CUSTOMER_REFUSED")
        s, _ = c.write("C5 rto", awb, "rto", {"reason": run})
        q = urllib.parse.quote(awb)
        _, by_awb = c.call("C5 by awb after rto", "GET", f"/v1/ndr?awb={q}")
        totals = {}
        for status in ("open", "closed"):
            _, res = c.call(
                f"C5 list {status}",
                "GET",
                f"/v1/ndr?status={status}&page=1&per_page=50",
            )
            totals[status] = res.get("total") if isinstance(res, dict) else None
        return {
            "rto_status": s,
            "by_awb_total": by_awb.get("total") if isinstance(by_awb, dict) else None,
            "list_totals": totals,
            "verdict": "RECORDED",
        }

    def newest_position():
        awb = fresh("newest", "CUSTOMER_NOT_REACHABLE")
        _, first = c.call(
            "C5 open total", "GET", "/v1/ndr?status=open&page=1&per_page=50"
        )
        total = first.get("total") if isinstance(first, dict) else None
        if not total:
            raise Stop("no total in list response")
        last = (total + 49) // 50
        _, res = c.call(
            "C5 open last page", "GET", f"/v1/ndr?status=open&page={last}&per_page=50"
        )
        return {
            "on_first_page": awb in json.dumps(first),
            "on_last_page": awb in json.dumps(res),
            "last_page": last,
            "verdict": "RECORDED",
        }

    def unserviceable_pin():
        awb = fresh("pin", "ADDRESS_ISSUE")
        s, res = c.write(
            "C5 address unserviceable pin",
            awb,
            "address",
            {
                "line1": "Flat 1",
                "landmark": "x",
                "city": "Bengaluru",
                "pincode": "999999",
            },
        )
        return {"status": s, "response": res, "verdict": "RECORDED"}

    def same_day_slot():
        now = dt.datetime.now(IST)
        if now.hour < 12 or now.weekday() == 6:
            raise Stop("only meaningful after 12:00 IST on a non-Sunday")
        awb = fresh("slot", "CUSTOMER_NOT_REACHABLE")
        s, res = c.write(
            "C5 today morning",
            awb,
            "reattempt",
            {"date": now.date().isoformat(), "slot": "morning", "note": run},
        )
        return {"status": s, "response": res, "verdict": "RECORDED"}

    def sunday_in_window():
        today = dt.datetime.now(IST).date()
        ahead = (6 - today.weekday()) % 7
        if ahead > 3:
            raise Stop("no Sunday within 3 days; run on Thursday to Sunday")
        awb = fresh("sunday", "CUSTOMER_NOT_REACHABLE")
        s, res = c.write(
            "C5 Sunday inside window",
            awb,
            "reattempt",
            {
                "date": (today + dt.timedelta(days=ahead)).isoformat(),
                "slot": "evening",
                "note": run,
            },
        )
        return {"status": s, "response": res, "verdict": "RECORDED"}

    record("closed-listing", closed_listing)
    record("newest-position", newest_position)
    record("unserviceable-pin", unserviceable_pin)
    record("same-day-slot", same_day_slot)
    record("sunday", sunday_in_window)
    return out


def json_arg(s):
    value = json.loads(s)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("must be a JSON object")
    return value


def main():
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--base-url", default=DEFAULT_BASE)
    p.add_argument("--only", default="1,2,3,4,5")
    p.add_argument("--docs-only", action="store_true")
    p.add_argument(
        "--observe", type=int, default=90, help="check 3 watch time in seconds"
    )
    p.add_argument(
        "--payment-body",
        type=json_arg,
        default={"mode": "prepaid"},
        help="JSON body for payment-mode (default as in the TMS docs)",
    )
    p.add_argument("--optout-body", type=json_arg, default={})
    p.add_argument(
        "--webhook-body",
        type=json_arg,
        default={},
        help="default {} only records the validation error",
    )
    p.add_argument("--out", default="sandbox_out")
    args = p.parse_args()

    local = urllib.parse.urlparse(args.base_url).hostname in ("127.0.0.1", "localhost")
    red = Redactor()
    c = Client(args.base_url, 0 if local else MIN_INTERVAL, red)
    stamp = dt.datetime.now(IST).strftime("%Y%m%d-%H%M%S")
    run = "SBXCHK" + uuid.uuid4().hex[:6]
    outdir = os.path.join(args.out, stamp)
    os.makedirs(outdir, exist_ok=True)
    summary = {
        "run": run,
        "started_ist": stamp,
        "base_url": args.base_url,
        "checks": {},
    }

    def save():
        with open(os.path.join(outdir, "results.json"), "w", encoding="utf-8") as f:
            json.dump(
                red.obj({"summary": summary})["summary"]
                | {
                    "calls": [
                        {
                            **e,
                            "request_body": red.obj(e["request_body"]),
                            "response": red.obj(e["response"]),
                            "path": red.text(e["path"]),
                        }
                        for e in c.log
                    ]
                },
                f,
                indent=1,
                ensure_ascii=False,
            )

    status, docs = c.call("docs", "GET", "/", auth="none", keep=False)
    docs = docs if isinstance(docs, str) else json.dumps(docs, indent=2)
    with open(os.path.join(outdir, "tms_docs.txt"), "w", encoding="utf-8") as f:
        f.write(red.text(docs))
    summary["docs_status"] = status
    if args.docs_only:
        save()
        print(f"\nSaved {outdir}/tms_docs.txt (status {status}). Send me that file.")
        return 0 if status == 200 else 1

    try:
        c.key = os.environ.get("TMS_API_KEY")
        if not c.key:
            st, res = c.call(
                "create tenant",
                "POST",
                "/v1/sandbox/tenants",
                {},
                auth="none",
                keep=False,
            )
            keys = find(res, r"(?!.*idempot).*key.*|token")
            if not ok(st) or len(keys) != 1:
                names = list(res) if isinstance(res, dict) else []
                raise Stop(
                    f"tenant creation gave status {st}, fields {names}. "
                    "Create a key from the docs and set TMS_API_KEY."
                )
            c.key = str(keys[0][1])
        red.secrets.add(c.key)
        checks = {"1": check1, "2": check2, "3": check3, "4": check4, "5": check5}
        for n in args.only.split(","):
            print(f"\nCheck {n.strip()}")
            try:
                summary["checks"][n.strip()] = checks[n.strip()](c, run, args)
            except Stop as e:
                summary["checks"][n.strip()] = {"verdict": f"NOT RUN: {e}"}
            save()
    except Stop as e:
        summary["stopped"] = str(e)
        print(red.text(f"\nSTOPPED: {e}"))
    finally:
        save()

    print("\nSummary")
    for n, result in summary["checks"].items():
        rows = result if "verdict" not in result else {"": result}
        for name, r in rows.items():
            print(red.text(f"  check {n} {name}: {r['verdict']}"))
    print(f"\nSend me {outdir}/results.json and {outdir}/tms_docs.txt")
    return 1 if "stopped" in summary else 0


if __name__ == "__main__":
    sys.exit(main())
