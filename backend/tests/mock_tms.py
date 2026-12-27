"""In-process stand-in for the TMS, built from the recorded sandbox responses.

See docs/sandbox-findings.md. ASSUMPTION (not observed): 4xx/5xx answers are not cached
under the idempotency key.
"""

import json
import re
from datetime import date, timedelta

import httpx

SERVICEABLE = {"560038": (True, True), "41102": (False, False), "999999": (True, False)}


class MockTms:
    def __init__(self, today: date | None = None):
        self.today = today or date.today()
        self.shipments, self.ndrs, self.keys = {}, [], {}
        self.faults = []  # (method, path regex, kind), each used once
        self.calls = []  # (method, path)
        self.writes = []  # (awb, action, key) that changed something
        self.webhooks = []
        self.bodies = []  # (awb, action, body) for each write that changed something

    def add(
        self,
        awb="AWB1",
        ndr_id=None,
        attempted_at="2026-12-22T10:00:00+05:30",
        attempt_no=1,
        phone="9876500001",
        payment_mode="COD",
        status="NDR",
    ):
        item = {
            "ndr_id": ndr_id or f"NDR-{awb}",
            "awb": awb,
            "brand": "Wakefit",
            "reason_code": "CUSTOMER_NOT_REACHABLE",
            "courier_remark": "not reachable",
            "attempt_no": attempt_no,
            "attempted_at": attempted_at,
            "payment_mode": payment_mode,
            "cod_amount": 399,
            "customer": {"name": "Test Person", "phone": phone, "preferred_language": None},
            "address": {"line1": "1 Test Street", "city": "Bengaluru", "pincode": "560038"},
            "items": [],
        }
        self.ndrs.append(item)
        self.shipments.setdefault(
            awb,
            {
                "awb": awb,
                "brand": "Wakefit",
                "status": status,
                "payment_mode": payment_mode,
                "cod_amount": 399,
                "address": dict(item["address"]),
                "next_attempt": None,
                "opted_out": False,
                "timeline": [
                    {
                        "at": attempted_at,
                        "event": "DELIVERY_FAILED",
                        "detail": "CUSTOMER_NOT_REACHABLE",
                    }
                ],
            },
        )
        return item

    def fail(self, method: str, path: str, *kinds: str):
        """kinds: 500, 429, 401, timeout (nothing applied), lost, lost500 (applied, answer lost)."""
        self.faults += [(method, path, kind) for kind in kinds]

    def posts(self, action: str | None = None):
        return [p for m, p in self.calls if m == "POST" and (action is None or p.endswith(action))]

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        self.calls.append((method, path))
        if not request.headers.get("authorization", "").startswith("Bearer "):
            return _error(401, "UNAUTHORIZED")
        for i, (m, pattern, kind) in enumerate(self.faults):
            if m == method and re.search(pattern, path):
                del self.faults[i]
                if kind == "500":
                    return _error(500, "INTERNAL")
                if kind == "401":
                    return _error(401, "UNAUTHORIZED")
                if kind == "429":
                    return httpx.Response(429, headers={"Retry-After": "0"}, json={})
                if kind == "timeout":
                    raise httpx.ReadTimeout("injected", request=request)
                self._route(request, method, path)  # applied, then the answer is lost
                if kind == "lost500":
                    return _error(500, "INTERNAL")
                raise httpx.ReadTimeout("injected", request=request)
        return self._route(request, method, path)

    def _route(self, request, method, path):
        body = json.loads(request.content) if request.content else {}
        if method == "GET" and path == "/v1/ndr":
            return self._list(request.url.params)
        if method == "GET" and path.startswith("/v1/shipments/"):
            shipment = self.shipments.get(path.rsplit("/", 1)[1])
            return httpx.Response(200, json=shipment) if shipment else _error(404, "NOT_FOUND")
        if method == "GET" and path.startswith("/v1/pincodes/"):
            pin = path.rsplit("/", 1)[1]
            valid, serviceable = SERVICEABLE.get(pin, (True, True))
            return httpx.Response(
                200, json={"pincode": pin, "valid": valid, "serviceable": serviceable}
            )
        if method == "POST" and path == "/v1/sandbox/ndr":
            n = len(self.ndrs) + 1
            return httpx.Response(201, json=self.add(f"NEW{n}", phone=f"90000{n:05d}"))
        if method == "POST" and path == "/v1/webhooks":
            self.webhooks.append(body.get("url"))
            return httpx.Response(200, json={})
        match = re.fullmatch(r"/v1/shipments/([^/]+)/(\S+)", path)
        if method != "POST" or not match:
            return _error(404, "NOT_FOUND")
        awb, action = match.groups()
        key = request.headers.get("idempotency-key")
        if (awb, action, key) in self.keys:  # replay; a changed body is silently ignored
            return httpx.Response(200, json=self.keys[(awb, action, key)])
        shipment = self.shipments.get(awb)
        if not shipment:
            return _error(404, "NOT_FOUND")
        if error := self._apply(shipment, action, body):
            return error
        self.writes.append((awb, action, key))
        self.bodies.append((awb, action, body))
        answer = {
            k: shipment.get(k)
            for k in (
                "awb",
                "status",
                "next_attempt",
                "address",
                "payment_mode",
                "payment_link",
                "opted_out",
            )
        }
        answer = json.loads(json.dumps(answer))
        self.keys[(awb, action, key)] = answer
        return httpx.Response(200, json=answer)

    def _apply(self, shipment, action, body):
        def note(event, detail):
            shipment["timeline"].append(
                {"at": "2026-12-23T10:00:00+05:30", "event": event, "detail": detail}
            )

        if action == "reattempt":
            last = self.today + timedelta(days=3)
            if not self.today.isoformat() <= body.get("date", "") <= last.isoformat():
                return _error(422, "BAD_DATE")
            shipment["status"] = "REATTEMPT_SCHEDULED"
            shipment["next_attempt"] = {"date": body["date"], "slot": body["slot"]}
            note("REATTEMPT_SCHEDULED", f"{body['date']} {body['slot']}: {body.get('note', '')}")
        elif action == "address":
            pin = body.get("pincode", "")
            if not re.fullmatch(r"\d{6}", pin):
                return _error(422, "BAD_PINCODE")
            if not all(SERVICEABLE.get(pin, (True, True))):
                return _error(422, "NOT_SERVICEABLE")
            shipment["address"] = dict(body)
            note("ADDRESS_UPDATED", " ".join(str(v) for v in body.values()))
        elif action == "payment-mode":
            if body.get("mode") != "prepaid":
                return _error(422, "BAD_MODE")
            shipment["payment_mode"] = "PREPAID_PENDING"
            shipment["payment_link"] = f"https://pay.dellivery.example/{shipment['awb']}"
            note("PAYMENT_LINK_SENT", shipment["payment_link"])
        elif action == "rto":
            shipment["status"] = "RTO_CONFIRMED"
            note("RTO_CONFIRMED", body.get("reason", ""))
        elif action == "opt-out":
            shipment["opted_out"] = True
            note("CUSTOMER_OPTED_OUT", "")
        else:
            return _error(404, "NOT_FOUND")
        return None

    def _list(self, params):
        if awb := params.get("awb"):
            data = [{**i, "status": "open"} for i in self.ndrs if i["awb"] == awb]
            return httpx.Response(
                200,
                json={
                    "data": data,
                    "page": 1,
                    "per_page": 50,
                    "total": len(data),
                    "next_page": None,
                },
            )
        page, per_page = int(params.get("page", 1)), int(params.get("per_page", 50))
        chunk = self.ndrs[(page - 1) * per_page : page * per_page]
        more = page * per_page < len(self.ndrs)
        return httpx.Response(
            200,
            json={
                "data": chunk,
                "page": page,
                "per_page": per_page,
                "total": len(self.ndrs),
                "next_page": page + 1 if more else None,
            },
        )


def _error(status, code):
    return httpx.Response(status, json={"error": {"code": code, "message": "x"}})
