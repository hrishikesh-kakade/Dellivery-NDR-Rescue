"""TMS writes: create (with the customer's yes), send, retry, verify.

The action state says what happened to the write; only a GET makes it VERIFIED.
"""
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta

from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

from . import cases, jobs
from .store import add_event, is_opted_out, is_paused, record_opt_out
from .tms.client import TmsRejected, TmsUnavailable
from .tms.limiter import CUSTOMER, RECONCILE

# Older than this, the TMS may have forgotten the key: read only, never resend.
RESEND_MAX_AGE = timedelta(hours=6)
CALL_BUDGET_SECONDS = 90
PAUSED_RECHECK_SECONDS = 300
RECONCILE_DELAY_SECONDS = 900
UNRESOLVED = ("PENDING", "IN_FLIGHT", "ACKNOWLEDGED", "UNKNOWN")

# The parts of a body that make two writes "the same"; note/reason carry our reference.
IDENTITY = {"reattempt": ("date", "slot"), "address": ("line1", "landmark", "city", "pincode"),
            "prepaid": ("mode",), "rto": (), "opt_out": ()}


class ActionConflict(Exception):
    pass


class LeaseLost(Exception):
    pass


def build_body(action_type: str, params: dict, ref: str) -> dict:
    body = {k: params[k] for k in IDENTITY[action_type] if k in params}
    if action_type == "prepaid":
        body = {"mode": "prepaid"}
    if action_type == "reattempt":
        body["note"] = f"NDR agent ref:{ref}"
    if action_type == "rto":
        body["reason"] = f"{params.get('reason', 'customer asked')} ref:{ref}"
    return body


def _insert(conn, crypto, case: dict, proposal_id: str, action_type: str, params: dict) -> dict:
    action_id = uuid.uuid4()
    body = build_body(action_type, params, action_id.hex[:8])
    identity = json.dumps({k: body.get(k) for k in IDENTITY[action_type]}, sort_keys=True)
    action = conn.execute(
        "INSERT INTO actions (id, case_id, tenant_id, awb, proposal_id, type, body, body_hash,"
        " idempotency_key) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (action_id, case["id"], case["tenant_id"], case["awb"], proposal_id, action_type,
         crypto.encrypt(json.dumps(body)), crypto.hash("body", identity), str(action_id))
    ).fetchone()
    jobs.enqueue(conn, "run_action", f"action:{action_id}", tenant_id=case["tenant_id"],
                 case_id=case["id"], action_id=action_id)
    add_event(conn, case["tenant_id"], case["id"], "action_created",
              {"action_id": str(action_id), "type": action_type, "proposal_id": proposal_id})
    return action


def _existing(conn, case_id, proposal_id):
    return conn.execute("SELECT * FROM actions WHERE case_id=%s AND proposal_id=%s",
                        (case_id, proposal_id)).fetchone()


def confirm(db, crypto, tenant_id, case_id, proposal_id: str) -> dict:
    """The customer's yes. Action + job + case state commit together. Repeatable."""
    try:
        with db.tx() as conn:
            case = cases.lock_case(conn, tenant_id, case_id)
            if found := _existing(conn, case_id, proposal_id):
                return found
            proposal = case["pending_proposal"]
            if (case["state"] != "AWAITING_CONFIRMATION" or not proposal
                    or proposal["id"] != proposal_id):
                raise ActionConflict("that proposal is no longer open")
            if case["control_mode"] != "ai":
                raise ActionConflict("a person has taken over this case")
            if is_opted_out(conn, tenant_id, case["phone_hash"]):
                raise ActionConflict("customer has opted out")
            params = proposal["params"]
            if "enc" in params:  # personal data is sealed while it waits for the yes
                params = json.loads(crypto.decrypt(params["enc"]))
            action = _insert(conn, crypto, case, proposal_id, proposal["type"], params)
            cases.transition(conn, case, "ACTION_PENDING")
            return action
    except UniqueViolation:
        raise ActionConflict("a matching write already exists for this shipment") from None


def by_operator(action: dict) -> bool:
    return str(action["proposal_id"]).startswith("op:")


def operator_write(db, crypto, tenant_id, case_id, operator: str, request: dict) -> dict:
    """Send what the customer already confirmed. Same ledger, stale check and verification."""
    try:
        with db.tx() as conn:
            case = cases.lock_case(conn, tenant_id, case_id)
            if case["state"] != "NEEDS_OPS":
                raise ActionConflict("only a case that needs ops can be booked by an operator")
            if is_opted_out(conn, tenant_id, case["phone_hash"]):
                raise ActionConflict("customer has opted out")
            if conn.execute("SELECT 1 FROM actions WHERE case_id=%s AND state = ANY(%s)"
                            " AND type<>'opt_out'", (case_id, list(UNRESOLVED))).fetchone():
                raise ActionConflict("a write is already pending or unproven")
            params = request["params"]
            if "enc" in params:
                params = json.loads(crypto.decrypt(params["enc"]))
            tries = conn.execute("SELECT count(*) AS n FROM actions WHERE case_id=%s AND"
                                 " starts_with(proposal_id, %s) AND state='FAILED'",
                                 (case_id, f"op:{request['id']}")).fetchone()["n"]
            proposal_id = f"op:{request['id']}:{tries}"
            if found := _existing(conn, case_id, proposal_id):
                return found
            action = _insert(conn, crypto, case, proposal_id, request["type"], params)
            add_event(conn, tenant_id, case_id, "operator_write",
                      {"action_id": str(action["id"]), "type": request["type"]},
                      f"operator:{operator}")
            return action
    except UniqueViolation:
        raise ActionConflict("a matching write already exists for this shipment") from None


def request_opt_out(db, crypto, tenant_id, case_id) -> dict:
    """STOP: needs no confirmation, and works even after takeover."""
    with db.tx() as conn:
        case = cases.lock_case(conn, tenant_id, case_id)
        conn.execute("INSERT INTO opt_outs (tenant_id, phone_hash) VALUES (%s,%s)"
                     " ON CONFLICT DO NOTHING", (tenant_id, case["phone_hash"]))
        conn.execute("UPDATE actions SET state='FAILED', result=%s WHERE case_id=%s"
                     " AND state='PENDING' AND type<>'opt_out'",
                     (Jsonb({"reason": "opted_out"}), case_id))
        return _existing(conn, case_id, "stop") or _insert(conn, crypto, case, "stop",
                                                           "opt_out", {})


def verify(action_type: str, body: dict, shipment: dict) -> tuple[bool, dict]:
    """Does this GET prove our write? Returns (proven, extra facts)."""
    timeline = shipment.get("timeline") or []
    if action_type in ("reattempt", "rto"):
        event = "REATTEMPT_SCHEDULED" if action_type == "reattempt" else "RTO_CONFIRMED"
        ref = body["note" if action_type == "reattempt" else "reason"].rsplit("ref:", 1)[1]
        ours = any(e.get("event") == event and f"ref:{ref}" in str(e.get("detail"))
                   for e in timeline)
        if action_type == "rto":
            return ours and shipment.get("status") == "RTO_CONFIRMED", {}
        booked = shipment.get("next_attempt") or {}
        same = booked.get("date") == body["date"] and booked.get("slot") == body["slot"]
        # Our write is on the timeline but something later replaced the booking.
        return ours, {"overwritten": True} if ours and not same else {}
    if action_type == "address":
        address = shipment.get("address") or {}
        return all(address.get(k) == body.get(k) for k in ("line1", "landmark", "pincode")), {}
    if action_type == "prepaid":
        link = payment_link(shipment)
        return shipment.get("payment_mode") == "PREPAID_PENDING", (
            {"payment_link": link} if link else {})
    return shipment.get("opted_out") is True, {}


LINK = re.compile(r"https://[^\s<>\"']+")


def payment_link(shipment: dict) -> str | None:
    """The link the TMS says it sent: the shipment field, else its timeline entry."""
    values = [shipment.get("payment_link")] + [
        e.get("detail") for e in shipment.get("timeline") or []
        if e.get("event") == "PAYMENT_LINK_SENT"]
    for value in values:
        if value and (found := LINK.search(str(value))):
            return found[0].rstrip(".,)}")
    return None


def stale_reason(action_type: str, shipment: dict) -> str | None:
    if shipment.get("status") != "NDR":
        return "status_not_ndr"
    if shipment.get("next_attempt"):
        return "attempt_already_booked"
    if shipment.get("opted_out"):
        return "opted_out"
    if action_type == "prepaid" and shipment.get("payment_mode") != "COD":
        return "not_cod"
    return None


class Executor:
    def __init__(self, db, crypto, client_for):
        self.db, self.crypto, self.client_for = db, crypto, client_for

    # ---- job handlers ----

    def run_action(self, job: dict):
        action = self._claim_action(job)
        if action is None or action["state"] in ("VERIFIED", "FAILED", "UNKNOWN"):
            return  # already settled: the job just needs marking done
        client = self.client_for(action["tenant_id"])
        body = json.loads(self.crypto.decrypt(action["body"]))
        deadline = time.monotonic() + job.get("budget", CALL_BUDGET_SECONDS)
        if action["state"] == "PENDING":
            if self._before_first_send(job, action, client, deadline):
                self._send(job, action, client, body, deadline, resend=False)
        elif action["state"] == "IN_FLIGHT":
            self._recover(job, action, client, body, deadline)
        else:  # ACKNOWLEDGED: never resent
            if not self._check(job, action, client, body, deadline):
                raise jobs.Requeue(why="not visible yet")

    def reconcile_action(self, job: dict):
        action = self._claim_action(job)
        if action is None or action["state"] != "UNKNOWN":
            return
        body = json.loads(self.crypto.decrypt(action["body"]))
        if not self._check(job, action, self.client_for(action["tenant_id"]), body,
                           time.monotonic() + CALL_BUDGET_SECONDS, RECONCILE):
            raise jobs.Requeue(RECONCILE_DELAY_SECONDS, why="still unproven")

    def give_up(self, job: dict):
        """Attempts are used up. The action is settled before the job is allowed to die."""
        with self.db.tx() as conn:
            if not jobs.holds_lease(conn, job):
                return
            action = conn.execute("SELECT * FROM actions WHERE id=%s",
                                  (job["action_id"],)).fetchone()
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            if job["type"] == "run_action" and action["state"] in UNRESOLVED:
                # PENDING means nothing was ever sent, so FAILED is true.
                state = "FAILED" if action["state"] == "PENDING" else "UNKNOWN"
                conn.execute("UPDATE actions SET state=%s, result=%s,"
                             " lease_generation=lease_generation+1 WHERE id=%s"
                             " AND state IN ('PENDING','IN_FLIGHT','ACKNOWLEDGED')",
                             (state, Jsonb({"reason": "attempts_exhausted"}), action["id"]))
                add_event(conn, case["tenant_id"], case["id"], "action_state",
                          {"action_id": str(action["id"]), "to": state})
                if state == "UNKNOWN":
                    jobs.enqueue(conn, "reconcile_action", f"reconcile:{action['id']}",
                                 delay=RECONCILE_DELAY_SECONDS, tenant_id=case["tenant_id"],
                                 case_id=case["id"], action_id=action["id"])
                self._needs_ops(conn, case, f"action_{state.lower()}")
            # Nothing left to do for a settled action: that job is done, not dead.
            settled = job["type"] == "run_action" and action["state"] not in UNRESOLVED
            conn.execute("UPDATE jobs SET status=%s, lease_until=NULL WHERE id=%s",
                         ("done" if settled else "dead", job["id"]))

    # ---- steps ----

    def _claim_action(self, job):
        with self.db.tx() as conn:
            if not jobs.holds_lease(conn, job):
                raise LeaseLost
            return conn.execute(
                "UPDATE actions SET lease_generation=lease_generation+1, attempts=attempts+1,"
                " lease_until=now() + make_interval(secs => %s) WHERE id=%s RETURNING *",
                (jobs.LEASE_SECONDS, job["action_id"])).fetchone()

    def _blocked(self, conn, action, case) -> str | None:
        """Why this write must not go out now (STOP itself is only subject to the pause)."""
        operator = by_operator(action)  # the AI switch and takeover stop the AI, not a person
        if not operator and is_paused(conn, case["tenant_id"], case["brand"]):
            return "paused"
        if action["type"] == "opt_out":
            return None
        if not operator and case["control_mode"] != "ai":
            return "takeover"
        if is_opted_out(conn, case["tenant_id"], case["phone_hash"]):
            return "opted_out"
        if case["state"] == "CLOSED":
            return "case_closed"
        return None

    def _before_first_send(self, job, action, client, deadline) -> bool:
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            why = self._blocked(conn, action, case)
        if why == "paused":
            raise jobs.Requeue(PAUSED_RECHECK_SECONDS, free=True, why=why)
        if why:
            self._cancel(action, why)
            return False
        if action["type"] != "opt_out":
            try:
                shipment = client.get_shipment(action["awb"], deadline=deadline)
            except TmsUnavailable:
                raise jobs.Requeue(why="stale check unavailable") from None
            except TmsRejected as exc:
                self._cancel(action, f"stale_check_{exc.code}", needs_ops=True)
                return False
            if stale := stale_reason(action["type"], shipment):
                if stale == "opted_out":
                    with self.db.tx() as conn:
                        record_opt_out(conn, case["tenant_id"], case["phone_hash"])
                self._cancel(action, f"stale_{stale}", needs_ops=True)
                return False
        # Last look, in the same transaction that commits us to sending.
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            if why := self._blocked(conn, action, case):
                raise jobs.Requeue(1, free=True, why=why)
            current = conn.execute("SELECT state FROM actions WHERE id=%s FOR UPDATE",
                                   (action["id"],)).fetchone()
            if current["state"] != "PENDING":
                return False  # cancelled while we were checking
            self._set_state(conn, action, "IN_FLIGHT")
        return True

    def _recover(self, job, action, client, body, deadline):
        """A previous worker (or attempt) may or may not have sent this."""
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            why = self._blocked(conn, action, case)
        too_old = datetime.now(UTC) - action["created_at"] > RESEND_MAX_AGE
        if not why and not too_old:
            return self._send(job, action, client, body, deadline, resend=True)  # same key+body
        if self._check(job, action, client, body, deadline):
            return
        if why == "paused":
            raise jobs.Requeue(PAUSED_RECHECK_SECONDS, free=True, why=why)
        self._unknown(action, why or "too_old_to_resend")

    def _send(self, job, action, client, body, deadline, *, resend):
        try:
            client.write(action["type"], action["awb"], body, action["idempotency_key"],
                         deadline=deadline)
        except TmsRejected as exc:
            proven = self._check(job, action, client, body, deadline)
            if proven:
                return
            # An earlier send may have landed: only a successful GET can rule that out.
            if exc.maybe_applied or (resend and proven is None):
                raise jobs.Requeue(why="rejected after an unanswered attempt") from None
            with self.db.tx() as conn:
                case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
                self._set_state(conn, action, "FAILED", {"reason": exc.code})
                self._needs_ops(conn, case, "action_failed")
            return
        except TmsUnavailable:
            if self._check(job, action, client, body, deadline):
                return
            raise jobs.Requeue(why="write unanswered") from None
        with self.db.tx() as conn:
            self._set_state(conn, action, "ACKNOWLEDGED")
        action["state"] = "ACKNOWLEDGED"
        if not self._check(job, action, client, body, deadline):
            raise jobs.Requeue(why="not visible yet")

    def _check(self, job, action, client, body, deadline, priority=CUSTOMER) -> bool | None:
        """GET and, if it proves the write, record VERIFIED. None: the GET itself failed."""
        try:
            shipment = client.get_shipment(action["awb"], priority=priority, deadline=deadline)
        except (TmsUnavailable, TmsRejected):
            return None
        proven, facts = verify(action["type"], body, shipment)
        if not proven:
            return False
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            self._set_state(conn, action, "VERIFIED", facts)
            if action["type"] == "opt_out":
                if case["state"] in cases.OPEN_STATES:
                    cases.transition(conn, case, "CLOSED", close_reason="opted_out")
            elif facts.get("overwritten"):
                self._needs_ops(conn, case, "booking_replaced")
            elif case["state"] in ("ACTION_PENDING", "NEEDS_OPS"):
                cases.transition(conn, case, "RESOLVED")
            if action["type"] in ("address", "prepaid"):
                add_event(conn, case["tenant_id"], case["id"], "no_attempt_booked",
                          {"after": action["type"]})
        return True

    # ---- state changes (all fenced by the action's lease_generation) ----

    def _set_state(self, conn, action, state, result: dict | None = None):
        changed = conn.execute(
            "UPDATE actions SET state=%s, result=%s WHERE id=%s AND lease_generation=%s",
            (state, Jsonb(result) if result else None, action["id"],
             action["lease_generation"])).rowcount
        if not changed:
            raise LeaseLost
        add_event(conn, action["tenant_id"], action["case_id"], "action_state",
                  {"action_id": str(action["id"]), "to": state,
                   **{k: v for k, v in (result or {}).items() if k != "payment_link"}})

    def _needs_ops(self, conn, case, why):
        if case["state"] in cases.OPEN_STATES and case["state"] != "NEEDS_OPS":
            cases.transition(conn, case, "NEEDS_OPS", note=why)

    def _cancel(self, action, reason, needs_ops=False):
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            self._set_state(conn, action, "FAILED", {"reason": reason})
            # A cancelled write must not leave the case waiting for a result.
            if needs_ops or case["state"] == "ACTION_PENDING":
                self._needs_ops(conn, case, reason)

    def _unknown(self, action, reason):
        with self.db.tx() as conn:
            case = cases.lock_case(conn, action["tenant_id"], action["case_id"])
            self._set_state(conn, action, "UNKNOWN", {"reason": reason})
            jobs.enqueue(conn, "reconcile_action", f"reconcile:{action['id']}",
                         delay=RECONCILE_DELAY_SECONDS, tenant_id=case["tenant_id"],
                         case_id=case["id"], action_id=action["id"])
            self._needs_ops(conn, case, "action_unknown")
