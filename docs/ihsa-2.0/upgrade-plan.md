# IHSA 2.0 — Upgrade Plan

Source: *IHSA 2.0 Complete Upgrade Blueprint* (roadmap PDF, received 2026-12-16).
Status of this document: **plan**. Nothing below is implemented unless a phase is marked done.

## Ground rules (from the roadmap, unchanged from IHSA 1.0)

- No coverage, approval, denial or medical-necessity decisions — readiness is never an approval.
- Identity and permissions come from the authenticated session; every tool call keeps the existing allowlist → schema → permission → ownership → audit path.
- Every policy or document fact shown has a traceable source; missing, conflicting, outdated, unreadable or low-confidence evidence is shown, not hidden.
- State changes (support cases, review decisions) need explicit user or authorized-staff confirmation.
- Synthetic data only. Metrics are reported with dataset size, date and environment; an improvement is reported only when the same protocol was run before and after.
- Extend the current architecture; don't add frameworks just to grow the stack. Existing tests must keep passing.
- After each phase: run all tests, commit and push (author: adityakollapudi), then stop for review.

## Phase order

| # | Phase | Roadmap sections | Priority |
|---|---|---|---|
| 1 | Agentic assistant: supervisor + specialists | 3.1, 3.2 | P0 |
| 2 | Agent integration: multi-step tool execution | 3.1, 5 | P0 |
| 3 | Document AI 2.0: classification, extraction, confidence | 3.4 | P0/P1 |
| 4 | Prior authorization 2.0: evidence-linked readiness | 3.5 | P0 |
| 5 | Advanced RAG: reranking, policy versioning | 3.3 | P0 |
| 6 | Security and monitoring: background jobs, metrics, audit | 3.6, 3.7, 3.8 | P1 |
| 7 | Integration and evaluation: demo, benchmark report | 5, 8, 10, 12 | P0 |
| 8+ | Remaining roadmap items | 3.8, 3.9 | P1/P2 |

---

## Phase 1 — Agentic assistant (supervisor + specialists)

**Done** (2026-12-16): see [phase-1-agentic-assistant.md](phase-1-agentic-assistant.md).

**Goal:** replace the single `pipeline.run` dispatch with a bounded, auditable supervisor that classifies the request, scores its confidence, builds a plan and calls specialist components, then returns a structured response.

Design (typed state machine, no new framework — the roadmap recommends this over LangGraph for auditability):

- `backend/app/agent/`
  - `models.py` — `IntentDecision` (intent, route, confidence, signals), `PlanStep`, `StepOutcome`, `AgentTrace`.
  - `supervisor.py` — classify → confidence gate → plan → run steps (step budget) → assemble.
  - `specialists.py` — Claims, Benefits, Policy, Document, Readiness and Support specialists. Each wraps the existing tool/retrieval code, so permissions, ownership and audit stay exactly where they are.
  - `confidence.py` — routing confidence from rule signals (explicit IDs, matched keywords, ambiguity, follow-up) and retrieval confidence from evidence scores. Below the threshold → clarifying question or escalation offer. The score is a documented heuristic, not a calibrated probability.
- Structured response added to the chat API (`workflow` field, stored with the message): intent, confidence, plan and per-step trace (specialist, tool, status, duration), evidence summary, missing information, next steps, escalation recommendation.
- Frontend: a "How this answer was made" panel under each answer showing the steps, specialists, tools, confidence and missing information.
- Tests: supervisor unit tests, specialist permission tests, confidence-gate tests, API schema tests; the whole existing suite must stay green.

**Exit:** every chat answer carries a validated workflow trace; low-confidence requests get a clarification; no behaviour regressions.

## Phase 2 — Multi-step tool execution

**Done** (2026-12-16): see [phase-2-multi-step-workflows.md](phase-2-multi-step-workflows.md).

**Goal:** bounded multi-step workflows, e.g. *"Why is my request still pending, and what information is missing?"* → claim lookup → policy explanation of the status → read my documents → compare with the checklist → evidence-backed summary.

- Plan templates chosen by the supervisor for compound requests (claim + requirements, claim + documents, requirements + readiness); query decomposition for "and" questions.
- Step dependencies: a step can use verified output of an earlier step (e.g. the claim's status and procedure feed the policy query), never free text from the model.
- Limits: max steps per turn, per-step tool budget, stop-on-failure with an honest partial answer.
- Human approval gate: a case proposal includes the multi-step summary; creation still needs the confirmed `POST /support-cases`.
- Scenario test suite: expected tool sequence and final state for ~20 scenarios, including unauthorized-action rejection.

**Exit:** the flagship scenario runs end to end on synthetic data with every step visible and cited.

## Phase 3 — Document AI 2.0

**Done** (2026-12-16): see [phase-3-document-ai.md](phase-3-document-ai.md). Differences from the plan below: the
review screen shows the page *text* (read on request, never stored) next to the value instead of a page image, and OCR
line boxes are not stored (character offsets into the page text are).

- Classification into categories (medical report, prescription, lab report, discharge summary, referral letter, insurance form, clinical note, other) with a confidence score and the signals used.
- Per-category field schemas; each field stores confidence, page, text span (and OCR line box where available) and the engine that read it.
- Quality checks: low resolution / blur score, cropped or blank pages, duplicate upload (content hash), unreadable handwriting share, corrupted files.
- Review queue: low-confidence or conflicting fields go to staff, with the page image and extracted value side by side; the reviewer's decision is stored separately from the AI output.
- Evaluation: held-out labelled documents — classification accuracy, field exact-match/F1, page-reference correctness, unreadable and duplicate detection.

## Phase 4 — Prior authorization 2.0

**Done** (2026-12-17): see [phase-4-evidence-linked-readiness.md](phase-4-evidence-linked-readiness.md). Differences
from the plan below: evidence links quote the extracted value (with its offsets in the page text), not a longer
passage; names are not compared across documents, because the forms name different people (ordering vs.
referring provider), so the check covers member number, procedure code, requested service date, ordering
provider identifier and the order of dates.

- Requirement-to-evidence mapping: each checklist item links to document, page and quoted text span.
- Multi-document consistency: names, member IDs, dates and procedure codes compared across the packet; contradictions flagged, never resolved automatically.
- Readiness report with satisfied / missing / unreadable / manual-review items and concrete next steps ("upload the imaging order signed by the ordering provider").
- Human review queue for uncertain items; staff decisions recorded outside the readiness engine and audited.
- Synthetic multi-document packets with planted gaps and conflicts; metrics: item accuracy, missing-item recall, contradiction precision, evidence-link correctness.

## Phase 5 — Advanced RAG

**Done** (2026-12-17): see [phase-5-advanced-rag.md](phase-5-advanced-rag.md). Differences from the plan below:
the cross-encoder reranker was built and benchmarked but **not adopted**: it did not beat the hybrid order on
either evaluation set and added about a second per question, so it stays off by default. HyDE was not built.
Plan and audience stay enforced filters, not user-selectable ones. Policy change comparison lists changes for a
person to review and never marks a checklist out of date by itself.

- Cross-encoder reranking of the hybrid candidates (compact local model, e.g. a MiniLM cross-encoder via ONNX), benchmarked against today's top-K before adoption.
- Query rewriting (abbreviations, misspellings, conversational references), keeping the original question.
- Metadata filters (document type, plan, effective date, status, audience) and version-aware retrieval that prefers current versions and shows effective dates.
- Policy change intelligence (prototype): compare two versions of a policy (the imaging guide has v1 and v2), list changed requirements and affected checklist items for human review.
- Held-out evaluation set; dashboard of Recall@K, MRR, precision, citation correctness, stale-source rate, unsupported-answer rate and latency by category. HyDE only as an optional experiment.

## Phase 6 — Security and monitoring

**Done** (2026-12-17): see [phase-6-security-and-monitoring.md](phase-6-security-and-monitoring.md). Differences
from the plan below: the Redis + Dramatiq adapter was not built (the PostgreSQL queue covers the workload).
ClamAV is supported through its clamd protocol but was not run here; a demo-only `eicar-test` scanner shows the
quarantine flow. `/metrics` needs the admin `metrics:read` permission rather than a separate scrape token, so every
non-public route keeps the same authentication rule.

- Background jobs: a job queue with retries, idempotency keys and dead-letter state; a separate worker process for OCR so API requests stay fast. Default backend: PostgreSQL-backed queue (no new service); Redis + Dramatiq as an optional adapter if it proves useful.
- Upload malware-scan hook (ClamAV when installed; otherwise reported as "not scanned") with quarantine.
- Audit integrity: hash-chained audit events plus a verification command; document the limits.
- Monitoring: `/metrics` (Prometheus text format), liveness/readiness endpoints, structured logs with request IDs, timings for API, RAG, OCR, tool failures, queue depth, escalations and unsupported answers; operations dashboard in the admin UI; alerts on repeated access denials.

## Phase 7 — Integration and evaluation

**Done** (2026-12-17): see [phase-7-integration-and-evaluation.md](phase-7-integration-and-evaluation.md) and the
[benchmark report](phase-7-benchmark-report.md). Differences from the plan below: the security held-out checks live
in the harness (`scripts/benchmark_final.py`, 12 checks) rather than in a separate data file. The end-to-end browser
check was a recorded walkthrough in the app's browser pane plus axe scans; the scripted end-to-end check runs at the
API level (`scripts/demo_flagship.py`). A committed Playwright suite moves to Phase 8+.

- Flagship demo (roadmap §5, 8 steps) scripted and reproducible from a clean setup.
- Held-out evaluation sets for RAG, agent workflow, Document AI, readiness and security; benchmark report with baseline vs. upgrade on the same protocol, failure examples and limitations.
- End-to-end browser test of the demo, accessibility re-check, dependency and secret scans recorded; demo script and presentation notes.

## Phase 8 — Benchmark fixes and browser suite

**Done** (2026-12-17): see [phase-8-benchmark-fixes.md](phase-8-benchmark-fixes.md). A second held-out set,
`final_v2`, was frozen before any fix. The fixes cover claim lookup by status or date, escalation when a person is
asked for, no approval predictions, requirement follow-ups, everyday wording, conflicts that apply to the question,
and unseen duration labels. On `final_v2`: RAG behaviour 35/45 → 42/45, agent task completion 14/20 → 19/20.
Document classification (8/11) and readiness overall status (2/5) did not improve on the new label styles. A
committed Playwright suite (`frontend/e2e/`) runs the flagship demo in Chrome with axe scans (5/5). `final_v1` is now
a development set.

## Phase 9 — Staff operations: handoff summaries, similar cases, operations analytics

**Done** (2026-12-18): see [phase-9-staff-operations.md](phase-9-staff-operations.md). It adds three aids:

- A source-linked handoff summary for the assigned agent, built from records with templates (no LLM). Every
  statement has a source.
- Possibly related cases, for review only. On a held-out synthetic set: 17/29 suggestions correct, 17/28 related
  cases found, against 10/28 for either baseline.
- Support and document operations analytics: backlog ageing, workload per agent, timing, document rates and rework
  indicators, with sample sizes and limitations.

Change from the plan: the fixes for the remaining `final_v2` failures moved to the evaluation phase, because they
need a new held-out set to be measured.

## Phase 10 — Explainability, private storage, PII helper, CI checks

**Done** (2026-12-18): see [phase-10-explainability-storage-pii-ci.md](phase-10-explainability-storage-pii-ci.md).

- "Why this answer?" and "Why this status?" views, built from stored provenance (search log, steps, citations,
  rule and per-document findings).
- Private storage: local or S3-compatible bucket, short-lived HMAC-signed download links to the API, checked and
  audited on every use. S3 tested against moto only.
- Rule-based PII helper used in chat (SSN/card masking), feedback comments and knowledge-gap topics. Held-out
  synthetic test: precision 26/26, recall 26/29.
- CI: single migration head, downgrade/upgrade round trip, Docker image build and compose smoke test.

## Phase 11 — Evaluation round 3

**Done** (2026-12-18): see [phase-11-evaluation-round-3.md](phase-11-evaluation-round-3.md).

- `final_v3` (48 questions, 20 scenarios, 14 uploads, 6 packets) frozen and pushed before any fix.
- Fixes for the `final_v2` failures: claims asked about without "my", doctors named by specialty, a named service
  missing from the passages, two over-broad wording rules, count and deadline answers, follow-up scoring, and
  document titles and labels from `final_v2`.
- Held-out result: RAG expected behaviour 40/48 → 43/48; agent completion 17/20 → 17/20; document classification
  5/13 → 5/13; readiness overall status 3/6 → 3/6. The label rules did not carry over to new label wordings.

## Phase 12 — Voice input and read-aloud

**Done** (2026-12-18, at the user's request): see [phase-12-voice-input.md](phase-12-voice-input.md).

- Speech to text on the IHSA server with a local Whisper model (`faster-whisper`, `small`, CPU); audio is never
  stored or sent to another service. The text is checked by the person before it is sent.
- Answers read aloud with on-device browser voices only.
- English smoke measurement with synthesized voices: 6.2% word error rate on 36 clips; claim numbers misheard.
  Hindi and Telugu not measured.
- Replaced on 2027-01-02 by TinyASR (Telegram): smaller, faster, and usable in Hindi and Telugu. See section 8 of
  that document.

## Phase 13 — Document classification without a rule per title style

**Done** (2026-12-18): see [phase-13-document-classification.md](phase-13-document-classification.md).

- When the rules can't decide, a document is compared by meaning with labelled development examples and type
  descriptions (local bge-small embeddings), with a "not a health document" group; unfamiliar field labels are
  matched to field descriptions, and a value is kept only if it has the field's shape (engine `LABEL_MEANING`).
- Fourth held-out set `final_v4`, frozen first: classification 1/16 → 10/16, field F1 0 → 0.735 (precision
  0.923), checklist items 17.5% → 62.5%; overall readiness status 3/7 → 3/7 (provider NPI still missed).

## Phase 14 — Readiness when labels are worded differently

**Done** (2026-12-19): see [phase-14-readiness-new-wordings.md](phase-14-readiness-new-wordings.md).

- Fields by elimination: the only unused labelled value with the shape of the only missing field of that shape
  (engine `VALUE_SHAPE`, confidence 0.6, migration `0012`); labels with a bracketed note; untitled rule results
  need health content.
- Fifth held-out set `final_v5`, frozen first: field recall 0.657 → 0.714 (precision 1.0), checklist items
  49/57 → 49/57, overall readiness status 6/10 → 6/10. The remaining misses are unrecognised or wrongly typed
  documents, not fields. `final_v4` (development, in-sample): overall 3/7 → 6/7.

## Phase 15 — Document type under new titles

**Done** (2026-12-19): see [phase-15-document-type.md](phase-15-document-type.md).

- Rule labels may run on but not into an identifier ("Plan member:" is not the note label "Plan:"); name lines
  (clinic, signature) left out of the similarity text; the heading compared on its own (weight 0.5); `final_v4`
  and `final_v5` added to the examples.
- Leave-one-set-out on development sets `final_v4` + `final_v5`: 31/40 with 5 wrong types → 34/40 with none.
  Held-out `final_v6` (frozen first): 18/19 → 18/19, wrong types 1 → 0, readiness 8/8 → 8/8; the set was too
  easy for this change (mostly typed by rules).

## Phase 16 — End-to-end held-out set `final_v7`

**In progress** (2026-12-19): Hemanth Sai Charagundla writes `final_v7` (unfamiliar titles and labels together)
with the kit in [final-v7-kit/](final-v7-kit/README.md); `scripts/check_eval_set.py` checks the format and works
out every checklist from the expected answers with the readiness rules. Once handed over it is frozen, then
measured before Phases 13–15 (`646f9b1`) and after Phases 13, 14 and 15.

## Phase 17+ — Remaining roadmap items

- Voice: measure with real speakers (including Hindi and Telugu) before relying on it.

Deferred per the roadmap: knowledge graph, predictive workload analytics, cloud deployment.
