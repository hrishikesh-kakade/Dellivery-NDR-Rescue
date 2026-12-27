# Walkthrough notes (say it in your own words)

**Flow.** TMS -> ingestion -> case -> agent (rules) -> proposal -> yes -> action + job in one
transaction -> worker -> TMS with idempotency key -> GET -> RESOLVED or NEEDS_OPS.

**Read these five files:** `agent.py`, `actions.py`, `jobs.py`, `nlu.py`, `tests/test_actions.py`.

**Likely questions**
- *Why no double booking?* One action per proposal (unique), key = action id, body frozen, a
  repeated yes returns the same action, crashed jobs resend the same key, old ones only read.
- *Two state machines?* Job = did the task run. Action = what happened in the TMS. A finished
  job does not prove a write.
- *Why rules, not an LLM?* Zero cost, no PII to third parties, no invented promises, testable.
  Cost: weaker on unusual phrasing.
- *What broke?* See `ai-usage.md`.
- *Wrong reschedule role-play:* what happened, timeline, correction (runbook), prevention
  (confirmation shows the date; "yes but..." is treated as a change).
- *Scope cuts:* no WhatsApp, payments, multi-instance, retention, voice.
- *Week 1, watch:* wrong-write rate, UNKNOWN count, reply rate, takeover rate, time to first
  contact, rescued %, complaints and opt-outs, per language.
