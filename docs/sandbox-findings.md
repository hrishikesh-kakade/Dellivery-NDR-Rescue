# Sandbox findings

Runs SBXCHK5555bf (22 Dec 14:11 IST) and SBXCHK79625e (14:29 IST), one fresh tenant each. Source: results.json from
`scripts/sandbox_checks.py`. "Observed" is what the sandbox returned; "inferred" is our reading.

## API (from the docs page)
Bearer auth; `POST /v1/sandbox/tenants {"name"}` (an empty body also returned 201);
30 requests/min per key (429 + Retry-After); flaky, retry 5xx.

| Call | Body |
|---|---|
| GET /v1/ndr?status=open\|closed&page&per_page (or ?awb=) | |
| GET /v1/shipments/{awb} | |
| POST .../reattempt | date, slot (morning\|afternoon\|evening), note |
| POST .../address | line1, landmark, city, pincode |
| POST .../payment-mode | {"mode":"prepaid"} |
| POST .../rto | reason |
| POST .../opt-out | {} |
| GET /v1/pincodes/{pin} | |
| POST /v1/webhooks | url |
| POST /v1/sandbox/ndr | reason_code, language, customer_name |

## Shapes (observed)
- List: `{data[], page, per_page, total, next_page}`. The ?awb= item also had `status: "open"`.
- Shipment: `awb, brand, status, payment_mode, cod_amount, address, next_attempt{date,slot}|null,
  opted_out, timeline[{at,event,detail}]`. No customer and no reason: those come from the NDR.
- Write response: `awb, status, next_attempt, address, payment_mode, payment_link, opted_out`.
- Errors: `{"error":{"code","message"}}`.
- Statuses seen: NDR, REATTEMPT_SCHEDULED, RTO_CONFIRMED. Events seen: DELIVERY_FAILED,
  REATTEMPT_SCHEDULED, ADDRESS_UPDATED, RTO_CONFIRMED, CUSTOMER_OPTED_OUT.

## Check 1: idempotency
| Write | Same key + body | Same key + new body | Result |
|---|---|---|---|
| reattempt | 200, same response, no new timeline entry | 200, original response, new body ignored | proven |
| address | same | same | proven |
| rto | same | same | proven |
| opt-out | same | not tried | proven for repeat |
| payment-mode | 200, same response, no new timeline entry | not tried | proven for repeat (second run) |

A prepaid write sets payment_mode to `PREPAID_PENDING`, adds payment_link and a
PAYMENT_LINK_SENT event. Status stays NDR: **no attempt is booked**.

Check 4 shows that a second reattempt with a new key does add a timeline entry, so the
silence on the repeat is deduplication (inferred for the other write types).

**Consequences**
- Retrying with the same key and frozen body is safe.
- A changed body under an old key is **silently dropped with 200**. So never reuse a key, and
  never treat a POST response as proof: verify with GET.

## Check 2: errors and pincode
| Request | Response |
|---|---|
| bad or missing key | 401 UNAUTHORIZED |
| unknown AWB | 404 NOT_FOUND |
| empty reattempt, or date 10 days ahead | 422 BAD_DATE "between 2026-12-22 and 2026-12-25" |
| Sunday 27 Dec | 422 BAD_DATE. Also outside the window, so **Sunday enforcement is unproven** |
| address with 5-digit pin | 422 BAD_PINCODE |
| pincode 560038 / 41102 / 999999 | 200: valid,serviceable = true,true / false,false / true,false |
| payment-mode {} | 422 BAD_MODE "Only prepaid is supported" |
| webhook registration with {} | **200 {}** although the docs require url |
| one GET shipment | 500 INTERNAL "Upstream timeout", succeeded on retry |

- A pincode is usable only if `valid` AND `serviceable`; a bad one is still HTTP 200.
- A 200 from webhook registration proves nothing. No webhook payload has been observed.
- Latency was 0.2 to 0.6 s, with outliers of 1.5 and 5.7 s.
- No 429 and no Retry-After occurred.

## Check 3: address write
Status stayed NDR and next_attempt stayed null for 90 s. **The TMS did not schedule an
attempt** (inferred beyond 90 s: it will not by itself).

## Check 4: second reattempt
next_attempt changed from 23 Dec morning to 24 Dec evening; the timeline kept both events.
The TMS holds one booking, so the second **replaces** the first. Whether the courier app
reads only next_attempt cannot be checked from here.

## Check 5: follow-ups (second run)
| Question | Observed |
|---|---|
| Closed list | open 2003, closed 3: the rescheduled and the two returned shipments |
| ?awb= for a returned NDR | still found, status "closed" |
| Where a new NDR appears | last page (41), not the first |
| Address write with 999999 | 422 NOT_SERVICEABLE "We do not deliver to this pincode" |
| Today's morning slot, sent after 14:00 IST | **200, booked**. The TMS does not reject a passed slot |
| Sunday inside the window | NOT RUN (no Sunday within 3 days on 22 Dec) |

## Other observations
- Timeline `detail` contains the full address. Never copy it into logs or events.
- Sandbox-created NDRs ignore the reason when writing courier_remark (always "Phone switched
  off..."), and all had brand Wakefit and attempt_no 2. Do not branch on courier_remark.
- Rescheduled and returned NDRs move to closed. Address-updated, prepaid-pending and
  opted-out ones stay **open** (inferred from totals and the last open page).

## Not verified
Sunday rule inside the window; whether a failed (422/500) response is cached under its key;
how long keys are remembered; webhook payload; 429 headers; booking a re-attempt after a
prepaid or address write.
