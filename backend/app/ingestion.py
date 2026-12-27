"""Turn open NDRs into cases: one per ndr_id, at most one open per AWB."""

import json
import logging
import math
from datetime import datetime

from psycopg.types.json import Jsonb

from . import cases
from .store import add_event, is_opted_out
from .tms.limiter import CUSTOMER, POLL

log = logging.getLogger("ingestion")
PER_PAGE = 50


def parse(item: dict) -> dict | None:
    """Only the fields the sandbox has been seen to return. None if something is missing."""
    try:
        customer, address = item["customer"], item["address"]
        language = customer.get("preferred_language")
        parsed = {
            "ndr_id": item["ndr_id"],
            "awb": item["awb"],
            "brand": item["brand"],
            "reason_code": item["reason_code"],
            "attempt_no": int(item["attempt_no"]),
            "attempted_at": datetime.fromisoformat(item["attempted_at"].replace("Z", "+00:00")),
            "language": language,
            "city": address["city"],
            "name": customer["name"],
            "phone": customer["phone"],
            "address": {k: address[k] for k in ("line1", "city", "pincode")},
        }
        if parsed["attempted_at"].tzinfo is None:
            return None
        if not all(parsed[k] for k in ("ndr_id", "awb", "brand", "reason_code", "phone")):
            return None
        return parsed
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


class Ingestor:
    def __init__(self, db, crypto, client_for):
        self.db, self.crypto, self.client_for = db, crypto, client_for

    def poll_all(self, tenant_id) -> int:
        """Every page of the open list. Restarts at page 1 each cycle."""
        client, page, created = self.client_for(tenant_id), 1, 0
        while page is not None:
            data = client.list_ndrs(page, PER_PAGE, priority=POLL)
            created += self.ingest(tenant_id, data["data"])
            page = data.get("next_page")
        return created

    def poll_recent(self, tenant_id) -> int:
        """After a webhook hint: page 1 (for the total) and the last page, where new ones land."""
        client = self.client_for(tenant_id)
        first = client.list_ndrs(1, PER_PAGE)
        created = self.ingest(tenant_id, first["data"])
        last = math.ceil(first["total"] / PER_PAGE)
        if last > 1:
            created += self.ingest(tenant_id, client.list_ndrs(last, PER_PAGE)["data"])
        return created

    def ingest_awb(self, tenant_id, awb: str, deadline=None) -> int:
        data = self.client_for(tenant_id).find_ndr(awb, priority=CUSTOMER, deadline=deadline)
        return self.ingest(tenant_id, [i for i in data["data"] if i.get("status") != "closed"])

    def ingest(self, tenant_id, items: list) -> int:
        parsed = [p for p in map(parse, items) if p]
        if len(parsed) != len(items):
            log.warning("skipped %d NDR items with missing fields", len(items) - len(parsed))
        if not parsed:
            return 0
        with self.db.tx() as conn:
            known = {
                r["ndr_id"]
                for r in conn.execute(
                    "SELECT ndr_id FROM cases WHERE tenant_id=%s AND ndr_id = ANY(%s)",
                    (tenant_id, [p["ndr_id"] for p in parsed]),
                )
            }
        # Oldest first, so a page holding two attempts for one AWB ends on the newer one.
        fresh = sorted(
            (p for p in parsed if p["ndr_id"] not in known),
            key=lambda p: (p["attempted_at"], p["attempt_no"]),
        )
        return sum(self._create(tenant_id, p) for p in fresh)

    def _create(self, tenant_id, p: dict) -> int:
        with self.db.tx() as conn:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"{tenant_id}:{p['awb']}",),
            )
            if conn.execute(
                "SELECT 1 FROM cases WHERE tenant_id=%s AND ndr_id=%s", (tenant_id, p["ndr_id"])
            ).fetchone():
                return 0
            latest = conn.execute(
                "SELECT attempted_at, attempt_no FROM cases WHERE tenant_id=%s AND awb=%s"
                " ORDER BY attempted_at DESC, attempt_no DESC LIMIT 1",
                (tenant_id, p["awb"]),
            ).fetchone()
            older = latest is not None and (p["attempted_at"], p["attempt_no"]) <= (
                latest["attempted_at"],
                latest["attempt_no"],
            )
            phone_hash = self.crypto.hash("phone", str(tenant_id), p["phone"])
            close_reason = (
                "superseded"
                if older
                else "opted_out"
                if is_opted_out(conn, tenant_id, phone_hash)
                else None
            )
            if not older:
                self._supersede(conn, tenant_id, p["awb"])
            enc = self.crypto.encrypt
            case_id = conn.execute(
                "INSERT INTO cases (tenant_id, ndr_id, awb, brand, reason_code, attempt_no,"
                " attempted_at, language, city, customer_name, phone, phone_hash, address,"
                " state, close_reason) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
                " RETURNING id",
                (
                    tenant_id,
                    p["ndr_id"],
                    p["awb"],
                    p["brand"],
                    p["reason_code"],
                    p["attempt_no"],
                    p["attempted_at"],
                    p["language"],
                    p["city"],
                    enc(p["name"]),
                    enc(p["phone"]),
                    phone_hash,
                    enc(json.dumps(p["address"])),
                    "CLOSED" if close_reason else "NEW",
                    close_reason,
                ),
            ).fetchone()["id"]
            add_event(
                conn,
                tenant_id,
                case_id,
                "ingested",
                {"ndr_id": p["ndr_id"], "close_reason": close_reason},
            )
        return 1

    def _supersede(self, conn, tenant_id, awb):
        old = conn.execute(
            "SELECT * FROM cases WHERE tenant_id=%s AND awb=%s AND state = ANY(%s) FOR UPDATE",
            (tenant_id, awb, list(cases.OPEN_STATES)),
        ).fetchone()
        if not old:
            return
        conn.execute(
            "UPDATE actions SET state='FAILED', result=%s WHERE case_id=%s"
            " AND state='PENDING' AND type<>'opt_out'",
            (Jsonb({"reason": "superseded"}), old["id"]),
        )
        cases.transition(conn, old, "CLOSED", close_reason="superseded")
