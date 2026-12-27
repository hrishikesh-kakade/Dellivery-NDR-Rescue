# Runbook

**UNKNOWN write.** Open the case, press "Show TMS status". If the change is there, press
"Re-check unknown write". If not, contact the customer (take over), then Resolve with a note.
Never assume it failed.

**Wrong re-attempt booked.** Take over, read the timeline (proposal, yes, action, TMS status).
The AI never changes a booked attempt. Ops books the correct one in the TMS (a second booking
replaces the first), then Resolve with a note.

**TMS down.** Writes retry with the same key, then turn UNKNOWN; reads retry. Nothing is
reported done. Press the kill switch if errors persist.

**LLM down.** Nothing to do: rules keep working.

**Kill switch (AI off).** No model calls, automatic openings, reminders or writes; queued work waits. Customers who write get rule-based replies. A confirmed request moves to Needs ops: open the case and press "Send to TMS". Release to AI is refused. STOP is still recorded at once.

**Resolving.** Choose an outcome and confirm the TMS check; the app reads the TMS again. Not possible with a pending or unproven write, or for an opted-out number.

**Many UNKNOWN or "TMS lookup failed" at once.** The TMS allows 30 requests a minute per key;
bursts right after a restart share it with the full poll. Wait, then re-check.

**App not polling.** Check `/ready`, the Render log for "full poll", and the /health monitor.
