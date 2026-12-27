"""What is allowed. Trusts nothing the interpreter says."""

from datetime import date, time, timedelta

from . import clock

ALLOWED = {
    "CUSTOMER_NOT_REACHABLE": {"reattempt"},
    "FUTURE_DELIVERY_REQUESTED": {"reattempt"},
    "ADDRESS_ISSUE": {"address"},
    "CUSTOMER_REFUSED": {"reattempt", "rto"},
    "COD_NOT_READY": {"reattempt", "prepaid"},
}
CUTOFF = {"morning": time(12), "afternoon": time(17), "evening": time(21)}
DAYS_AHEAD = 3


def allowed(conn, case: dict) -> set[str]:
    actions = set(ALLOWED.get(case["reason_code"], set()))
    row = conn.execute(
        "SELECT allowed_actions FROM brand_config WHERE tenant_id=%s AND brand=%s",
        (case["tenant_id"], case["brand"]),
    ).fetchone()
    if row and row["allowed_actions"] is not None:
        actions &= set(row["allowed_actions"])
    return actions


def slot_ok(day: date, slot: str) -> bool:
    now = clock.now()
    today = now.date()
    if not today <= day <= today + timedelta(days=DAYS_AHEAD) or day.weekday() == 6:
        return False
    return day != today or now.time() < CUTOFF[slot]


def valid_days() -> list[date]:
    today = clock.now().date()
    return [
        d
        for d in (today + timedelta(days=i) for i in range(DAYS_AHEAD + 1))
        if d.weekday() != 6 and slot_ok(d, "evening")
    ]
