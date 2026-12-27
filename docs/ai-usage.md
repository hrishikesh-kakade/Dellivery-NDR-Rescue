# Where AI was used, what was checked, what broke

For the walkthrough. Keep adding to it; keep it true.

## Who did what
- Claude wrote the code, tests and documents in this repo.
- I ran the sandbox checks against the live TMS, deployed to Render and Neon, and approved
  the design decisions.
- ChatGPT proposed schema and state-machine decisions. They were reviewed, not copied:
  tenant-scoped operators was rejected (operators stay global).

## Checked rather than trusted
- TMS behaviour (idempotency, errors, shapes) comes from live runs, not from the docs alone.
- After the Phase 2 tests passed first time, the code was broken on purpose six ways (new key
  per retry, no repeat-yes lookup, no lease fencing, no stale check, no older-NDR rule, no
  resend guard). Each made at least one test fail.

## What broke and how it was fixed
| What | Fix |
|---|---|
| Sandbox script sent `{}` to payment-mode, got 422 | send `{"mode":"prepaid"}` |
| Script redaction hid its own test markers | markers are no longer treated as personal data |
| AI suggested Railway, which is paid | Render + Neon free tiers |
| Review: a rejected resend could be marked FAILED without proof it was not applied | retry until a GET answers; test added |
| A test run showed 44 errors | the local Postgres had stopped; not a code fault, rerun |

## Where AI is not used
Writing to the TMS is decided by fixed rules and database constraints. No LLM is in the app yet.

## Final build (26 Dec)
Claude wrote the conversation agent, language rules, templates, console, eval and these docs in
one pass under deadline.

| What broke | Fix |
|---|---|
| Eval: a corrected pincode ("Sorry, it is 400021") overwrote the street line | filler words are not an address |
| Eval: "yes but make it morning" forgot the proposed day | the change keeps the other half of the proposal |
| Review: an opted-out case could still get a handoff line on a new conversation | silent |
| Review: "cancel it" in an address case got a generic redirect | goes to ops |

## Manual QA fixes (26 Dec)
| What broke (found by hand testing) | Fix |
|---|---|
| A failing write was sent 15 times in 11 s: the waiting-customer loop ignored retry delays | delays respected; 6 sends at most, same key |
| Kill switch: the customer got no reply and the confirmed request was dropped | fixed notice, proposal kept, no action created |
| Brand pause with different capitals did nothing | matched to the real brand |
| "I won't be available tomorrow" read as a request for tomorrow | away clauses are ignored for dates |
| "Don't call me again" not treated as opt-out | added |
| Release and resolve accepted cases they should not | guarded |
| New test shipments closed as opted out | by design (phone-level STOP); the console now says so |
