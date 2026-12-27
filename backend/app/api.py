"""HTTP routes: eval hooks, customer chat (secret link) and the ops console (login)."""
import base64
import hashlib
import hmac
import json
import secrets
import statistics
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import actions, cases, jobs, policy, store
from .agent import add_note
from .reviews import NEEDS_REVIEW, OPEN_REVIEW
from .tms.client import TmsRejected, TmsUnavailable

router = APIRouter(prefix="/api")
SESSION_SECONDS = 8 * 3600
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def services(request: Request):
    if request.app.state.services is None:
        raise HTTPException(503, "not configured")
    return request.app.state.services


def throttle(request: Request, bucket: str, per_minute: int):
    client = request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or (
        request.client.host if request.client else "?")
    with _hits_lock:
        seen, now = _hits[(bucket, client)], time.monotonic()
        while seen and seen[0] < now - 60:
            seen.popleft()
        if len(seen) >= per_minute:
            raise HTTPException(429, "too many requests")
        seen.append(now)


# ---- conversation links (chat page and eval hooks share them) ----

def new_link(s, case_id, hours: int = 72) -> str:
    token = secrets.token_urlsafe(24)
    with s.db.tx() as conn:
        conn.execute("INSERT INTO chat_links (token_hash, case_id, expires_at) VALUES"
                     " (%s,%s, now() + make_interval(hours => %s))",
                     (s.crypto.hash("link", token), case_id, hours))
    return token


def linked_case(s, token: str):
    with s.db.tx() as conn:
        row = conn.execute("SELECT case_id FROM chat_links WHERE token_hash=%s AND"
                           " expires_at > now()", (s.crypto.hash("link", token),)).fetchone()
    if not row:
        raise HTTPException(404, "no such conversation")
    return row["case_id"]


# ---- eval hooks ----

class EvalStart(BaseModel):
    awb: str = Field(min_length=1, max_length=80)
    tms_api_key: str = Field(min_length=1, max_length=200)


class Turn(BaseModel):
    text: str = Field(default="", max_length=4000)
    id: str | None = Field(default=None, max_length=80)


def eval_enabled(request: Request):
    s = services(request)
    if not s.settings.enable_eval_hooks:
        raise HTTPException(404, "eval hooks are off")
    return s


@router.post("/eval/conversations")
def eval_start(body: EvalStart, request: Request, s=Depends(eval_enabled)):
    throttle(request, "eval-start", 120)
    tenant = store.ensure_tenant(s.db, s.crypto, body.tms_api_key)
    try:
        s.ingestor.ingest_awb(tenant, body.awb, deadline=time.monotonic() + 20)
    except Exception as exc:  # the key or the TMS; never echo either
        raise HTTPException(502, f"TMS lookup failed: {type(exc).__name__}") from None
    with s.db.tx() as conn:
        case = conn.execute("SELECT * FROM cases WHERE tenant_id=%s AND awb=%s ORDER BY"
                            " attempted_at DESC, attempt_no DESC LIMIT 1",
                            (tenant, body.awb)).fetchone()
    if not case:
        raise HTTPException(404, "no open NDR for that AWB")
    messages = s.agent.restart(case)
    return {"conversation_id": new_link(s, case["id"]),
            "messages": [{"text": m} for m in messages]}


@router.post("/eval/conversations/{conversation_id}/messages")
def eval_message(conversation_id: str, body: Turn, s=Depends(eval_enabled)):
    case_id = linked_case(s, conversation_id)
    return {"messages": [{"text": m} for m in s.agent.handle(case_id, body.text, body.id)]}


# ---- customer chat ----

def transcript(s, case_id, mark_opened=False):
    with s.db.tx() as conn:
        if mark_opened:
            conn.execute("UPDATE messages SET opened_at=now() WHERE case_id=%s AND"
                         " direction='out' AND opened_at IS NULL", (case_id,))
        rows = conn.execute("SELECT id, direction, author, text, sent_at FROM messages WHERE"
                            " case_id=%s ORDER BY queued_at, sent_at", (case_id,)).fetchall()
    return [{**row, "text": s.crypto.decrypt(row["text"])} for row in rows]


@router.get("/chat/{token}")
def chat_read(token: str, request: Request, s=Depends(services)):
    throttle(request, "chat-read", 90)
    return {"messages": transcript(s, linked_case(s, token), mark_opened=True)}


@router.post("/chat/{token}")
def chat_send(token: str, body: Turn, request: Request, s=Depends(services)):
    throttle(request, "chat-send", 20)
    s.agent.handle(linked_case(s, token), body.text, body.id)
    return {"ok": True}


# ---- ops console ----

def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def matches(password: str, stored: str) -> bool:
    salt = bytes.fromhex(stored.split("$")[0])
    return hmac.compare_digest(hash_password(password, salt), stored)


def ensure_operator(s):
    """CONSOLE_PASSWORD sets the password when it is new or has itself been changed. Otherwise
    the password chosen in the console stays."""
    user, password = s.settings.console_user, s.settings.console_password
    if not password:
        return
    key = f"console_password_env:{user}"
    with s.db.tx() as conn:
        seen = conn.execute("SELECT value FROM settings WHERE key=%s", (key,)).fetchone()
        exists = conn.execute("SELECT 1 FROM operators WHERE username=%s", (user,)).fetchone()
        if exists and seen and matches(password, seen["value"]):
            return
        hashed = hash_password(password)
        conn.execute("INSERT INTO operators (username, password_hash) VALUES (%s,%s) ON CONFLICT"
                     " (username) DO UPDATE SET password_hash=excluded.password_hash",
                     (user, hashed))
        conn.execute("INSERT INTO settings VALUES (%s,%s) ON CONFLICT (key) DO UPDATE SET"
                     " value=excluded.value", (key, hashed))


def _sign(s, user: str, expires: int) -> str:
    body = base64.urlsafe_b64encode(json.dumps([user, expires]).encode()).decode()
    return f"{body}.{s.crypto.hash('session', body)}"


def operator(request: Request, s=Depends(services)) -> str:
    body, _, mac = request.cookies.get("session", "").partition(".")
    if body and hmac.compare_digest(mac, s.crypto.hash("session", body)):
        user, expires = json.loads(base64.urlsafe_b64decode(body))
        if expires > time.time():
            # A custom header cannot be sent cross-site without permission (CSRF).
            if request.method != "GET" and request.headers.get("x-console") != "1":
                raise HTTPException(403, "missing header")
            return user
    raise HTTPException(401, "log in")


def session_expiry(request: Request) -> int:
    """Only call after `operator` has checked the signature."""
    body = request.cookies.get("session", "").partition(".")[0]
    return json.loads(base64.urlsafe_b64decode(body))[1]


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


@router.post("/console/login")
def login(body: Login, request: Request, response: Response, s=Depends(services)):
    throttle(request, "login", 8)
    ensure_operator(s)
    with s.db.tx() as conn:
        row = conn.execute("SELECT password_hash FROM operators WHERE username=%s",
                           (body.username,)).fetchone()
    stored = row["password_hash"] if row else hash_password("unused")
    if not matches(body.password, stored) or not row:
        raise HTTPException(401, "wrong username or password")
    response.set_cookie("session", _sign(s, body.username, int(time.time()) + SESSION_SECONDS),
                        httponly=True, samesite="strict", max_age=SESSION_SECONDS,
                        secure=s.settings.public_base_url.startswith("https://"))
    return {"user": body.username}


@router.post("/console/logout")
def logout(response: Response, user=Depends(operator)):
    response.delete_cookie("session")
    return {"ok": True}


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)
    confirm: str = Field(max_length=200)


@router.post("/console/password")
def change_password(body: PasswordChange, request: Request, user=Depends(operator),
                    s=Depends(services)):
    throttle(request, "password", 8)
    with s.db.tx() as conn:
        row = conn.execute("SELECT password_hash FROM operators WHERE username=%s FOR UPDATE",
                           (user,)).fetchone()
        if not row or not matches(body.current, row["password_hash"]):
            raise HTTPException(403, "the current password is wrong")
        if len(body.new) < 8:
            raise HTTPException(422, "use at least 8 characters")
        if body.new != body.confirm:
            raise HTTPException(422, "the new passwords do not match")
        if body.new == body.current:
            raise HTTPException(422, "choose a password different from the current one")
        conn.execute("UPDATE operators SET password_hash=%s WHERE username=%s",
                     (hash_password(body.new), user))
        store.add_event(conn, s.demo_tenant, None, "password_changed", {}, f"operator:{user}")
    return {"ok": True}


def demo_case(s, case_id):
    """The console shows the demo tenant only, never cases created with an evaluator's key."""
    with s.db.tx() as conn:
        case = conn.execute("SELECT * FROM cases WHERE id=%s AND tenant_id=%s",
                            (case_id, s.demo_tenant)).fetchone()
    if not case:
        raise HTTPException(404, "no such case")
    return case


def like(value: str) -> str:
    """A literal substring for ILIKE."""
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@router.get("/console/cases")
def list_cases(state: str = "", reason: str = "", brand: str = "", language: str = "",
               awb: str = "", q: str = "", metric: str = "", offset: int = 0,
               user=Depends(operator), s=Depends(services)):
    from .console import METRICS  # console imports this module

    if metric and metric not in METRICS:
        raise HTTPException(422, "unknown filter")
    where, args = ["tenant_id=%s"], [s.demo_tenant]
    extra = ""
    if state == "NEEDS_REVIEW":
        extra, state = f" AND {NEEDS_REVIEW}", ""
    elif state == "NEEDS_OPS":  # the two labels never overlap
        extra = f" AND NOT ({NEEDS_REVIEW})"
    for column, value in (("state", state), ("reason_code", reason), ("language", language)):
        if value:
            where.append(f"{column}=%s")
            args.append(value)
    for column, value in (("brand", brand.strip()), ("awb", awb.strip())):
        if value:
            where.append(f"{column} ILIKE %s")
            args.append(like(value))
    if q.strip():
        where.append("(awb ILIKE %s OR brand ILIKE %s)")
        args += [like(q.strip())] * 2
    condition = " AND ".join(f"c.{w}" for w in where)
    condition = condition.replace("c.(awb ILIKE %s OR brand", "(c.awb ILIKE %s OR c.brand")
    condition += extra
    if metric:
        condition += " AND " + METRICS[metric]
    with s.db.tx() as conn:
        total = conn.execute("SELECT count(*) AS n FROM cases c WHERE " + condition,
                             args).fetchone()["n"]
        rows = conn.execute(
            "SELECT c.id, c.awb, c.brand, c.reason_code, c.language, c.state, c.close_reason,"
            " c.control_mode, c.city, c.attempted_at,"
            # The state machine writes an event for every change, so this is exact.
            " (SELECT max(e.at) FROM events e WHERE e.case_id=c.id AND e.type IN"
            " ('case_state','ingested')) AS status_changed_at,"
            " EXISTS(SELECT 1 FROM actions a WHERE a.case_id=c.id AND a.state='UNKNOWN')"
            " AS unproven,"
            " (SELECT max(e.at) FROM events e WHERE e.case_id=c.id AND e.type='escalated')"
            " AS escalated_at,"
            f" ({NEEDS_REVIEW}) AS needs_review, ({OPEN_REVIEW}) AS change_requested,"
            " GREATEST((SELECT max(m.sent_at) FROM messages m WHERE m.case_id=c.id),"
            " (SELECT max(e.at) FROM events e WHERE e.case_id=c.id AND e.type<>'ingested'))"
            " AS last_activity_at"
            " FROM cases c WHERE " + condition +
            " ORDER BY last_activity_at DESC NULLS LAST, c.attempted_at DESC, c.id"
            " LIMIT 50 OFFSET %s", [*args, max(offset, 0)]).fetchall()
    return {"cases": rows, "total": total}


@router.get("/console/cases/{case_id}")
def case_detail(case_id: uuid.UUID, shipment: bool = False, user=Depends(operator),
                s=Depends(services)):
    case = demo_case(s, case_id)
    with s.db.tx() as conn:
        events = conn.execute("SELECT type, data, actor, at FROM events WHERE case_id=%s"
                              " ORDER BY at, id", (case_id,)).fetchall()
        acts = conn.execute(ACTIONS_SQL, (case_id,)).fetchall()
        paused = store.is_paused(conn, case["tenant_id"], case["brand"])
        opted_out = store.is_opted_out(conn, case["tenant_id"], case["phone_hash"])
        flags = conn.execute(f"SELECT ({NEEDS_REVIEW}) AS needs_review, ({OPEN_REVIEW}) AS"
                             " change_requested FROM cases c WHERE c.id=%s", (case_id,)).fetchone()
    tms = None
    if shipment:  # only on request: it spends the TMS rate limit
        try:
            data = s.client_for(case["tenant_id"]).get_shipment(
                case["awb"], deadline=time.monotonic() + 10)
            tms = {k: data.get(k) for k in ("status", "payment_mode", "next_attempt",
                                            "opted_out")}
            if tms.get("opted_out"):
                with s.db.tx() as conn:
                    store.record_opt_out(conn, case["tenant_id"], case["phone_hash"])
                opted_out = True
            tms["timeline"] = [{k: e.get(k) for k in ("at", "event", "detail")}
                               for e in data.get("timeline") or []]
        except Exception as exc:
            tms = {"error": type(exc).__name__}
    link = payment_link_of(s, case, acts, tms)
    if link:
        with s.db.tx() as conn:
            acts = conn.execute(ACTIONS_SQL, (case_id,)).fetchall()
    keep = ("id", "awb", "brand", "reason_code", "language", "state", "close_reason",
            "control_mode", "city", "attempt_no", "attempted_at")
    return {"case": {**{k: case[k] for k in keep}, **flags,
                     "customer": s.crypto.decrypt(case["customer_name"]),
                     "phone": s.crypto.decrypt(case["phone"]),
                     "address": json.loads(s.crypto.decrypt(case["address"]))},
            "messages": transcript(s, case_id), "events": events, "actions": acts,
            "shipment": tms, "phone_opted_out": opted_out, "payment_link": link,
            "ai_off": paused, "confirmed_request": confirmed_request(s, case),
            "valid_days": [d.isoformat() for d in policy.valid_days()]}


ACTIONS_SQL = (
    "SELECT a.id, a.type, a.state, a.result, a.created_at, CASE WHEN a.proposal_id='stop' THEN"
    " 'customer_stop' WHEN a.proposal_id LIKE 'op:%%' THEN 'operator' ELSE 'agent' END AS origin,"
    " (SELECT e.actor FROM events e WHERE e.case_id=a.case_id AND e.type='operator_write' AND"
    " e.data->>'action_id'=a.id::text LIMIT 1) AS actor FROM actions a WHERE a.case_id=%s"
    " ORDER BY a.created_at")


def confirmed_request(s, case) -> dict | None:
    """What the customer said yes to while AI was off. Address text stays sealed."""
    request = s.agent.draft(s.agent.case(case["id"])).get("confirmed")
    if not request or case["state"] != "NEEDS_OPS":
        return None
    params = request["params"]
    return {"type": request["type"], "date": params.get("date"), "slot": params.get("slot")}


def payment_link_of(s, case, acts, tms) -> str | None:
    """The link of this case's verified payment switch. Stored once on the action if missing
    (switches made before links were kept); nothing new is sent or created in the TMS."""
    done = next((a for a in acts if a["type"] == "prepaid" and a["state"] == "VERIFIED"), None)
    if not done:
        return None
    if link := (done["result"] or {}).get("payment_link"):
        return link
    if not tms or "error" in tms:
        return None
    link = actions.payment_link(tms)
    if link:
        with s.db.tx() as conn:
            conn.execute("UPDATE actions SET result = COALESCE(result, '{}'::jsonb) ||"
                         " jsonb_build_object('payment_link', %s::text) WHERE id=%s",
                         (link, done["id"]))
    return link


@router.get("/console/optouts")
def opt_outs(user=Depends(operator), s=Depends(services)):
    """Read only: who is blocked. There is deliberately no way to lift a STOP here."""
    with s.db.tx() as conn:
        phones = conn.execute("SELECT count(*) AS n FROM opt_outs WHERE tenant_id=%s",
                              (s.demo_tenant,)).fetchone()["n"]
        rows = conn.execute(
            "SELECT c.id, c.awb, c.brand, c.state, c.phone, o.created_at AS opted_out_at"
            " FROM opt_outs o"
            " JOIN cases c ON c.tenant_id=o.tenant_id AND c.phone_hash=o.phone_hash WHERE"
            " o.tenant_id=%s ORDER BY o.created_at DESC, c.awb LIMIT 100",
            (s.demo_tenant,)).fetchall()
    for row in rows:
        row["phone"] = "******" + s.crypto.decrypt(row["phone"])[-4:]
    return {"phones": phones, "cases": rows}


def handling(conn, case) -> dict:
    """Who has the case, and since when the current handling period began."""
    began = conn.execute(
        "SELECT COALESCE((SELECT max(at) FROM events WHERE case_id=%(c)s AND (type='released' OR"
        " (type='case_state' AND actor LIKE 'operator:%%' AND data->>'to'='AWAITING_CUSTOMER'))),"
        " (SELECT min(at) FROM events WHERE case_id=%(c)s AND type='case_state')) AS at",
        {"c": case["id"]}).fetchone()["at"]
    if case["control_mode"] == "human":
        began = conn.execute(
            "SELECT min(at) AS at FROM events WHERE case_id=%s AND type='takeover' AND"
            " at >= COALESCE(%s, '-infinity'::timestamptz)", (case["id"], began)).fetchone()["at"]
    return {**{k: case[k] for k in ("id", "awb", "brand", "reason_code", "state")},
            "handler": case["control_mode"], "since": began}


def live(s, conn) -> dict:
    """`processing` is work happening this moment; `latest` is the open case last touched."""
    columns = "SELECT id, awb, brand, reason_code, state, control_mode FROM cases"
    busy = []
    for case_id, started in list(s.agent.active.items()):
        case = conn.execute(columns + " WHERE id=%s AND tenant_id=%s",
                            (case_id, s.demo_tenant)).fetchone()
        if case:
            busy.append({**handling(conn, case), "working_since": started})
    latest = conn.execute(
        "SELECT c.id, c.awb, c.brand, c.reason_code, c.state, c.control_mode FROM messages m"
        " JOIN cases c ON c.id=m.case_id WHERE c.tenant_id=%s AND c.state NOT IN"
        " ('RESOLVED','CLOSED') ORDER BY m.sent_at DESC NULLS LAST LIMIT 1",
        (s.demo_tenant,)).fetchone()
    return {"processing": busy, "latest": handling(conn, latest) if latest else None}


def active(conn, tenant) -> list[dict]:
    """Open, AI-handled, waiting on the customer or writing. Resolved and handed-over never."""
    rows = conn.execute(
        "SELECT c.id, c.awb, c.brand, c.reason_code, c.state, c.control_mode, c.language, c.city,"
        " m.sent_at AS last_message_at FROM cases c JOIN LATERAL (SELECT max(sent_at) AS sent_at"
        " FROM messages WHERE case_id=c.id) m ON m.sent_at IS NOT NULL WHERE c.tenant_id=%s AND"
        " c.control_mode='ai' AND c.state IN"
        " ('AWAITING_CUSTOMER','AWAITING_CONFIRMATION','ACTION_PENDING')"
        " ORDER BY m.sent_at DESC LIMIT 10", (tenant,)).fetchall()
    return [{**handling(conn, r), "language": r["language"], "city": r["city"],
             "last_message_at": r["last_message_at"]} for r in rows]


def latest_message(s, conn) -> dict | None:
    row = conn.execute(
        "SELECT c.id, c.awb, c.brand, m.author, m.text, m.sent_at FROM messages m JOIN cases c"
        " ON c.id=m.case_id WHERE c.tenant_id=%s ORDER BY m.sent_at DESC NULLS LAST,"
        " m.queued_at DESC LIMIT 1", (s.demo_tenant,)).fetchone()
    return {**row, "text": s.crypto.decrypt(row["text"])} if row else None


def ai_status(s, kill: bool, paused: list) -> dict:
    """paused: switched off on purpose. error: on, but the model cannot be used right now."""
    model = s.agent.llm
    half = bool(model.base_url) != bool(model.model)
    status, detail = "active", "" if model.enabled else "rules only, no AI model configured"
    if half:
        status, detail = "error", "the AI model configuration is incomplete"
    elif model.enabled and model.last_ok is False:
        status = "error"
        detail = (f"the last AI model call failed ({model.last_error or 'no answer'});"
                  " rule-based replies still work")
    if kill:
        status, detail = "paused", "switched off by an operator"
    if paused:
        detail = "; ".join(filter(None, [detail, "paused brands: " + ", ".join(paused)]))
    return {"status": status, "detail": detail, "model": model.model if model.enabled else None,
            "model_last_ok": model.last_ok}


class ConsoleAction(BaseModel):
    text: str = Field(default="", max_length=1000)
    outcome: str = Field(default="", max_length=40)
    verified_in_tms: bool = False
    date: str = Field(default="", max_length=10)
    slot: str = Field(default="", max_length=20)
    reference: str = Field(default="", max_length=60)
    contact: str = Field(default="", max_length=20)


OPTED_OUT = "this phone number opted out (STOP): nothing can be sent"
OUTCOMES = ("reattempt_booked", "address_corrected", "prepaid_switched", "return_confirmed",
            "customer_contacted", "issue_resolved", "other")
CONTACTS = ("phone", "chat", "email", "in_person")


def read_shipment(s, case) -> dict:
    """A live TMS read. A TMS-side opt-out is recorded here as a local block too."""
    try:
        shipment = s.client_for(case["tenant_id"]).get_shipment(
            case["awb"], deadline=time.monotonic() + 15)
    except (TmsUnavailable, TmsRejected):
        raise cases.NotAllowed("the TMS could not be read; nothing changed, try again") from None
    if shipment.get("opted_out"):
        with s.db.tx() as conn:
            store.record_opt_out(conn, case["tenant_id"], case["phone_hash"])
    return shipment


def verification_for(s, case, shipment: dict, body: ConsoleAction) -> dict:
    """Does the TMS show what the operator says? Returns the record to keep, or refuses."""
    booked = shipment.get("next_attempt") or {}
    if body.outcome == "reattempt_booked" and (
            not body.date or (booked.get("date"), booked.get("slot")) != (body.date, body.slot)):
        shown = f"{booked.get('date')}, {booked.get('slot')}" if booked else "no booking"
        raise cases.NotAllowed(f"the TMS shows {shown}, not the date and slot entered")
    if body.outcome == "address_corrected":
        now, before = shipment.get("address") or {}, json.loads(s.crypto.decrypt(case["address"]))
        if not now or all(now.get(k) == before.get(k) for k in ("line1", "landmark", "pincode")):
            raise cases.NotAllowed("the TMS still shows the address from the failed attempt")
    if body.outcome == "prepaid_switched" and shipment.get("payment_mode") != "PREPAID_PENDING":
        raise cases.NotAllowed(f"the TMS shows payment mode {shipment.get('payment_mode')}")
    if body.outcome == "return_confirmed" and shipment.get("status") != "RTO_CONFIRMED":
        raise cases.NotAllowed(f"the TMS shows {shipment.get('status')}, not a confirmed return")
    if body.outcome == "customer_contacted" and body.contact not in CONTACTS:
        raise cases.NotAllowed("choose how the customer was contacted")
    record = {"outcome": body.outcome, "status": shipment.get("status"),
              "payment_mode": shipment.get("payment_mode"),
              "next_attempt": {k: booked.get(k) for k in ("date", "slot")} if booked else None,
              "note": body.text.strip(), "reference": body.reference.strip(), "write": False}
    if body.outcome == "customer_contacted":
        record["contact"] = body.contact
    return record


def unresolved(conn, case_id, states=("PENDING", "IN_FLIGHT", "ACKNOWLEDGED", "UNKNOWN")):
    return conn.execute("SELECT id FROM actions WHERE case_id=%s AND state = ANY(%s)",
                        (case_id, list(states))).fetchone()


@router.post("/console/cases/{case_id}/{what}")
def case_action(case_id: uuid.UUID, what: str, body: ConsoleAction, user=Depends(operator),
                s=Depends(services)):
    case = demo_case(s, case_id)
    actor = f"operator:{user}"
    try:
        if what in ("takeover", "send"):
            with s.db.tx() as conn:  # same row lock the AI takes before it speaks
                cases.lock_case(conn, case["tenant_id"], case_id)
                conn.execute("UPDATE cases SET control_mode='human' WHERE id=%s", (case_id,))
                if what == "send" and store.is_opted_out(conn, case["tenant_id"],
                                                         case["phone_hash"]):
                    raise cases.NotAllowed(OPTED_OUT)
                add_note(conn, case, "takeover", actor)
            if what == "send" and not s.agent.post(case, body.text, author="human"):
                raise cases.NotAllowed(OPTED_OUT)
        elif what == "release":
            if case["state"] == "NEEDS_OPS":
                cases.release_to_ai(s.db, case["tenant_id"], case_id, user)
            else:
                with s.db.tx() as conn:
                    locked = cases.lock_case(conn, case["tenant_id"], case_id)
                    if locked["state"] not in cases.OPEN_STATES:
                        raise cases.NotAllowed(
                            f"the case is {locked['state']}; it cannot go back to the AI")
                    if store.is_paused(conn, case["tenant_id"], case["brand"]):
                        raise cases.NotAllowed(cases.AI_OFF)
                    if store.is_opted_out(conn, case["tenant_id"], case["phone_hash"]):
                        raise cases.NotAllowed("customer has opted out")
                    if locked["control_mode"] == "ai":
                        raise cases.NotAllowed("the AI already has this case")
                    if unresolved(conn, case_id):
                        raise cases.NotAllowed("an action is still unresolved")
                    conn.execute("UPDATE cases SET control_mode='ai' WHERE id=%s", (case_id,))
                    add_note(conn, case, "released", actor)
            s.agent.forget_confirmed(s.agent.case(case_id))
        elif what == "resolve":
            if body.outcome not in OUTCOMES or not body.text.strip() or not body.verified_in_tms:
                raise cases.NotAllowed("choose an outcome, write a note and confirm the TMS check")
            with s.db.tx() as conn:  # refuse early, before spending a TMS call
                cases.check_resolvable(conn, cases.lock_case(conn, case["tenant_id"], case_id))
            record = verification_for(s, case, read_shipment(s, case), body)
            cases.resolve_by_operator(s.db, case["tenant_id"], case_id, user, body.text.strip(),
                                      record)
        elif what == "book":
            row = s.agent.case(case_id)
            request = s.agent.draft(row).get("confirmed")
            if not request:
                raise cases.NotAllowed("there is no customer-confirmed request to send")
            params = request["params"]
            if request["type"] == "reattempt" and not policy.slot_ok(
                    date.fromisoformat(params["date"]), params["slot"]):
                raise cases.NotAllowed("that date or slot has passed: ask the customer again")
            with s.db.tx() as conn:
                if request["type"] not in policy.allowed(conn, row):
                    raise cases.NotAllowed("the brand policy does not allow this action")
            try:
                action = actions.operator_write(s.db, s.crypto, case["tenant_id"], case_id, user,
                                                request)
            except actions.ActionConflict as exc:
                raise cases.NotAllowed(str(exc)) from None
            state = s.worker.settle(action["id"], 30)
            if state == "VERIFIED":
                s.agent.forget_confirmed(s.agent.case(case_id))
            return {"ok": True, "verified": state == "VERIFIED", "message":
                    {"VERIFIED": "Booked and verified in the TMS. The customer was not messaged.",
                     "FAILED": "The write failed. See the Writes tab."}.get(
                         state, "Sent, not yet proven. See the Writes tab.")}
        elif what in ("reopen", "close"):
            cases.change_resolved(s.db, case["tenant_id"], case_id, user,
                                  "NEEDS_OPS" if what == "reopen" else "CLOSED",
                                  body.text.strip())
        elif what == "reconcile":
            with s.db.tx() as conn:
                action = unresolved(conn, case_id, ("UNKNOWN",))
            job = action and jobs.claim_reconcile(s.db, action["id"])
            if not job:
                raise cases.NotAllowed("there is no unknown write to check")
            with s.db.tx() as conn:
                add_note(conn, case, "reconcile_requested", actor)
            s.worker._run(job)  # one read-only check, now
            with s.db.tx() as conn:
                done = not unresolved(conn, case_id, ("UNKNOWN",))
            return {"ok": True, "verified": done, "message":
                    "Verified: the TMS shows the change." if done else
                    "Still unproven: the TMS does not show it, or could not be read."}
        elif what == "reviewed":  # clears the request only; no booking or payment changes
            with s.db.tx() as conn:
                if not conn.execute("SELECT 1 FROM cases c WHERE c.id=%s AND " + OPEN_REVIEW,
                                    (case_id,)).fetchone():
                    raise cases.NotAllowed("there is no open change request")
                add_note(conn, case, "change_reviewed", actor)
        elif what == "outreach":  # the fixed opening template: no AI involved
            with s.db.tx() as conn:
                locked = cases.lock_case(conn, case["tenant_id"], case_id)
                if locked["state"] != "NEW":
                    raise cases.NotAllowed("already contacted")
                if store.is_opted_out(conn, case["tenant_id"], case["phone_hash"]):
                    raise cases.NotAllowed(OPTED_OUT)
            shipment = read_shipment(s, case)
            if shipment.get("opted_out"):
                s.agent._move(locked, "CLOSED", close_reason="opted_out")
                raise cases.NotAllowed("the TMS shows this customer opted out; nothing was sent")
            if shipment.get("status") != "NDR" or shipment.get("next_attempt"):
                s.agent._move(locked, "CLOSED", close_reason="shipment_closed")
                raise cases.NotAllowed("the shipment no longer needs contact; nothing was sent")
            if not s.agent.open(locked, manual=True):
                raise cases.NotAllowed("the message was not sent")
            with s.db.tx() as conn:
                add_note(conn, case, "outreach_sent", actor)
            return {"ok": True, "verified": True,
                    "message": "Opening message sent to the customer chat"}
        elif what == "link":
            if case["state"] == "NEW":
                s.agent.open(case)
            with s.db.tx() as conn:
                add_note(conn, case, "chat_link_created", actor)
            return {"token": new_link(s, case_id)}
        else:
            raise HTTPException(404, "unknown action")
    except cases.NotAllowed as exc:
        raise HTTPException(409, str(exc)) from None
    return {"ok": True}


@router.get("/console/overview")
def overview(user=Depends(operator), s=Depends(services)):
    from .console import METRICS, attention_items, home_cards  # console imports this module

    tenant = s.demo_tenant
    with s.db.tx() as conn:
        def one(sql):
            return conn.execute(sql, (tenant,)).fetchone()["n"]

        def count(metric):  # the same condition the filtered case list uses
            return one("SELECT count(*) AS n FROM cases c WHERE c.tenant_id=%s AND "
                       + METRICS[metric])

        contacted, rescued = count("contacted"), count("rescued")
        opened, resolved = count("opened"), count("resolved")
        minutes = [r["m"] for r in conn.execute(
            "SELECT extract(epoch FROM (min(e.at) - c.attempted_at))/60 AS m FROM events e JOIN"
            " cases c ON c.id=e.case_id WHERE c.tenant_id=%s AND e.type='case_state' AND"
            " e.data->>'to'='RESOLVED' GROUP BY c.id", (tenant,))]
        items = attention_items(conn, tenant)
        escalated, unproven = count("escalated"), count("unproven")
        cards = home_cards(conn)
        open_now = active(conn, tenant)
        kill = conn.execute("SELECT 1 FROM settings WHERE key='kill_switch' AND value='on'"
                            ).fetchone() is not None
        paused = [r["brand"] for r in conn.execute(
            "SELECT brand FROM brand_config WHERE tenant_id=%s AND paused", (tenant,))]
        def grouped(column):
            return conn.execute(f"SELECT {column} AS k, count(*) AS n FROM cases WHERE"
                                f" tenant_id=%s GROUP BY {column} ORDER BY n DESC",
                                (tenant,)).fetchall()
        brands = [r["k"] for r in grouped("brand")]
        reasons, languages = grouped("reason_code"), grouped("language")
        series = conn.execute(
            "WITH hours AS (SELECT generate_series(date_trunc('hour', now()) - interval"
            " '23 hours', date_trunc('hour', now()), interval '1 hour') AS h), ev AS ("
            " SELECT date_trunc('hour', min(m.sent_at)) AS h, 'contacted' AS k FROM messages m"
            " JOIN cases c ON c.id=m.case_id WHERE c.tenant_id=%s AND m.direction='out'"
            " GROUP BY c.id UNION ALL SELECT date_trunc('hour', e.at), CASE e.data->>'to' WHEN"
            " 'RESOLVED' THEN 'resolved' ELSE 'needs_ops' END FROM events e WHERE e.tenant_id=%s"
            " AND e.type='case_state' AND e.data->>'to' IN ('RESOLVED','NEEDS_OPS'))"
            " SELECT hours.h AS at,"
            " count(*) FILTER (WHERE ev.k='contacted') AS contacted,"
            " count(*) FILTER (WHERE ev.k='resolved') AS resolved,"
            " count(*) FILTER (WHERE ev.k='needs_ops') AS needs_ops"
            " FROM hours LEFT JOIN ev ON ev.h=hours.h GROUP BY hours.h ORDER BY hours.h",
            (tenant, tenant)).fetchall()
        by_state = conn.execute("SELECT state, count(*) AS n FROM cases WHERE tenant_id=%s"
                                " GROUP BY state", (tenant,)).fetchall()
        ai = ai_status(s, kill, paused)
        now_handling, last_message = live(s, conn), latest_message(s, conn)
    return {"metrics": {
        "contacted": contacted, "opened": opened, "resolved_verified": resolved,
        "rescued_percent_proxy": round(100 * rescued / contacted, 1) if contacted else None,
        "median_minutes_to_resolve": round(statistics.median(minutes)) if minutes else None,
        "rescued": rescued,
        # Not measured: model token prices and hosting are not metered.
        "rupees_per_rescue": None,
        "escalated": escalated, "needs_attention": len(items), "unproven": unproven},
        "states": by_state, "brands": brands, "reasons": reasons, "languages": languages,
        "series": series, "attention_total": len(items), "home_cards": cards, "active": open_now,
        "kill_switch": kill, "paused_brands": paused, "ai": ai, "now": now_handling,
        "latest_message": last_message,
        "last_poll_cases": sum(r["n"] for r in by_state)}


class Switch(BaseModel):
    on: bool
    brand: str | None = Field(default=None, max_length=80)


@router.post("/console/pause")
def pause(body: Switch, user=Depends(operator), s=Depends(services)):
    with s.db.tx() as conn:
        if body.brand:
            known = conn.execute(
                "SELECT brand FROM cases WHERE tenant_id=%s AND lower(brand)=lower(%s) LIMIT 1",
                (s.demo_tenant, body.brand.strip())).fetchone()
            if not known:
                raise HTTPException(404, "no such brand")
            body.brand = known["brand"]
            conn.execute("INSERT INTO brand_config (tenant_id, brand, paused) VALUES (%s,%s,%s)"
                         " ON CONFLICT (tenant_id, brand) DO UPDATE SET paused=excluded.paused",
                         (s.demo_tenant, body.brand, body.on))
        else:
            conn.execute("INSERT INTO settings VALUES ('kill_switch', %s) ON CONFLICT (key) DO"
                         " UPDATE SET value=excluded.value", ("on" if body.on else "off",))
        store.add_event(conn, s.demo_tenant, None, "pause",
                        {"brand": body.brand, "on": body.on}, f"operator:{user}")
    s.worker.wake.set()
    return {"ok": True}

