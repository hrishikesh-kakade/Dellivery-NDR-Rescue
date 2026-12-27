"""Case state machine. Every change bumps the version and leaves an event."""
from psycopg.types.json import Jsonb

from .store import add_event, is_opted_out, is_paused

OPEN_STATES = ("NEW", "AWAITING_CUSTOMER", "AWAITING_CONFIRMATION", "ACTION_PENDING",
               "NEEDS_OPS")
TRANSITIONS = {
    "NEW": {"AWAITING_CUSTOMER", "CLOSED", "NEEDS_OPS", "RESOLVED"},
    "AWAITING_CUSTOMER": {"AWAITING_CONFIRMATION", "NEEDS_OPS", "CLOSED", "RESOLVED"},
    "AWAITING_CONFIRMATION": {"ACTION_PENDING", "AWAITING_CUSTOMER", "NEEDS_OPS", "CLOSED",
                              "RESOLVED"},
    "ACTION_PENDING": {"RESOLVED", "NEEDS_OPS", "CLOSED"},
    "NEEDS_OPS": {"AWAITING_CUSTOMER", "RESOLVED", "CLOSED"},
    # Back again only for: delivery still to book after a payment switch, TEAM, or an operator.
    "RESOLVED": {"AWAITING_CUSTOMER", "NEEDS_OPS", "CLOSED"},
    "CLOSED": set(),
}


class NotAllowed(Exception):
    pass


# ACTION_PENDING is left out: a write is on its way.
RESOLVABLE = ("NEW", "AWAITING_CUSTOMER", "AWAITING_CONFIRMATION", "NEEDS_OPS")
AI_OFF = "AI is currently disabled. Enable AI in Controls before releasing this case."


def lock_case(conn, tenant_id, case_id) -> dict:
    case = conn.execute("SELECT * FROM cases WHERE id=%s AND tenant_id=%s FOR UPDATE",
                        (case_id, tenant_id)).fetchone()
    if not case:
        raise NotAllowed("no such case")
    return case


def transition(conn, case: dict, to: str, *, actor="system", close_reason=None, note=None):
    """`case` must have been locked with lock_case in this transaction."""
    if to not in TRANSITIONS[case["state"]]:
        raise NotAllowed(f"{case['state']} -> {to}")
    if (to == "CLOSED") != (close_reason is not None):
        raise NotAllowed("a close reason goes with CLOSED, and only with it")
    updated = conn.execute(
        "UPDATE cases SET state=%s, close_reason=%s, version=version+1,"
        " pending_proposal = CASE WHEN %s = 'AWAITING_CONFIRMATION'"
        " THEN pending_proposal END WHERE id=%s AND version=%s RETURNING *",
        (to, close_reason, to, case["id"], case["version"])).fetchone()
    if not updated:
        raise NotAllowed("case changed underneath us")
    add_event(conn, case["tenant_id"], case["id"], "case_state",
              {"from": case["state"], "to": to, "reason": close_reason or note}, actor)
    case.update(updated)
    return case


def propose(conn, case: dict, proposal_id: str, action_type: str, params: dict):
    """Store what the customer is being asked to confirm. Replaces any earlier proposal."""
    if case["state"] == "AWAITING_CUSTOMER":
        transition(conn, case, "AWAITING_CONFIRMATION")
    if case["state"] != "AWAITING_CONFIRMATION":
        raise NotAllowed(f"cannot propose in {case['state']}")
    proposal = {"id": proposal_id, "type": action_type, "params": params}
    conn.execute("UPDATE cases SET pending_proposal=%s, version=version+1 WHERE id=%s",
                 (Jsonb(proposal), case["id"]))
    case.update(pending_proposal=proposal, version=case["version"] + 1)
    # Parameters stay off the event: an address proposal is personal data.
    add_event(conn, case["tenant_id"], case["id"], "proposed",
              {"proposal_id": proposal_id, "type": action_type})


def release_to_ai(db, tenant_id, case_id, operator: str):
    """Operator hands a NEEDS_OPS case back. Refused while a write is unresolved."""
    with db.tx() as conn:
        case = lock_case(conn, tenant_id, case_id)
        if case["state"] != "NEEDS_OPS":
            raise NotAllowed("only a NEEDS_OPS case can be released")
        if is_paused(conn, tenant_id, case["brand"]):
            raise NotAllowed(AI_OFF)
        if conn.execute("SELECT 1 FROM actions WHERE case_id=%s AND state IN"
                        " ('PENDING','IN_FLIGHT','ACKNOWLEDGED','UNKNOWN')",
                        (case_id,)).fetchone():
            raise NotAllowed("an action is still unresolved")
        if is_opted_out(conn, tenant_id, case["phone_hash"]):
            raise NotAllowed("customer has opted out")
        conn.execute("UPDATE cases SET control_mode='ai' WHERE id=%s", (case_id,))
        transition(conn, case, "AWAITING_CUSTOMER", actor=f"operator:{operator}")


def check_resolvable(conn, case: dict):
    if case["state"] not in RESOLVABLE:
        raise NotAllowed(f"a case in {case['state']} cannot be resolved by an operator")
    if is_opted_out(conn, case["tenant_id"], case["phone_hash"]):
        raise NotAllowed("this phone number has opted out; the case cannot be resolved")
    if conn.execute("SELECT 1 FROM actions WHERE case_id=%s AND state IN"
                    " ('PENDING','IN_FLIGHT','ACKNOWLEDGED','UNKNOWN')",
                    (case["id"],)).fetchone():
        raise NotAllowed("a TMS write is still pending or unproven: re-check it first")


def resolve_by_operator(db, tenant_id, case_id, operator: str, note_code: str,
                        verification: dict):
    """`verification` is what the app itself read from the TMS. Nothing is written there."""
    if not operator or not note_code or not verification:
        raise NotAllowed("operator, a note and a TMS verification are required")
    with db.tx() as conn:
        case = lock_case(conn, tenant_id, case_id)
        check_resolvable(conn, case)
        add_event(conn, tenant_id, case_id, "tms_verification", verification,
                  f"operator:{operator}")
        transition(conn, case, "RESOLVED", actor=f"operator:{operator}", note=note_code)


def change_resolved(db, tenant_id, case_id, operator: str, to: str, note_code: str):
    """Operator reopens (NEEDS_OPS, held by the operator) or closes a resolved case. The writes
    already verified stay on record; nothing is sent to the TMS."""
    if to not in ("NEEDS_OPS", "CLOSED"):
        raise NotAllowed("a resolved case can only be reopened or closed")
    if not operator or not note_code:
        raise NotAllowed("operator and a note are required")
    with db.tx() as conn:
        case = lock_case(conn, tenant_id, case_id)
        if case["state"] != "RESOLVED":
            raise NotAllowed("only a RESOLVED case can be changed here")
        if to == "NEEDS_OPS":
            if conn.execute("SELECT 1 FROM cases WHERE tenant_id=%s AND awb=%s AND id<>%s AND"
                            " (attempted_at > %s OR state NOT IN ('CLOSED','RESOLVED'))",
                            (tenant_id, case["awb"], case_id, case["attempted_at"])).fetchone():
                raise NotAllowed("a newer case exists for this shipment; work on that one")
            conn.execute("UPDATE cases SET control_mode='human' WHERE id=%s", (case_id,))
        transition(conn, case, to, actor=f"operator:{operator}", note=note_code,
                   close_reason="ops_closed" if to == "CLOSED" else None)
