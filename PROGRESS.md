# Progress
Current phase: 2 (NOT complete: waiting for CI, deploy and the live check).
Spec: CLAUDE.md (in the claude.ai Project as CLAUDE.md.md; keep a copy outside or in the repo root).
Constraint from the user (23 Dec): everything must be free and open source.
Round 2 rules: solo; AI allowed, explain where; commit history is read; submit repo + live link
+ 3 lines by 26 Dec 23:59; keep the link up until 31 Jan; 15-20 min AI walkthrough.
Done: Phase 1 (deployed, /health and /ready reported working). Phase 2 code: migrations, TMS
client, limiter, ingestion, executor, worker, webhook, mock TMS; 51 tests pass locally.
Open: set Render variables, push, check CI and deploy, run scripts/live_action_check.py;
keep-awake monitor still unconfirmed.
Phase 1 approval items 1-11 are approved. Phase 2 approval items: docs/phase-2-report.md.
Next: Phase 3 only after "build next phase". It must call worker.wake.set() after confirm.
Phase 4: pick a zero-cost LLM option and ask the user first.
Decisions from evidence: same key + frozen body on retry; GET is the only proof; pincode needs
valid and serviceable; do not use courier_remark for logic.
Resume: read CLAUDE.md, docs/architecture.md, docs/sandbox-findings.md, docs/phase-2-report.md.
