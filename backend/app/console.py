"""Console pages beyond the case list: attention, analytics, operator, models, home cards."""
import statistics
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import cases, clock, models, store
from .api import SESSION_SECONDS, operator, services, session_expiry
from .reviews import NEEDS_REVIEW, OPEN_REVIEW

router = APIRouter(prefix="/api/console")

WRITES = ("reattempt", "address", "prepaid", "rto")
RESCUES = ("reattempt", "address", "prepaid")
# One definition per homepage card, used by the card's number and by the filtered case list.
_VERIFIED = "EXISTS(SELECT 1 FROM actions a WHERE a.case_id=c.id AND a.state='VERIFIED' AND "
METRICS = {
    "contacted": "EXISTS(SELECT 1 FROM messages m WHERE m.case_id=c.id AND m.direction='out')",
    "opened": "EXISTS(SELECT 1 FROM messages m WHERE m.case_id=c.id AND m.opened_at IS NOT NULL)",
    "resolved": _VERIFIED + "a.type<>'opt_out')",
    "rescued": _VERIFIED + "a.type IN ('reattempt','address','prepaid'))",
    "escalated": NEEDS_REVIEW,
    "change_requested": OPEN_REVIEW,
    "unproven": "EXISTS(SELECT 1 FROM actions a WHERE a.case_id=c.id AND a.state='UNKNOWN')",
}
HOME_DEFAULT = ["contacted", "opened", "resolved_verified", "rescued_percent_proxy",
                "median_minutes_to_resolve"]
HOME_CARDS = [*HOME_DEFAULT, "escalated", "needs_attention", "unproven"]


# ---- signed-in operator ----

@router.get("/me")
def me(request: Request, user=Depends(operator)):
    """There is no display name or photo in the schema: the console shows initials."""
    expires = session_expiry(request)
    return {"username": user, "name": None, "photo": None,
            "login_at": datetime.fromtimestamp(expires - SESSION_SECONDS, clock.IST),
            "expires_at": datetime.fromtimestamp(expires, clock.IST)}


# ---- attention ----

ESCALATED = ("(SELECT max(e.at) FROM events e WHERE e.case_id=c.id AND e.type='escalated')")
CHANGE_AT = ("(SELECT max(e.at) FROM events e WHERE e.case_id=c.id AND"
             " e.type='change_request')")
CASE_COLUMNS = "c.id AS case_id, c.awb, c.brand, c.state, c.reason_code"


def attention_items(conn, tenant) -> list[dict]:
    """Everything that is still open and needs a person. Verified work never appears."""
    items = []

    def add(kind, rows, reason):
        for row in rows:
            items.append({"kind": kind, "case_id": row.get("case_id"), "awb": row.get("awb"),
                          "brand": row.get("brand"), "state": row.get("state"),
                          "reason": reason(row), "at": row.get("at"),
                          "job_id": row.get("job_id")})

    add("customer_request", conn.execute(
        f"SELECT {CASE_COLUMNS}, {ESCALATED} AS at FROM cases c WHERE c.tenant_id=%s AND"
        f" {NEEDS_REVIEW}", (tenant,)).fetchall(),
        lambda r: "Customer sent TEAM")
    add("change_request", conn.execute(
        f"SELECT {CASE_COLUMNS}, {CHANGE_AT} AS at, (SELECT e.data->>'kind' FROM events e WHERE"
        " e.case_id=c.id AND e.type='change_request' ORDER BY e.id DESC LIMIT 1) AS what FROM"
        f" cases c WHERE c.tenant_id=%s AND {OPEN_REVIEW}", (tenant,)).fetchall(),
        lambda r: {"payment_to_cod": "Asked to go back to cash on delivery; nothing was changed",
                   "team": "Sent TEAM on an older delivery attempt"}.get(
                       r["what"], "Asked for a change after resolution; nothing was changed"))
    add("needs_operator", conn.execute(
        f"SELECT {CASE_COLUMNS}, x.at, x.why FROM cases c LEFT JOIN LATERAL (SELECT e.at,"
        " e.data->>'reason' AS why FROM events e WHERE e.case_id=c.id AND e.type='case_state'"
        " AND e.data->>'to'='NEEDS_OPS' ORDER BY e.id DESC LIMIT 1) x ON true WHERE"
        f" c.tenant_id=%s AND c.state='NEEDS_OPS' AND NOT ({NEEDS_REVIEW})", (tenant,)).fetchall(),
        lambda r: (r["why"] or "handed to the operations team").replace("_", " "))
    actions = (f"SELECT {CASE_COLUMNS}, a.type, a.state AS action_state, a.created_at AS at,"
               " a.result->>'reason' AS why FROM actions a JOIN cases c ON c.id=a.case_id WHERE"
               " a.tenant_id=%s AND ")
    add("unproven_write", conn.execute(actions + "a.state='UNKNOWN'", (tenant,)).fetchall(),
        lambda r: f"{r['type']} write unproven: {(r['why'] or 'no proof').replace('_', ' ')}")
    add("stuck_write", conn.execute(
        actions + "a.state IN ('PENDING','IN_FLIGHT','ACKNOWLEDGED') AND"
        " a.created_at < now() - interval '5 minutes'", (tenant,)).fetchall(),
        lambda r: f"{r['type']} write still {r['action_state'].lower().replace('_', ' ')}")
    # A failed write matters only while the case is still open.
    add("failed_action", conn.execute(
        actions + "a.state='FAILED' AND c.state = ANY(%s)",
        (tenant, list(cases.OPEN_STATES))).fetchall(),
        lambda r: f"{r['type']} failed: {(r['why'] or 'refused').replace('_', ' ')}")
    jobs = (f"SELECT {CASE_COLUMNS}, j.id AS job_id, j.type AS job, j.attempts, j.last_error,"
            " j.run_at AS at FROM jobs j LEFT JOIN cases c ON c.id=j.case_id LEFT JOIN actions a"
            " ON a.id=j.action_id WHERE j.tenant_id=%s AND a.state IS DISTINCT FROM 'VERIFIED'"
            " AND ")

    def job_text(r):
        error = f": {r['last_error']}" if r["last_error"] else ""
        return f"{r['job'].replace('_', ' ')} (attempt {r['attempts']}){error}"

    add("job_failed", conn.execute(jobs + "j.status='dead'", (tenant,)).fetchall(), job_text)
    add("job_retrying", conn.execute(
        jobs + "j.status='queued' AND j.attempts > 0 AND j.last_error IS NOT NULL",
        (tenant,)).fetchall(), job_text)
    add("job_stalled", conn.execute(
        jobs + "j.status='leased' AND j.lease_until < now()", (tenant,)).fetchall(), job_text)
    items.sort(key=lambda i: i["at"].timestamp() if i["at"] else 0, reverse=True)
    return items


@router.get("/attention")
def attention(user=Depends(operator), s=Depends(services)):
    with s.db.tx() as conn:
        items = attention_items(conn, s.demo_tenant)
    return {"items": items, "total": len(items)}


# ---- analytics ----

def share(part: int, whole: int) -> dict:
    """A rate with its numerator and denominator; no percentage when there is nothing to divide."""
    percent = round(100 * part / whole, 1) if whole else None
    return {"part": part, "whole": whole, "percent": percent}


def average(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 1) if values else None


def cohort(conn, tenant, since) -> list[dict]:
    """Cases whose first message to the customer was sent in the period."""
    rows = conn.execute(
        "SELECT c.id, c.brand, c.reason_code, c.language, c.state, c.attempted_at, o.first_out,"
        " (SELECT min(m.sent_at) FROM messages m WHERE m.case_id=c.id AND m.direction='in' AND"
        "  m.sent_at >= o.first_out) AS first_in,"
        " EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND e.type='proposed') AS proposed,"
        " EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND e.type='escalated' AND"
        "  e.data->>'trigger'='TEAM') AS escalated,"
        " EXISTS(SELECT 1 FROM events e WHERE e.case_id=c.id AND e.type='takeover') AS takeover,"
        " (SELECT min(e.at) FROM events e WHERE e.case_id=c.id AND e.type='case_state' AND"
        "  e.data->>'to'='RESOLVED') AS resolved_at"
        " FROM cases c JOIN LATERAL (SELECT min(m.sent_at) AS first_out FROM messages m WHERE"
        " m.case_id=c.id AND m.direction='out') o ON o.first_out IS NOT NULL"
        " WHERE c.tenant_id=%s AND (%s::timestamptz IS NULL OR o.first_out >= %s)",
        (tenant, since, since)).fetchall()
    writes = conn.execute(
        "SELECT a.case_id, a.type, a.state, a.created_at, (SELECT min(e.at) FROM events e WHERE"
        " e.case_id=a.case_id AND e.type='action_state' AND e.data->>'action_id'=a.id::text AND"
        " e.data->>'to'='VERIFIED') AS verified_at FROM actions a WHERE a.tenant_id=%s AND"
        " a.type<>'opt_out'", (tenant,)).fetchall()
    by_case = {}
    for row in writes:
        by_case.setdefault(row["case_id"], []).append(row)
    for row in rows:
        row["writes"] = by_case.get(row["id"], [])
        row["rescued"] = any(w["state"] == "VERIFIED" and w["type"] in RESCUES
                             for w in row["writes"])
    return rows


def breakdown(rows, key) -> list[dict]:
    groups = {}
    for row in rows:
        groups.setdefault(row[key] or "not known", []).append(row)
    return sorted(({"name": name, **share(sum(r["rescued"] for r in group), len(group))}
                   for name, group in groups.items()), key=lambda g: -g["whole"])


@router.get("/analytics")
def analytics(days: int = 0, user=Depends(operator), s=Depends(services)):
    """days=0 means all time."""
    since = clock.now() - timedelta(days=days) if 0 < days <= 3650 else None
    with s.db.tx() as conn:
        rows = cohort(conn, s.demo_tenant, since)
        ageing = conn.execute(
            "SELECT state, control_mode, attempted_at FROM cases WHERE tenant_id=%s AND"
            " state = ANY(%s)", (s.demo_tenant, list(cases.OPEN_STATES))).fetchall()
        jobs = conn.execute(
            "SELECT type, count(*) AS total, count(*) FILTER (WHERE status='done') AS done,"
            " count(*) FILTER (WHERE status='dead') AS failed,"
            " count(*) FILTER (WHERE status='queued') AS queued,"
            " count(*) FILTER (WHERE status='leased') AS running,"
            " count(*) FILTER (WHERE attempts > 1) AS retried"
            " FROM jobs WHERE tenant_id=%s GROUP BY type ORDER BY type",
            (s.demo_tenant,)).fetchall()
    writes = [w for r in rows for w in r["writes"]]
    by_type = []
    for kind in WRITES:
        states = [w["state"] for w in writes if w["type"] == kind]
        verified, failed = states.count("VERIFIED"), states.count("FAILED")
        unknown = states.count("UNKNOWN")
        by_type.append({"type": kind, "verified": verified, "failed": failed, "unproven": unknown,
                        "pending": len(states) - verified - failed - unknown,
                        **share(verified, verified + failed + unknown)})
    shown = [r for r in rows if r["proposed"]]
    replied = [r for r in rows if r["first_in"]]
    age = {"under 1 day": 0, "1 to 3 days": 0, "3 to 7 days": 0, "over 7 days": 0}
    pending = {}
    for row in ageing:
        old = (clock.now() - row["attempted_at"]).total_seconds() / 86400
        age[list(age)[0 if old < 1 else 1 if old < 3 else 2 if old < 7 else 3]] += 1
        name = "with operator" if row["control_mode"] == "human" else row["state"]
        pending[name] = pending.get(name, 0) + 1
    hours = [(r["resolved_at"] - r["attempted_at"]).total_seconds() / 3600
             for r in rows if r["resolved_at"]]
    buckets = {"under 1 day": 0, "1 to 2 days": 0, "2 to 4 days": 0, "over 4 days": 0}
    for value in hours:
        index = 0 if value < 24 else 1 if value < 48 else 2 if value < 96 else 3
        buckets[list(buckets)[index]] += 1
    return {
        "days": days, "contacted": len(rows),
        "recovery": share(sum(r["rescued"] for r in rows), len(rows)),
        "response": share(len(replied), len(rows)),
        "confirmation": share(sum(bool(r["writes"]) for r in shown), len(shown)),
        "escalation": share(sum(r["escalated"] for r in rows), len(rows)),
        "takeover": share(sum(r["takeover"] for r in rows), len(rows)),
        "failed_writes": sum(w["state"] == "FAILED" for w in writes),
        "unproven_writes": sum(w["state"] == "UNKNOWN" for w in writes),
        "first_response_minutes": average(
            [(r["first_in"] - r["first_out"]).total_seconds() / 60 for r in replied]),
        "verify_seconds": average([(w["verified_at"] - w["created_at"]).total_seconds()
                                   for w in writes if w["verified_at"]]),
        "resolution_median_hours": round(statistics.median(hours), 1) if hours else None,
        "resolution_buckets": [{"name": k, "n": v} for k, v in buckets.items()],
        "actions": by_type,
        "by_reason": breakdown(rows, "reason_code"), "by_brand": breakdown(rows, "brand"),
        "by_language": breakdown(rows, "language"),
        "open_age": [{"name": k, "n": v} for k, v in age.items()],
        "open_status": [{"name": k, "n": v} for k, v in pending.items()],
        "jobs": jobs,
    }


# ---- AI model and controls ----

def usage(conn, model_id: str, days: int) -> dict:
    since = clock.now() - timedelta(days=days) if days > 0 else None
    where = ("FROM events WHERE type='llm_usage' AND data->>'model_id'=%s AND"
             " (%s::timestamptz IS NULL OR at >= %s)")
    args = (model_id, since, since)
    total = conn.execute(
        "SELECT count(*) AS calls, sum((data->>'input')::bigint) AS input,"
        " sum((data->>'output')::bigint) AS output, sum((data->>'total')::bigint) AS total,"
        " min(at) AS since, max(at) AS last " + where, args).fetchone()
    latest = conn.execute("SELECT data, at " + where + " ORDER BY id DESC LIMIT 1",
                          args).fetchone()
    quota = {k: v for k, v in (latest["data"] if latest else {}).items()
             if k.startswith(("remaining_", "limit_", "reset_"))}
    return {**{k: (int(v) if k in ("input", "output", "total") and v is not None else v)
               for k, v in total.items()},
            "quota": {**quota, "as_of": latest["at"]} if quota else None}


def public_model(s, entry: dict) -> dict:
    llm = s.agent.llm
    active = llm.enabled and llm.model_id == entry["id"]
    missing = [n for n, v in (("API URL", entry["base_url"]), ("model name", entry["model"]))
               if not v]
    status = ("not active" if not active else "failed on the last call" if llm.last_ok is False
              else "working" if llm.last_ok else "not called since the app started")
    return {"id": entry["id"], "label": entry["label"], "model": entry["model"],
            "base_url": entry["base_url"], "provider": models.provider(entry["base_url"]),
            "source": entry["source"], "active": active, "status": status,
            "error": llm.last_error if active else None,
            "has_key": bool(models.key_for(s, entry)) if not missing else False,
            "configuration": "incomplete: " + " and ".join(missing) if missing else "complete"}


@router.get("/models")
def list_models(days: int = 30, user=Depends(operator), s=Depends(services)):
    entries = models.configured(s)
    with s.db.tx() as conn:
        used = {m["id"]: usage(conn, m["id"], days) for m in entries}
    return {"models": [{**public_model(s, m), "usage": used[m["id"]]} for m in entries],
            "rules_only": not s.agent.llm.enabled, "days": days}


def find(s, model_id: str) -> dict:
    entry = next((m for m in models.configured(s) if m["id"] == model_id), None)
    if not entry:
        raise HTTPException(404, "no such model")
    return entry


@router.get("/models/{model_id}/specs")
def model_specs(model_id: str, user=Depends(operator), s=Depends(services)):
    entry = find(s, model_id)
    if not (entry["base_url"] and entry["model"]):
        return {"specs": {}, "error": "configuration incomplete"}
    return models.fetch_specs(s, entry, s.http)


class NewModel(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    base_url: str = Field(min_length=8, max_length=200)
    model: str = Field(min_length=1, max_length=120, pattern=r"^[\w.:/@-]+$")
    api_key: str = Field(default="", max_length=300, repr=False)


def audit(conn, s, user, type_, data):
    store.add_event(conn, s.demo_tenant, None, type_, data, f"operator:{user}")


@router.post("/models")
def add_model(body: NewModel, user=Depends(operator), s=Depends(services)):
    try:
        base = models.check_url(body.base_url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if ".." in body.model:
        raise HTTPException(422, "that is not a model name")
    entry = {"id": uuid.uuid4().hex[:12], "label": body.label.strip(), "base_url": base,
             "model": body.model,
             "key_enc": s.crypto.encrypt(body.api_key.strip()) if body.api_key.strip() else ""}
    with s.db.tx() as conn:
        saved = models.read_setting(conn, "llm_models", [])
        if len(saved) >= 20:
            raise HTTPException(409, "too many models; remove one first")
        models.write_setting(conn, "llm_models", [*saved, entry])
        audit(conn, s, user, "model_added", {"model_id": entry["id"], "model": entry["model"]})
    return {"id": entry["id"]}


@router.post("/models/{model_id}/activate")
def activate_model(model_id: str, user=Depends(operator), s=Depends(services)):
    """One real test call first. On failure the model in use does not change."""
    entry = find(s, model_id)
    if not (entry["base_url"] and entry["model"]):
        raise HTTPException(409, "the configuration is incomplete")
    candidate = models.build(s, entry)
    test = candidate.read("I can take it tomorrow evening", [],
                          "Today is Monday. This is a configuration test.")
    if not test:
        raise HTTPException(409, f"test call failed ({candidate.last_error or 'no valid answer'});"
                                 " the current model is unchanged")
    with s.db.tx() as conn:
        models.write_setting(conn, "llm_active", model_id)
        audit(conn, s, user, "model_activated", {"model_id": model_id, "model": entry["model"]})
    s.agent.llm = candidate  # turns already running finish on the old one
    return {"ok": True}


@router.delete("/models/{model_id}")
def remove_model(model_id: str, request: Request, user=Depends(operator), s=Depends(services)):
    if s.agent.llm.model_id == model_id:
        raise HTTPException(409, "switch to another model before removing this one")
    with s.db.tx() as conn:
        saved = models.read_setting(conn, "llm_models", [])
        kept = [m for m in saved if m["id"] != model_id]
        if len(kept) == len(saved):
            raise HTTPException(404, "no such model added from the console")
        models.write_setting(conn, "llm_models", kept)
        audit(conn, s, user, "model_removed", {"model_id": model_id})
    return {"ok": True}


def home_cards(conn) -> list[str]:
    return [c for c in models.read_setting(conn, "home_cards", HOME_DEFAULT) if c in HOME_CARDS]


@router.get("/controls")
def controls(user=Depends(operator), s=Depends(services)):
    with s.db.tx() as conn:
        last = conn.execute(
            "SELECT at, actor, data FROM events WHERE type='pause' AND tenant_id=%s AND"
            " data->>'brand' IS NULL ORDER BY id DESC LIMIT 1", (s.demo_tenant,)).fetchone()
        selected = home_cards(conn)
    return {"home_cards": selected, "available_cards": HOME_CARDS,
            "kill_switch_updated": {"at": last["at"], "by": last["actor"].split(":", 1)[-1]}
            if last else None}


class Cards(BaseModel):
    cards: list[str] = Field(max_length=20)


@router.post("/home-cards")
def save_home_cards(body: Cards, user=Depends(operator), s=Depends(services)):
    if unknown := set(body.cards) - set(HOME_CARDS):
        raise HTTPException(422, f"unknown card: {sorted(unknown)[0]}")
    ordered = [c for c in HOME_CARDS if c in body.cards]
    with s.db.tx() as conn:
        models.write_setting(conn, "home_cards", ordered)
    return {"home_cards": ordered}


