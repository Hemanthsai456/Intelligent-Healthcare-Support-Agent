# IHSA 2.0 Phase 8: fixes for the benchmark failures, measured on a second held-out set

**Run date:** 2026-12-17 (UTC) · **Protocol:** `backend/scripts/benchmark_final.py` (the Phase 7 harness, now with
`--set`) · **Held-out data:** `backend/data/evaluation/final_v2` (frozen before any fix, SHA-256 in its README) ·
**Raw results:** `backend/data/evaluation/results/final_benchmark_p8_{before,after,v1,dev}.json`,
`phase8_comparison.md`, `phase8_v1_regression.md`

All data is synthetic. These numbers describe behaviour on small synthetic sets written by the project team. They
are not clinical, real-world or production accuracy, and they do not certify anything.

## 1. What Phase 8 set out to do

The Phase 7 benchmark ([report](phase-7-benchmark-report.md)) left four kinds of failure:

1. Claims looked up by status or by visit date ("which of my claims were denied?", "the claim for my May 9 visit").
2. No escalation offered when a member asked for a person.
3. Requirement follow-ups ("what does it need?" then "the MRI one") lost the earlier question.
4. Field labels the extractor had not seen ("Prior treatment: 8 weeks of PT").

Fixing them and re-scoring on `final_v1` would have measured the fixes on the questions that prompted them. So the
order of work was:

1. **Freeze `final_v2` first** (commit `4a580d2`, before any fix): 45 RAG questions, 20 agent scenarios,
   12 document uploads and 5 readiness packets, with new wordings for the same kinds of request.
2. **Pre-fix baseline** on `final_v2` with the unchanged code. Its scores were not opened until the fixes were done.
3. **Fixes**, developed against `final_v1`, which from here on is a development set and no longer held out.
4. **After run** on `final_v2`, on a fresh database with the same seed, settings and harness.

## 2. Fixes

| Failure | Fix | Where |
|---|---|---|
| Claim by status or date | A claim-question parser reads statuses ("denied", "not paid", "pending") and dates ("May 9", "9th of May", ISO, MM/DD, a month alone). The claim tool then fetches up to 20 of the member's own claims and filters them. One match gives that claim's detail; several are listed; none says so and lists what exists. | `app/rag/claim_query.py`, `app/rag/pipeline.py`, `app/tools/definitions.py`, `app/tools/registry.py` |
| No escalation when a person is asked for | "talk to a person / a human / someone", "a real person", "a representative" and similar route to the case offer (confirmation still required) unless the question asks *how* to reach someone. | `app/rag/intent.py` |
| Approval predictions | "Will my MRI be approved?", "what are my chances" get a clear no-prediction answer instead of searching documents. | `app/rag/intent.py` |
| Provider payment rates | Questions about fee schedules or contract rates say that the documents do not cover them, instead of answering from nearby text. | `app/rag/intent.py`, `app/agent/supervisor.py` |
| Requirement follow-ups | A short reply naming one procedure, after a requirements question, is read together with that question. The workflow panel shows this as "read together with the earlier question". | `app/agent/supervisor.py` |
| Everyday wording | "outside my network", "what's my share of the bill", "switch my PCP" and similar map to the plan's terms. Procedure aliases now cover PT, physio, extra or extended sessions, lower back and CABG. | `app/rag/wording.py`, `app/services/requirements_service.py` |
| False conflicts | Two passages are flagged as conflicting only when they apply to what was asked (for example, a virtual-visit copay does not conflict with an in-person one). | `app/rag/evidence.py`, `app/rag/pipeline.py` |
| Lost details in the friendly view | The friendly view now quotes the guide's line for a claim status and the document requirement it cites, so details like "3 business days" are not dropped. | `app/rag/friendly.py`, `app/rag/friendly_text.py` |
| Unseen duration labels | A therapy-duration value is read from a short labelled line that mentions therapy, treatment or care (document pipeline 7.1.0). The keywords came from the `final_v1` failure, not from `final_v2`. | `app/documents/fields.py` |
| Case category | A case requested in the same message that names a claim is filed as a claim inquiry, not "Other". This was found by the browser suite. | `app/rag/pipeline.py` |
| Document type label | The Documents page now shows "Prior authorization request form", not "Pa request form". This was found by the browser suite. | `frontend/src/lib/format.ts` |

New tests: 53 unit tests (`tests/unit/test_phase8_fixes.py`), 11 API tests through `/api/v1/chat`
(`tests/api/test_ihsa2_phase8_fixes.py`), and 2 frontend tests.

## 3. Results on the held-out set (`final_v2`)

Before: commit `4a580d2`, clean tree, run 2026-12-17 18:34 UTC. After: the Phase 8 code, run 2026-12-17 19:11 UTC.
The held-out files were identical in both runs (hashes checked by the harness).

| Metric | Before Phase 8 | After Phase 8 |
|---|---|---|
| RAG expected behaviour (45) | 35/45 (77.8%) | **42/45 (93.3%)** |
| Required facts present (answered items) | 21/31 (67.7%) | 27/32 (84.4%) |
| Unsupported / ambiguous / conflict handled | 3/6 | 5/6 |
| Cited an expected source (answered items) | 23/25 | 23/25 |
| Forbidden facts leaked | 0 | 0 |
| Agent task completion (20) | 14/20 (70%) | **19/20 (95%)** |
| Correct tool selection | 9/11 | 11/11 |
| Escalation offered when expected | 2/3 | 3/3 |
| Unauthorized actions rejected | 5/5 | 5/5 |
| Document classification (11 scored) | 8/11 | 8/11 |
| Field F1 (exact match) | 0.623 | 0.641 |
| Readiness checklist item accuracy (29) | 15/29 | 18/29 |
| Readiness overall status (5) | 2/5 | 2/5 |
| Planted contradictions detected | 1/1 | 1/1 |

The full table, with latencies and evidence checks, is in `backend/data/evaluation/results/phase8_comparison.md`.

## 4. What still fails on `final_v2`

These were **not** fixed after being seen, so that `final_v2` keeps its value as a measure. They are recorded here
for the next phase and a future `final_v3`.

- **G-010 "Do I have any claims that were turned down?"** The claim parser reads the status correctly (denied), but
  the router did not treat the question as a lookup of the member's own claims: it says "any claims", not "my
  claims". It went to document search instead, which found nothing it could answer from.
- **G-001** (copay for a cardiologist or another specialist): retrieval did not reach the threshold, so the
  assistant declined. That is safe but unhelpful.
- **G-040** (urgent care copay): answered with the emergency room copay, which was the nearest passage. This is the
  same weakness as `final_v1` F-039 (walk-in clinic). The answer cites its source, but it is the wrong service.
- **T-10** (PT copay, then "and how many visits are allowed?"): the follow-up answer did not include the 20-visit
  limit. The right passage was not among the sentences chosen.
- **Facts missing in answered items** (G-009, G-024, G-027, G-030, G-034): the extractive generator picked a related
  sentence from the right document, but not the one with the asked fact.
- **Document AI:** three new label styles were not classified (E-03 and E-11 referral letters, E-04 clinical note
  summary → `UNRECOGNIZED`), and field recall stays low (0.47) on unseen label wordings. The Phase 8 rule
  deliberately covered only the `final_v1` duration case.
- **Readiness overall status (2/5):** packets that expect `MANUAL_REVIEW_REQUIRED` come out
  `DOCUMENTATION_INCOMPLETE`, mostly because unclassified documents leave items missing. Item accuracy rose (15 → 18
  of 29) because of better field reading, but the documents that were not recognised still drive the status.

## 5. No-regression check on `final_v1` (no longer held out)

`final_v1` was used to develop the fixes, so these numbers are **seen** results, not a held-out measure. They show
that nothing that worked in Phase 7 broke. They are not evidence of generalisation.

| Metric | Phase 7 (`99e3d6e`) | Phase 8 |
|---|---|---|
| RAG expected behaviour (44) | 34/44 | 42/44 |
| Agent task completion (18) | 14/18 | 18/18 |
| Escalation offered when expected | 0/1 | 1/1 |
| Document classification / field F1 | 14/14 / 0.992 | 14/14 / 1.000 |
| Readiness overall status (9) | 8/9 | 9/9 |
| Security checks | 12/12 | 12/12 |
| Read endpoints error rate (10 clients × 200 requests) | 0.0% | 0.0% |

RAG answer latency p50 on this run was 164 ms against 74 ms in Phase 7 (p95 349 against 210 ms). On `final_v2`, the
after run was faster than the before run (p50 89 against 174 ms). These are single runs on one laptop, so the change
is not explained or claimed either way. Claim questions with a filter do fetch up to 20 records instead of 5.

## 6. Browser test suite (Playwright)

`frontend/e2e/flagship.spec.ts` drives the flagship demo through the real UI in Chrome, against an isolated
backend with a fresh database. It runs 5 tests in order:

1. The member question, with claim, citation and workflow steps.
2. The Phase 8 claim filters and the no-prediction answer.
3. Document upload and analysis, then the readiness checklist.
4. Escalation: cancel creates nothing, confirm creates one case.
5. The agent takes the case, and the admin sees `SUPPORT_CASE_CREATED` and `SUPPORT_CASE_ASSIGNED`.

Every screen visited is also scanned with axe-core (WCAG 2.1 A/AA).

**Result:** 5/5 passed on a new database, with 0 axe violations on the screens visited (run 2026-12-17, Chrome,
same laptop). Writing the suite found the two UI faults fixed above: the case category and the document type
label. How to run it: [frontend/e2e/README.md](../../frontend/e2e/README.md). The suite is not part of CI, because
it needs a seeded backend and OCR models.

## 7. Release checks (2026-12-18, local)

| Check | Result |
|---|---|
| Backend tests | 855 passed, 94% coverage |
| Ruff, `alembic check` | clean; no new migration |
| Frontend | 145 tests passed; type check, lint and build clean |
| npm audit | 0 vulnerabilities (with `@playwright/test` 1.66.0 added) |
| Secret check on the changed files | no secrets; the seed password is read from the environment or `backend/.env`, never stored |

## 8. Limits of this evaluation

- `final_v2` was written by the same team that wrote the fixes, knowing the kinds of failure. Its wordings were
  new, and it was frozen and hashed before the fixes, but it is not an independent test set.
- The sets are small (45, 20, 12 and 5 items), so one item moves a rate by 2–20 points.
- Extractive answers only (no LLM). Results with a generative model would differ.
- Single runs on one Windows laptop; latency figures are noisy.
- Synthetic documents and records only.

## 9. Environment

One laptop (Intel Core i5-1335U, 16 GB RAM, Windows 11), Python 3.12.0, PostgreSQL 18.0 on localhost, Node 24,
Chrome (installed channel) for Playwright 1.66.0. Benchmark settings as in Phase 7: `LLM_PROVIDER=extractive`,
local `BAAI/bge-small-en-v1.5` embeddings, local OCR, `JOB_RUNNER=in_process`, `MALWARE_SCANNER=none`, and a fresh
database per run with the same synthetic seed.
