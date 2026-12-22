# Phase 1A report (22 Dec 2026)

Status: **NOT complete**. The sandbox checks have not run against the live TMS.

## What was built
`scripts/sandbox_checks.py`: a standalone, standard-library script that asks the live
TMS the four questions the design depends on:
1. Does the same Idempotency-Key sent twice apply a write once? What about the same key with a new body?
2. What do real success and error responses look like (including pincode checks)?
3. Does an address write schedule the next attempt by itself?
4. Does a second reattempt replace the first, or double-book?

It writes only to test NDRs it created (enforced in code), sends at most 24 requests a
minute, honors Retry-After, never retries a write, keeps the key in memory and redacts
PII. It does not guess response fields: it saves them and marks results REVIEW.

## Request lifecycle
1. The TMS records a failed delivery (NDR). Polling is the truth; a webhook is only a hint.
2. Ingestion upserts one case per (tenant, ndr_id) and, in the same transaction, queues the opening message job.
3. The worker sends the opening template to web chat. State: NEW -> AWAITING_CUSTOMER.
4. A reply is handled in a fixed order: case lock, store, STOP, human control, abuse, mask PII, interpret, playbook, policy.
5. A complete request becomes a stored proposal and a summary question. No write yet.
6. "Yes" consumes the proposal and creates the action (PENDING) and its job in one transaction.
7. GET the shipment (stale check), POST with key = action id (IN_FLIGHT), 2xx (ACKNOWLEDGED), GET (VERIFIED).
8. Only then does the template say it is done. Unprovable outcomes become UNKNOWN and go to ops.
9. Silence: one reminder, then ops. Takeover or STOP silences the AI at any point.

## Dependencies (build order follows this)
Schema -> TMS client and limiter -> ingestion, actions, jobs -> orchestrator -> playbooks
and policy -> templates -> eval hooks and web chat -> console and metrics.
Sandbox checks decide: the retry rule (check 1), the mock TMS (check 2), the address
playbook (check 3) and whether a changed booking may be sent or goes to ops (check 4).

## Conflicts and gaps found
1. **Eval contract vs gold data.** The spec says message 1 returns a confirmation question. In the 11 bad-pincode cases it must instead ask for a correct pincode.
2. **Sunday vs "tomorrow".** On a Friday or Saturday, "day after tomorrow" or "tomorrow" can land on Sunday, so no confirmation is possible. The eval runner needs a frozen weekday clock; a live evaluation on those days will differ from gold.
3. **State table gap.** NEW only moves to AWAITING_CUSTOMER, but opt-out, a newer NDR or a closed shipment before the opening needs NEW -> CLOSED (and possibly NEEDS_OPS). Proposed for approval in 1B.
4. **STOP.** The call says never message again; the spec and gold allow one acknowledgement. Following spec and gold.
5. **Opt-out scope.** Spec: local suppression per phone. TMS opt-out looks per shipment. Check 2/docs to confirm.
6. **Deploy.** CLAUDE.md section 13 wants hello-world live in phase 1; the master prompt asks for deploy steps. You will need to run the deploy in 1B.
7. **Request bodies missing from the spec** for payment-mode, opt-out and webhooks. The script sends `{}` and records the answer unless you pass the documented body.
8. **Timestamps.** Pack `attempted_at` runs 11 to 16 Dec 2026; live tenants get fresh times, so never rely on file times.

## Data check (ndr_events.jsonl, run locally)
2,000 rows; reason, language and attempt fields present; unique ndr_id, awb and phone;
all COD; all pincodes 6 digits; 10 brands, 10 cities. Reason counts and language counts
match CLAUDE.md. Conversation file claims (140 distinct texts) were not recomputed.

## Tests
| Check | Result |
|---|---|
| Live TMS docs read | NOT RUN (this session could not open the URL) |
| Four checks on the live sandbox | NOT RUN |
| Script against a local fake: no key/PII in output, one POST per failing write, foreign-AWB guard, Retry-After wait | PASSED (output below) |
| 30/min limit against the real sandbox | NOT RUN (enforced by a fixed 2.5 s gap) |

The fake uses made-up response shapes. It proves the script's mechanics, nothing about the TMS.

```
exit 0
Summary
  check 1 reattempt: REVIEW: shipment changed after the repeat send
  check 1 address: REVIEW: shipment changed after the repeat send
  check 1 rto: INCONCLUSIVE: first send was not 2xx; not retried. Rerun with --only 1
  check 1 payment-mode: REVIEW: shipment changed after the repeat send
  check 1 opt-out: INCONCLUSIVE: first send was not 2xx; not retried. Rerun with --only 1
  check 2 : RECORDED
  check 3 : REVIEW the changed paths for a new scheduled attempt
  check 4 : REVIEW: history may keep the old date; check which booking is active

Send me <tmp>/20261222-124916/results.json and <tmp>/20261222-124916/tms_docs.txt


leak sk_secret_123456 False
leak Asha Rao False
leak 98765 False
leak Secret Lane False
posts per failing write URL (must all be 1): [1, 1]
guard ok: refusing to write to a shipment this run did not create
  429: POST /v1/shipments/a/opt-out -> 429 (8 ms)
  g: GET / -> 200 (2 ms)
waited after 429 (Retry-After 1s): 1.01s
```

## Commands
```
python scripts/sandbox_checks.py --docs-only     # step 1, read-only
python scripts/sandbox_checks.py                 # step 2, about 4 to 5 minutes
python scripts/sandbox_checks.py --only 1        # rerun an INCONCLUSIVE check
```
To reuse a key, set TMS_API_KEY in your shell. Output goes to `sandbox_out/` (git-ignored).

## Files
Added: `scripts/sandbox_checks.py`, `docs/phase-1A-report.md`, `PROGRESS.md`,
`.gitignore`, `data/pilot/ABOUT.md`, `data/pilot/ndr_events.jsonl`. None changed or deleted.

## Needs your approval
Nothing yet. The NEW -> CLOSED transition will be listed in 1B.

## Next (1B, after your results)
Architecture doc with schema and state machines, discovery note, sandbox findings,
FastAPI + React + Postgres skeleton, `.env.example`, deploy steps.
