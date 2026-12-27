"""Run ONE real reattempt through the Phase 2 pipeline against the sandbox.

Creates its own test NDR and writes only to that shipment. Needs DATABASE_URL (migrated),
APP_SECRET, ENCRYPTION_KEY and DEMO_TMS_API_KEY; use the same values as the deployed app.
Prints no keys or personal data.
"""

import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app import cases, store
from app.actions import confirm
from app.config import Settings
from app.runtime import Services

IST = timezone(timedelta(hours=5, minutes=30))


def run(s: Services) -> bool:
    key = s.settings.demo_tms_api_key
    tenant = store.ensure_tenant(s.db, s.crypto, key)
    made = s.http.post(
        s.settings.tms_base_url + "/v1/sandbox/ndr",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "language": "en",
            "customer_name": "Phase Two Check",
        },
    )
    print("create test NDR:", made.status_code)
    made.raise_for_status()
    awb = made.json()["awb"]
    s.ingestor.ingest_awb(tenant, awb)
    day = datetime.now(IST).date() + timedelta(days=1)
    if day.weekday() == 6:
        day += timedelta(days=1)
    proposal = str(uuid.uuid4())
    with s.db.tx() as conn:
        row = conn.execute(
            "SELECT id FROM cases WHERE tenant_id=%s AND awb=%s", (tenant, awb)
        ).fetchone()
        case = cases.lock_case(conn, tenant, row["id"])
        cases.transition(conn, case, "AWAITING_CUSTOMER", actor="live_check")
        cases.propose(
            conn,
            case,
            proposal,
            "reattempt",
            {"date": day.isoformat(), "slot": "evening"},
        )
    action = confirm(s.db, s.crypto, tenant, case["id"], proposal)
    again = confirm(s.db, s.crypto, tenant, case["id"], proposal)
    print("second yes returns the same action:", action["id"] == again["id"])

    state = "PENDING"
    for _ in range(30):
        s.worker.run_once()
        with s.db.tx() as conn:
            state = conn.execute(
                "SELECT state FROM actions WHERE id=%s", (action["id"],)
            ).fetchone()["state"]
        if state in ("VERIFIED", "FAILED", "UNKNOWN"):
            break
        time.sleep(3)
    shipment = s.client_for(tenant).get_shipment(awb)
    booked = [e for e in shipment["timeline"] if e["event"] == "REATTEMPT_SCHEDULED"]
    with s.db.tx() as conn:
        case_state = conn.execute(
            "SELECT state FROM cases WHERE id=%s", (case["id"],)
        ).fetchone()["state"]
    print(
        f"awb {awb}: action {state}, case {case_state}, timeline bookings {len(booked)}"
    )
    return state == "VERIFIED" and case_state == "RESOLVED" and len(booked) == 1


if __name__ == "__main__":
    settings = Settings()
    if not all(
        (
            settings.database_url,
            settings.app_secret,
            settings.encryption_key,
            settings.demo_tms_api_key,
        )
    ):
        sys.exit(
            "Set DATABASE_URL, APP_SECRET, ENCRYPTION_KEY and DEMO_TMS_API_KEY first."
        )
    services = Services(settings)
    try:
        ok = run(services)
    finally:
        services.db.close()
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
