# Discovery note

## Users
- **Customer** with a failed cash-on-delivery parcel. Replies in English, Hinglish, Hindi or Tamil.
- **NDR desk** (40 people, Gurugram). Watches, takes over, clears what the agent cannot.
- **Ops head**. Wants rescued volume and cost per rescue.
- **Brands**. Care about RTO rate and that nothing is promised in their name.

## Today
About 18% of COD shipments fail on the first attempt. The desk calls from a spreadsheet,
reaches about 35%, often after the courier marked the return. Each RTO costs INR 150 to 200.

## Goals (4 weeks, from the brief) and how we would measure them
| Measure | Target | Our definition (assumption, to confirm with Ritu) |
|---|---|---|
| RTO rate, pilot brands | 31% to below 24% | RTO shipments / shipments dispatched on pilot brands |
| Re-attempt success | above 70% | delivered / verified re-attempts, only where the TMS shows delivery |
| Time to resolve | median under 2 h | NDR failure time to verified outcome |
| Outreach | within 30 min | failure time to opening message posted |
| Cost per rescue | under INR 10, else explain (kick-off call) | (LLM + messaging + hosting) / rescued |

18% first-attempt failure and 31% RTO are different measures; do not compare them.
"Rescued" (verified re-attempt, address or prepaid / contacted) is a proxy, not delivery.

## Scope
Five reason flows; web chat; four languages; TMS read and verified write; confirmation
before every write; one reminder then ops; STOP; ops console with takeover, metrics and
kill switch; evaluation harness; brand config; pincode check.

## Not in scope
Real WhatsApp, payment collection, refunds, discounts, voice (bonus only), multiple
instances.

## Risks
| Risk | Response |
|---|---|
| Double-booked re-attempt (it happened last year) | same key on retry, one live action, GET verify, never auto-change a booking |
| Claiming success that did not happen | reply only after GET verification; UNKNOWN is said as "being checked" |
| Address fixed or prepaid chosen but nobody redelivers (TMS books nothing) | flag to ops; ask Ritu who books it |
| Free hosting sleeps or runs out of hours | keep-awake ping, quiet worker, watch usage |
| Phone or address reaching the LLM | mask before the call; a newly typed address is parsed locally; residual risk documented |
| Messaging after STOP | local suppression first, then TMS; checked again at send time |
| Flaky TMS, 30 calls/min | priority limiter, backoff, "Needs attention" |
| Templated sample data overstates accuracy | paraphrase holdout |
| Unreviewed Hindi and Tamil wording | ask a native reader, else say unreviewed |

## Questions for the client
1. After an address correction or switch to prepaid, who books the next attempt?
2. May a customer change an already booked slot by chat?
3. Is one "you are unsubscribed" reply acceptable after STOP?
4. What are the same-day slot cut-off times? (We assume 12:00, 17:00, 21:00.)
