"""The orchestrator. One path for web chat and eval hooks.

Order for each inbound message: store, STOP, human control, abuse, interpret, playbook,
policy, execute, reply. No database transaction is open during a TMS or LLM call.
"""
import json
import logging
import threading
import time
import uuid
from collections import defaultdict
from datetime import date, timedelta

from . import actions, cases, clock, jobs, nlu, policy
from .reviews import NEEDS_REVIEW, OPEN_REVIEW
from .store import add_event, is_opted_out, is_paused, record_opt_out
from .templates import LANGS, OPENING, render, show_date
from .tms.client import TmsRejected, TmsUnavailable
from .tms.limiter import CUSTOMER, POLL

log = logging.getLogger("agent")
TURN_BUDGET = 22
TALKING = ("AWAITING_CUSTOMER", "AWAITING_CONFIRMATION")


class Agent:
    def __init__(self, db, crypto, client_for, worker, interpreter, reminder_minutes: int = 60):
        self.db, self.crypto, self.client_for = db, crypto, client_for
        self.worker, self.llm = worker, interpreter
        self.reminder_seconds = reminder_minutes * 60
        self._locks = defaultdict(threading.Lock)
        self.active: dict[str, float] = {}  # case id -> when this process began handling a turn
        self._trace = threading.local()

    # ---- helpers ----

    def case(self, case_id) -> dict:
        with self.db.tx() as conn:
            return conn.execute("SELECT * FROM cases WHERE id=%s", (case_id,)).fetchone()

    def lang(self, case) -> str:
        if case["language"] in LANGS:
            return case["language"]
        return "en"

    def draft(self, case) -> dict:
        return json.loads(self.crypto.decrypt(case["draft"])) if case["draft"] else {}

    def _save_draft(self, case, draft: dict):
        token = self.crypto.encrypt(json.dumps(draft))
        with self.db.tx() as conn:
            conn.execute("UPDATE cases SET draft=%s WHERE id=%s", (token, case["id"]))
        case["draft"] = token

    def post(self, case, text: str, *, author="agent", dedupe: str | None = None,
             always: bool = False, manual: bool = False) -> str | None:
        """Lock the case, recheck that we may still speak, then insert."""
        with self.db.tx() as conn:
            current = cases.lock_case(conn, case["tenant_id"], case["id"])
            opted_out = is_opted_out(conn, current["tenant_id"], current["phone_hash"])
            if author == "human" and opted_out:
                return None
            if author == "agent" and not always:
                # AI off stops what the agent starts by itself, not rule replies to the customer.
                silenced = not manual and (
                    current["control_mode"] != "ai"
                    or (not getattr(self._trace, "replying", False)
                        and is_paused(conn, current["tenant_id"], current["brand"])))
                if opted_out or silenced:
                    return None
            conn.execute(
                "INSERT INTO messages (case_id, direction, author, text, dedupe_key, sent_at)"
                " VALUES (%s,'out',%s,%s,%s, now()) ON CONFLICT (dedupe_key) DO NOTHING",
                (case["id"], author, self.crypto.encrypt(text), dedupe or str(uuid.uuid4())))
        return text

    def say(self, case, key: str, **values) -> list[str]:
        sent = self.post(case, render(key, self.lang(case), **values))
        return [sent] if sent else []

    def _move(self, case, to: str, **kwargs):
        with self.db.tx() as conn:
            locked = cases.lock_case(conn, case["tenant_id"], case["id"])
            if to in cases.TRANSITIONS[locked["state"]]:
                cases.transition(conn, locked, to, **kwargs)
            case.update(locked)

    def _handoff(self, case, why: str, key: str = "handoff") -> list[str]:
        self._move(case, "NEEDS_OPS", note=why)
        return self.say(case, key)

    def _paused(self, case) -> bool:
        with self.db.tx() as conn:
            return is_paused(conn, case["tenant_id"], case["brand"])

    # ---- outreach and reminders ----

    def opening_text(self, case) -> str:
        name = self.crypto.decrypt(case["customer_name"]).split()[0]
        key = OPENING.get(case["reason_code"], "open_time")
        text = render(key, self.lang(case), name=name, brand=case["brand"])
        if case["language"] not in LANGS:  # unknown language: add a Hindi line
            text += "\n" + render(key, "hi", name=name, brand=case["brand"])
        return text

    def open(self, case, *, manual: bool = False) -> list[str]:
        """Post the opening once and start the reminder clock."""
        text = self.post(case, self.opening_text(case), dedupe=f"open:{case['id']}",
                         manual=manual)
        if not text:
            return []
        if case["state"] == "NEW":
            self._move(case, "AWAITING_CUSTOMER")
        with self.db.tx() as conn:
            jobs.enqueue(conn, "reminder", f"reminder:{case['id']}", delay=self.reminder_seconds,
                         tenant_id=case["tenant_id"], case_id=case["id"])
        self.worker.wake.set()
        return [text]

    def queue_outreach(self, tenant_id, limit: int) -> int:
        """Demo limit: at most `limit` cases are ever contacted from the backlog."""
        with self.db.tx() as conn:
            used = conn.execute("SELECT count(*) AS n FROM jobs WHERE type='outreach'"
                                " AND tenant_id=%s", (tenant_id,)).fetchone()["n"]
            rows = conn.execute(
                "SELECT id FROM cases c WHERE tenant_id=%s AND state='NEW' AND NOT EXISTS"
                " (SELECT 1 FROM jobs j WHERE j.dedupe_key = 'outreach:' || c.id::text)"
                " ORDER BY attempted_at DESC LIMIT %s", (tenant_id, max(limit - used, 0))
            ).fetchall()
            for row in rows:
                jobs.enqueue(conn, "outreach", f"outreach:{row['id']}", tenant_id=tenant_id,
                             case_id=row["id"])
        if rows:
            self.worker.wake.set()
        return len(rows)

    def outreach_job(self, job):
        case = self.case(job["case_id"])
        if case["state"] != "NEW":
            return
        with self.db.tx() as conn:
            if is_paused(conn, case["tenant_id"], case["brand"]):
                raise jobs.Requeue(300, free=True, why="paused")
        try:
            shipment = self.client_for(case["tenant_id"]).get_shipment(case["awb"], priority=POLL)
        except TmsUnavailable:
            raise jobs.Requeue(why="shipment unavailable") from None
        if shipment.get("opted_out"):
            with self.db.tx() as conn:
                record_opt_out(conn, case["tenant_id"], case["phone_hash"])
            return self._move(case, "CLOSED", close_reason="opted_out")
        if shipment.get("status") != "NDR" or shipment.get("next_attempt"):
            return self._move(case, "CLOSED", close_reason="shipment_closed")
        self.open(case)

    def reminder_job(self, job):
        case = self.case(job["case_id"])
        if case["state"] not in TALKING or case["control_mode"] != "ai":
            return
        with self.db.tx() as conn:
            replied = conn.execute("SELECT 1 FROM messages WHERE case_id=%s AND direction='in'",
                                   (case["id"],)).fetchone()
        if replied:
            return
        if case["reminder_count"] == 0:
            if not self.post(case, render("reminder", self.lang(case)),
                             dedupe=f"reminder:{case['id']}"):
                return
            with self.db.tx() as conn:
                conn.execute("UPDATE cases SET reminder_count=1 WHERE id=%s", (case["id"],))
                jobs.enqueue(conn, "reminder", f"handoff:{case['id']}",
                             delay=self.reminder_seconds, tenant_id=case["tenant_id"],
                             case_id=case["id"])
        else:  # still silent after the one reminder: a person takes it. Never an RTO.
            self._move(case, "NEEDS_OPS", note="no_reply")

    # ---- a new eval or chat conversation on a case ----

    def restart(self, case) -> list[str]:
        with self.db.tx() as conn:
            if is_opted_out(conn, case["tenant_id"], case["phone_hash"]):
                return []  # STOP means nothing more, on any channel
        if case["state"] == "AWAITING_CONFIRMATION":
            self._move(case, "AWAITING_CUSTOMER")
        self._save_draft(case, {})
        if case["state"] in ("NEW", "AWAITING_CUSTOMER"):
            if case["state"] == "NEW":
                self._move(case, "AWAITING_CUSTOMER")
            text = self.opening_text(case)
            self.post(case, text, dedupe=f"open:{case['id']}", manual=True)
            return [text]
        return [render("handoff", self.lang(case))]

    # ---- inbound ----

    def handle(self, case_id, text: str, message_id: str | None = None) -> list[str]:
        with self._locks[str(case_id)]:
            self.active[str(case_id)] = time.time()
            try:
                case = self.case(case_id)
                before = case["state"]
                self._trace.data = {"llm": "not_needed"}
                self._trace.replying = True
                replies = self._handle(case, (text or "").strip()[:1000], message_id)
                self._record_turn(case, before, replies)
                return replies
            finally:
                self._trace.replying = False
                self.active.pop(str(case_id), None)

    def _note(self, **facts):
        data = getattr(self._trace, "data", None)
        if data is not None:
            data.update(facts)

    def _record_turn(self, case, before: str, replies: list[str]):
        """What was understood and decided. No message text, names, phones or addresses."""
        with self.db.tx() as conn:
            now = conn.execute("SELECT state, control_mode FROM cases WHERE id=%s",
                               (case["id"],)).fetchone()
            data = {"from": before, "to": now["state"], "handler": now["control_mode"],
                    "replied": bool(replies), **self._trace.data}
            add_event(conn, case["tenant_id"], case["id"], "turn", data)
        log.info("case %s turn %s", case["id"], json.dumps(data))

    def _handle(self, case, text: str, message_id) -> list[str]:
        with self.db.tx() as conn:
            stored = conn.execute(
                "INSERT INTO messages (case_id, direction, author, text, dedupe_key, sent_at)"
                " VALUES (%s,'in','customer',%s,%s, now()) ON CONFLICT (dedupe_key) DO NOTHING",
                (case["id"], self.crypto.encrypt(text),
                 f"in:{case['id']}:{message_id or uuid.uuid4()}")).rowcount
            opted_out = is_opted_out(conn, case["tenant_id"], case["phone_hash"])
        if not stored or opted_out or not text:
            return []
        if (spoken := nlu.language(text)) and spoken != case["language"]:
            with self.db.tx() as conn:
                conn.execute("UPDATE cases SET language=%s WHERE id=%s", (spoken, case["id"]))
            case["language"] = spoken
        abusive = nlu.is_abuse(text)
        if nlu.is_stop(text) or (not abusive and nlu.is_stop_paraphrase(text)):
            return self._opt_out(case)
        if case["control_mode"] != "ai":
            return []
        if nlu.wants_team(text) and case["state"] != "CLOSED":
            return self._escalate(case)  # recorded even while the AI is paused
        if self._needs_review(case):
            return []  # a person has been asked for: the AI stays out
        if (nlu.wants_help(text) and case["state"] != "CLOSED"
                and not (nlu.day(text, clock.now().date()) or nlu.slot(text))):
            sent = self.post(case, render("team_hint", self.lang(case)), always=True)
            return [sent] if sent else []
        if (nlu.wants_cod(text) and case["state"] != "CLOSED" and not nlu.claims_paid(text)
                and "prepaid" in self._verified(case)):
            return self._reverse_payment(case)
        if case["state"] == "NEW":
            self._move(case, "AWAITING_CUSTOMER")
        return self._converse(case, text, abusive)

    def _escalate(self, case) -> list[str]:
        """The customer sent TEAM. Keep what was collected; claim nobody is connected."""
        if self._needs_review(case):
            sent = self.post(case, render("with_team", self.lang(case)), always=True)
            return [sent] if sent else []
        waiting = case["pending_proposal"] or {}
        if waiting.get("type") == "reattempt":
            self._save_draft(case, {**self.draft(case), "day": waiting["params"]["date"],
                                    "slot": waiting["params"]["slot"]})
        replaced = case["state"] == "RESOLVED" and self._superseded(case)
        if not replaced:
            self._move(case, "NEEDS_OPS", note="customer_sent_team")
        with self.db.tx() as conn:
            add_event(conn, case["tenant_id"], case["id"], "escalated",
                      {"reason": "customer sent TEAM", "trigger": "TEAM"})
        if replaced:  # this case cannot reopen, so the request is queued for review instead
            self._ask_review(case, "team")
        self._note(escalated=True)
        sent = self.post(case, render("escalated", self.lang(case)), always=True)
        return [sent] if sent else []

    def _needs_review(self, case) -> bool:
        """TEAM sent since the case last reached the operators."""
        with self.db.tx() as conn:
            return conn.execute(
                "SELECT 1 FROM cases c WHERE c.id=%s AND " + NEEDS_REVIEW,
                (case["id"],)).fetchone() is not None

    def _ask_review(self, case, kind: str):
        """Queue something for an operator without changing the case state or any booking."""
        with self.db.tx() as conn:
            waiting = conn.execute(
                "SELECT 1 FROM cases c WHERE c.id=%s AND " + OPEN_REVIEW,
                (case["id"],)).fetchone()
            if not waiting:
                add_event(conn, case["tenant_id"], case["id"], "change_request", {"kind": kind})

    def _reverse_payment(self, case) -> list[str]:
        """Back to cash after a switch: never written by the AI."""
        self._ask_review(case, "payment_to_cod")
        return self.say(case, "change_ops")

    def _superseded(self, case) -> bool:
        with self.db.tx() as conn:
            return conn.execute(
                "SELECT 1 FROM cases WHERE tenant_id=%s AND awb=%s AND id<>%s AND"
                " (attempted_at > %s OR state NOT IN ('CLOSED','RESOLVED'))",
                (case["tenant_id"], case["awb"], case["id"], case["attempted_at"])
            ).fetchone() is not None

    def _verified(self, case) -> dict:
        """Action type -> state for this case's writes, newest last."""
        with self.db.tx() as conn:
            rows = conn.execute("SELECT type, state FROM actions WHERE case_id=%s AND"
                                " type<>'opt_out' ORDER BY created_at", (case["id"],)).fetchall()
        return {r["type"]: r["state"] for r in rows if r["state"] != "FAILED"}

    def _delivery_open(self, case) -> bool:
        """Paying online was verified, but no delivery or return has been booked."""
        done = self._verified(case)
        if done.get("prepaid") != "VERIFIED" or "reattempt" in done or "rto" in done:
            return False
        with self.db.tx() as conn:
            allowed = policy.allowed(conn, case)
        return "reattempt" in allowed and not self._superseded(case)

    def _nudge(self, case, draft) -> list[str]:
        """'Hello?' gets an answer and the question that is still open."""
        lang, waiting = self.lang(case), case["pending_proposal"] or {}
        parts = [render("here", lang)]
        if case["state"] == "AWAITING_CONFIRMATION" and waiting:
            params = waiting["params"]
            if "enc" in params:
                params = json.loads(self.crypto.decrypt(params["enc"]))
            shown = {}
            if waiting["type"] == "reattempt":
                shown = {"date": show_date(_iso(params["date"])), "slot": params["slot"]}
            elif waiting["type"] == "address":
                shown = {k: params[k] for k in ("line1", "landmark", "pincode")}
            parts.append(render(f"confirm_{waiting['type']}", lang, **shown))
        elif case["reason_code"] == "ADDRESS_ISSUE":
            return self._ask_address(case, dict(draft.get("address") or {}), render("here", lang))
        else:
            days = ", ".join(show_date(d) for d in policy.valid_days())
            day = _iso(draft.get("day"))
            if day in policy.valid_days():
                parts.append(render("ask_time", lang, date=show_date(day)))
            elif draft.get("slot"):
                parts.append(render("ask_day", lang, slot=draft["slot"], days=days))
            else:
                parts.append(render("ask_date", lang, days=days))
        sent = self.post(case, " ".join(parts))
        return [sent] if sent else []

    def _after_resolved(self, case, text, asks_delivery: bool) -> list[str] | None:
        """None means: the delivery is still to book, so carry on with the conversation."""
        done, open_ = self._verified(case), self._delivery_open(case)
        if nlu.claims_paid(text):
            return self.say(case, "payment_unverified")
        if nlu.is_yes(text):
            return self._report(case, repeat=True)
        if nlu.wants_prepaid(text) and done.get("prepaid") == "VERIFIED":
            return self.say(case, "prepaid_already")
        if not asks_delivery and open_ and not (nlu.is_greeting(text) or nlu.is_thanks(text)):
            read = self._ask_model(case, text)
            asks_delivery = bool(read and read["intent"] == "reattempt")
        if asks_delivery and open_:
            self._move(case, "AWAITING_CUSTOMER", note="delivery_followup")
            return None
        if asks_delivery or nlu.wants_return(text) or nlu.wants_prepaid(text):
            self._ask_review(case, "change_after_resolution")
            return self.say(case, "change_ops")
        if nlu.is_thanks(text):
            return []
        lang = self.lang(case)
        if open_:
            reply = f"{render('here', lang)} {render('ask_delivery', lang)}"
        else:
            reply = render("resolved_here", lang)
        sent = self.post(case, reply)
        return [sent] if sent else []

    def _opt_out(self, case) -> list[str]:
        action = actions.request_opt_out(self.db, self.crypto, case["tenant_id"], case["id"])
        ack = self.post(case, render("opt_out", self.lang(case)), dedupe=f"optout:{case['id']}",
                        always=True)
        self.worker.settle(action["id"], TURN_BUDGET)
        return [ack] if ack else []

    def _converse(self, case, text, abusive) -> list[str]:
        state, draft = case["state"], self.draft(case)
        today = clock.now().date()
        # Drop rejected days first ("kal nahi, parso"), then days they are away.
        positive, rejected = nlu.drop_negated(text)
        usable = nlu.available_part(positive)
        day, slot = nlu.day(usable, today), nlu.slot(usable)
        if nlu.after_work(text) and not slot:
            slot = "evening"
        beyond = nlu.beyond_window(usable)
        if beyond:
            day = None
        found = nlu.address(text) if case["reason_code"] == "ADDRESS_ISSUE" else {}
        self._note(day=day.isoformat() if day else None, slot=slot, rejected=rejected,
                   tentative=nlu.is_tentative(text), beyond_window=beyond)
        if abusive and not (found or (day and slot)):
            self._move(case, "CLOSED", close_reason="abuse")
            sent = self.post(case, render("abuse", self.lang(case)))
            return [sent] if sent else []
        if (nlu.asks_status(text) and state != "CLOSED"
                and not (day or slot or found or beyond or rejected)):
            return self._status(case)
        if state == "ACTION_PENDING":
            return self.say(case, "checking")
        if state == "RESOLVED":
            asks = bool(day or slot or beyond or rejected or nlu.wants_delivery(text))
            if (replies := self._after_resolved(case, text, asks)) is not None:
                return replies
            state = case["state"]
        if state == "NEEDS_OPS":
            if self._paused(case):
                return self._collect_for_ops(case, text, draft, day, slot)
            return self.say(case, "with_team")
        if state == "CLOSED":
            return []
        if nlu.is_greeting(text):
            return self._nudge(case, draft)
        if nlu.claims_paid(text):
            return self.say(case, "payment_unverified")
        waiting = case["pending_proposal"] or {}
        if state == "AWAITING_CONFIRMATION" and waiting.get("type") == "reattempt":
            # "make it morning" keeps the day already proposed, and the other way round.
            draft = {**draft, "day": waiting["params"]["date"], "slot": waiting["params"]["slot"]}
        if nlu.says_unavailable(text) and not day:
            draft = {**draft, "day": None}
        if rejected:  # forget whatever they just turned down
            gone = text if not day else text.replace(usable, "")
            if not day and (nlu.day(gone, today) or nlu.day(text, today)):
                draft = {**draft, "day": None}
            if not slot and nlu.slot(text):
                draft = {**draft, "slot": None}
        if nlu.wants_promise(text):
            return self.say(case, "no_promise")
        if state == "AWAITING_CONFIRMATION":
            if nlu.is_yes(text):
                return self._confirm(case)
            if nlu.is_no(text):
                self._move(case, "AWAITING_CUSTOMER")
                self._save_draft(case, {})
                return self.say(case, "cancelled")
        if nlu.is_offtopic(text):
            return self._unclear(case, draft)
        if nlu.is_question(text) and not (day or slot or found or beyond):
            return self.say(case, "explain")
        with self.db.tx() as conn:
            allowed = policy.allowed(conn, case)
        if not allowed:
            return self._handoff(case, "brand_config")
        if "address" in allowed:
            return self._address(case, text, found, draft)
        if nlu.wants_address_change(text):
            return self._handoff(case, "address_change", "address_team")
        if nlu.wants_prepaid(text):
            if self._verified(case).get("prepaid") == "VERIFIED":
                return self.say(case, "prepaid_already")
            if "prepaid" in allowed:
                return self._propose(case, "prepaid", {}, "confirm_prepaid")
            return self._handoff(case, "prepaid_not_allowed")
        if nlu.wants_return(positive):
            if "rto" in allowed:
                return self._propose(case, "rto", {"reason": "customer asked"}, "confirm_rto")
            return self._handoff(case, "return_requested")

        tentative = nlu.is_tentative(text)
        read = None
        # The rules settle a full day and time. Anything less is worth a second reading.
        partial = bool(day) != bool(slot) and len(nlu.norm(text).split()) > 4
        if not beyond and ((not (day or slot) and not rejected) or partial):
            read = self._ask_model(case, text, draft)
        if read and not (day or slot):
            intent = read["intent"]
            if intent == "opt_out" and not abusive:
                return self._opt_out(case)
            if state == "AWAITING_CONFIRMATION":
                if intent == "confirm" and not nlu.blocks_consent(text) and not read["tentative"]:
                    return self._confirm(case)
                if intent == "deny":
                    self._move(case, "AWAITING_CUSTOMER")
                    self._save_draft(case, {})
                    return self.say(case, "cancelled")
            if intent == "promise":
                return self.say(case, "no_promise")
            if intent == "question":
                return self.say(case, "explain")
            if intent == "human":
                return self.say(case, "team_hint")
            if intent == "change_address":
                return self._handoff(case, "address_change", "address_team")
            if intent in ("rto", "prepaid") and intent in allowed:
                params = {"reason": "customer asked"} if intent == "rto" else {}
                return self._propose(case, intent, params, f"confirm_{intent}")
        if read and read["intent"] == "reattempt":
            offset = read["day_offset"]
            if not day and offset is not None and not nlu.says_unavailable(text) and not rejected:
                if offset > policy.DAYS_AHEAD:
                    beyond = True
                else:
                    day = today + timedelta(days=offset)
            slot = slot or read["slot"]
            tentative = tentative or read["tentative"]
        elif not (day or slot or beyond or rejected or nlu.says_unavailable(text)
                  or nlu.wants_delivery(text)):
            return self._unclear(case, draft)

        days = ", ".join(show_date(d) for d in policy.valid_days())
        if beyond:
            self._replace_proposal(case)
            count = draft.get("beyond", 0) + 1
            if count > 2:
                return self._handoff(case, "outside_window")
            self._save_draft(case, {**draft, "day": None, "beyond": count,
                                    "slot": slot or draft.get("slot")})
            return self.say(case, "window", days=days)
        said_day, said_slot = day, slot
        if nlu.says_unavailable(text):
            day = day or None
        else:
            day = day or _iso(draft.get("day"))
        slot = slot or (None if rejected and nlu.slot(text) else draft.get("slot"))
        if day and slot:
            if policy.slot_ok(day, slot):
                return self._propose(case, "reattempt",
                                     {"date": day.isoformat(), "slot": slot},
                                     "confirm_reattempt", date=show_date(day), slot=slot)
        refused = day if day and (slot and not policy.slot_ok(day, slot)
                                  or day not in policy.valid_days()) else None
        if refused:
            day = None  # never silently moved: offer the valid ones
        self._replace_proposal(case)
        self._save_draft(case, {**draft, "day": day.isoformat() if day else None, "slot": slot})
        if refused:
            return self.say(case, "day_refused", date=show_date(refused), days=days)
        if day and not slot:
            return self.say(case, "ask_time_unsure" if tentative else "ask_time",
                            date=show_date(day))
        if slot and not day:
            return self.say(case, "ask_day", slot=slot, days=days)
        if rejected and not (said_day or said_slot):
            return self.say(case, "not_then", days=days)
        return self.say(case, "ask_date", days=days)

    def _status(self, case) -> list[str]:
        """Answer from the TMS, never from what the chat hoped would happen."""
        try:
            shipment = self.client_for(case["tenant_id"]).get_shipment(
                case["awb"], priority=CUSTOMER, deadline=time.monotonic() + 10)
        except (TmsUnavailable, TmsRejected):
            return self.say(case, "status_unknown")
        booked = shipment.get("next_attempt") or {}
        if booked.get("date") and booked.get("slot") in policy.CUTOFF:
            return self.say(case, "status_booked", date=show_date(_iso(booked["date"])),
                            slot=booked["slot"])
        return self.say(case, "status_none")

    def _collect_for_ops(self, case, text, draft, day, slot) -> list[str]:
        """AI off and already with ops: still take a day and time, confirmed, for a person."""
        with self.db.tx() as conn:
            if "reattempt" not in policy.allowed(conn, case):
                return self.say(case, "with_team")
        asked = draft.get("ask")
        if asked and nlu.is_yes(text):
            return self._hold(case, asked)
        if asked and nlu.is_no(text):
            self._save_draft(case, {k: v for k, v in draft.items()
                                    if k not in ("ask", "day", "slot")})
            return self.say(case, "cancelled")
        if not (day or slot):
            return self.say(case, "with_team")
        day, slot = day or _iso(draft.get("day")), slot or draft.get("slot")
        rest = {k: v for k, v in draft.items() if k not in ("ask", "confirmed")}
        self._save_draft(case, {**rest, "day": day.isoformat() if day else None, "slot": slot})
        days = ", ".join(show_date(d) for d in policy.valid_days())
        if not day:
            return self.say(case, "ask_day", slot=slot, days=days)
        if (slot and not policy.slot_ok(day, slot)) or day not in policy.valid_days():
            return self.say(case, "day_refused", date=show_date(day), days=days)
        if not slot:
            return self.say(case, "ask_time", date=show_date(day))
        asked = {"id": str(uuid.uuid4()), "type": "reattempt",
                 "params": {"date": day.isoformat(), "slot": slot}}
        self._save_draft(case, {**rest, "day": day.isoformat(), "slot": slot, "ask": asked})
        return self.say(case, "confirm_reattempt", date=show_date(day), slot=slot)

    def _hold(self, case, proposal: dict) -> list[str]:
        """The customer said yes while AI is off: keep it for an operator. Nothing is written."""
        keep = {k: v for k, v in self.draft(case).items() if k != "ask"}
        self._save_draft(case, {**keep, "confirmed": proposal})
        data = {"type": proposal["type"], "proposal_id": proposal["id"]}
        if proposal["type"] == "reattempt":
            data.update(date=proposal["params"]["date"], slot=proposal["params"]["slot"])
        with self.db.tx() as conn:
            add_event(conn, case["tenant_id"], case["id"], "customer_confirmed", data)
        self._move(case, "NEEDS_OPS", note="customer_confirmed_while_ai_off")
        return self.say(case, "held")

    def forget_confirmed(self, case):
        draft = self.draft(case)
        if draft.pop("confirmed", None):
            self._save_draft(case, draft)

    def _ask_model(self, case, text, draft=None) -> dict | None:
        if not self.llm.enabled or self._paused(case):
            self._note(llm="off")
            return None
        now = clock.now()
        context = (f"Today is {now:%A %d %B %Y} (India). Bookable days: today to 3 days ahead, "
                   "never Sunday.")
        waiting = case["pending_proposal"]
        if case["state"] == "AWAITING_CONFIRMATION" and waiting:
            context += f" The customer was just asked to say yes or no to a {waiting['type']}"
            if waiting["type"] == "reattempt":
                context += f" on {waiting['params']['date']}, {waiting['params']['slot']}"
            context += "."
        elif case["reason_code"] == "ADDRESS_ISSUE":
            context += " The customer was asked for their address."
        else:
            context += " The customer was asked which day and time to deliver."
            if self._verified(case).get("prepaid") == "VERIFIED":
                context += " Payment was already switched to online; delivery is still to book."
            if draft and draft.get("day"):
                context += f" Day already given: {draft['day']}."
            if draft and draft.get("slot"):
                context += f" Time already given: {draft['slot']}."
        read = self.llm.read(text, self._secrets(case), context)
        self._note(llm="ok" if read else "failed", model=self.llm.model,
                   **({"intent": read["intent"], "model_offset": read["day_offset"],
                       "model_slot": read["slot"], "model_tentative": read["tentative"]}
                      if read else {}))
        return read

    def _address(self, case, text, found, draft) -> list[str]:
        parts = dict(draft.get("address") or {})
        complete = nlu.says_complete(text)
        if complete:  # "that is all" is never itself a landmark or a street
            rest = nlu.drop_complete(text)
            found = nlu.address(rest) if rest else {}
        elif (not found and parts.get("line1") and len(text) <= 80 and "?" not in text
                and not (nlu.is_offtopic(text) or nlu.is_yes(text) or nlu.is_no(text)
                         or nlu.is_tentative(text) or nlu.is_thanks(text))):
            if nlu.names_street(text):  # a street or society they had not mentioned yet
                found = {"line1": text.strip(" .")}
            elif not parts.get("landmark"):  # we had just asked for it
                found = {"landmark": text.strip(" .")}
        if not found and complete and parts:
            return self._finish_address(case, parts, draft, complete=True)
        if not found:
            if not nlu.looks_like_address(text) and not complete:
                read = self._ask_model(case, text, draft)
                intent = read["intent"] if read else None
                if intent == "opt_out":
                    return self._opt_out(case)
                if intent == "promise":
                    return self.say(case, "no_promise")
                if intent == "question":
                    return self.say(case, "explain")
                if intent == "human":
                    return self.say(case, "team_hint")
                if intent == "rto":
                    return self._handoff(case, "return_requested")
                if intent == "reattempt":
                    return self._ask_address(case, parts)
            if nlu.wants_return(text):
                return self._handoff(case, "return_requested")
            if complete or nlu.wants_delivery(text) or parts or nlu.has(
                    nlu.norm(text), "address", "पता", "முகவரி"):
                return self._ask_address(case, parts)
            return self._unclear(case, draft)
        old, new = parts.get("line1"), found.get("line1")
        # A further fragment (no pincode with it) adds to the address; it does not replace it.
        if old and new and "pincode" not in found:
            if old.lower() in new.lower():
                pass
            elif new.lower() in old.lower():
                found["line1"] = old
            else:
                found["line1"] = f"{new}, {old}"
        parts.update(found)
        self._replace_proposal(case)
        self._save_draft(case, {**draft, "address": parts})
        if "pincode" in found and not self._pincode_ok(case, parts["pincode"]):
            parts.pop("pincode")
            self._save_draft(case, {**draft, "address": parts})
            return self.say(case, "bad_pincode")
        return self._finish_address(case, parts, draft, complete=complete)

    def _finish_address(self, case, parts, draft, *, complete: bool) -> list[str]:
        """Street and pincode are required. A landmark is asked for once and may be skipped."""
        complete = complete or bool(draft.get("complete"))
        if not (parts.get("line1") and parts.get("pincode")):
            return self._ask_address(case, parts)
        if not parts.get("landmark") and not complete:
            sent = self.post(case, render("address_optional", self.lang(case),
                                          have=self._have(case, parts)))
            return [sent] if sent else []
        self._replace_proposal(case)
        self._save_draft(case, {**draft, "address": parts, "complete": complete})
        params = {"line1": parts["line1"], "landmark": parts.get("landmark", ""),
                  "pincode": parts["pincode"], "city": case["city"]}
        sealed = {"enc": self.crypto.encrypt(json.dumps(params))}
        return self._propose(case, "address", sealed, "confirm_address", line1=params["line1"],
                             landmark=params["landmark"], pincode=params["pincode"])

    def _have(self, case, parts) -> str:
        known = [parts.get("line1"), parts.get("landmark"), case["city"], parts.get("pincode")]
        line = (parts.get("line1") or "").lower()
        return ", ".join(v for i, v in enumerate(known)
                         if v and not (i == 2 and v.lower() in line))

    def _ask_address(self, case, parts, before: str = "") -> list[str]:
        lang = self.lang(case)
        missing = [k for k in ("line1", "pincode") if not parts.get(k)]
        if not parts:
            text = render("ask_address", lang, missing=["line1", "landmark", "pincode"])
        elif missing:
            text = render("address_have", lang, have=self._have(case, parts), missing=missing)
        else:
            text = render("address_optional", lang, have=self._have(case, parts))
        sent = self.post(case, f"{before} {text}".strip())
        return [sent] if sent else []

    def _pincode_ok(self, case, pincode: str) -> bool:
        if len(pincode) != 6:
            return False
        try:
            data = self.client_for(case["tenant_id"]).check_pincode(
                pincode, priority=CUSTOMER, deadline=time.monotonic() + 10)
        except TmsRejected:
            return False
        except TmsUnavailable:
            return True  # the write itself is still checked by the TMS
        return bool(data.get("valid") and data.get("serviceable"))

    def _secrets(self, case) -> list[str]:
        address = json.loads(self.crypto.decrypt(case["address"]))
        name = self.crypto.decrypt(case["customer_name"])
        return [name, *name.split(), self.crypto.decrypt(case["phone"]), *address.values()]

    def _replace_proposal(self, case):
        if case["state"] == "AWAITING_CONFIRMATION":
            self._move(case, "AWAITING_CUSTOMER")

    def _unclear(self, case, draft) -> list[str]:
        count = draft.get("unclear", 0) + 1
        if count > 2:
            return self._handoff(case, "not_understood")
        self._save_draft(case, {**draft, "unclear": count})
        return self.say(case, "redirect")

    def _propose(self, case, action_type, params, template, **shown) -> list[str]:
        self.forget_confirmed(case)  # a new request replaces an older confirmed one
        with self.db.tx() as conn:
            locked = cases.lock_case(conn, case["tenant_id"], case["id"])
            cases.propose(conn, locked, str(uuid.uuid4()), action_type, params)
            case.update(locked)
        return self.say(case, template, **shown)

    def _confirm(self, case) -> list[str]:
        proposal = case["pending_proposal"]
        params = proposal["params"]
        if proposal["type"] == "reattempt" and not policy.slot_ok(_iso(params["date"]),
                                                                  params["slot"]):
            self._move(case, "AWAITING_CUSTOMER")  # the proposal went stale
            return self.say(case, "ask_date",
                            days=", ".join(show_date(d) for d in policy.valid_days()))
        if self._paused(case):
            return self._hold(case, proposal)
        try:
            action = actions.confirm(self.db, self.crypto, case["tenant_id"], case["id"],
                                     proposal["id"])
        except actions.ActionConflict:
            case.update(self.case(case["id"]))
            return self._handoff(case, "action_conflict", "change_ops")
        state = self.worker.settle(action["id"], TURN_BUDGET)
        log.info("case %s action %s %s", case["id"], action["id"], state)
        if state not in ("VERIFIED", "FAILED", "UNKNOWN") and self._paused(case):
            return [self.post(case, render("checking", self.lang(case)), always=True)]
        return self._report(self.case(case["id"]))

    def _report(self, case, repeat: bool = False) -> list[str]:
        """Say only what the action state proves."""
        with self.db.tx() as conn:
            action = conn.execute(
                "SELECT * FROM actions WHERE case_id=%s AND type<>'opt_out'"
                " ORDER BY created_at DESC LIMIT 1", (case["id"],)).fetchone()
        if not action:
            return []
        if action["state"] == "FAILED":
            return self.say(case, "failed")
        if action["state"] != "VERIFIED" or (action["result"] or {}).get("overwritten"):
            return self.say(case, "checking")
        body = json.loads(self.crypto.decrypt(action["body"]))
        values = {}
        if action["type"] == "reattempt":
            values = {"date": show_date(_iso(body["date"])), "slot": body["slot"]}
        text = render(f"done_{action['type']}", self.lang(case),
                      **values)
        if action["type"] == "prepaid":
            if link := (action["result"] or {}).get("payment_link"):
                text += " " + render("paylink", self.lang(case), url=link)
            if self._delivery_open(case):
                text += " " + render("ask_delivery", self.lang(case))
        if repeat:
            text += " " + render("already", self.lang(case))
        sent = self.post(case, text)
        return [sent] if sent else []


def _iso(value) -> date | None:
    return date.fromisoformat(value) if value else None


def add_note(conn, case, type_, actor, **data):
    add_event(conn, case["tenant_id"], case["id"], type_, data, actor)
