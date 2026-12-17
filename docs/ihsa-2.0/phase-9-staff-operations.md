# IHSA 2.0 Phase 9: staff operations — handoff summaries, similar cases and operations analytics

**Date:** 2026-12-18 · **Roadmap:** §3.8 (healthcare operations intelligence and human-support analytics) and
§3.9 (case summarization "if every statement is source-linked") · All data is synthetic.

Phase 9 gives support staff three aids. None of them decides anything:

1. a **handoff summary** of a case, built only from stored records, with a source on every statement;
2. **possibly related cases**, for review only, with the reason for each suggestion;
3. **support and document operations analytics** for administrators, with sample sizes and limitations.

The fixes for the remaining `final_v2` failures (Phase 8 report §4) were planned to come first. They move to the
evaluation phase, where a new held-out set (`final_v3`) can measure them; fixing them now with no fresh test set
would leave nothing honest to report.

## 1. Handoff summary

`GET /api/v1/support-cases/{id}/handoff` · `app/cases/handoff.py` · shown in the case panel as
"Handoff summary (from records, with sources)".

**What it contains.** Fixed sentence templates filled from records. No language model is involved and nothing is
inferred.

| Section | Built from |
|---|---|
| Why they asked for help | the case (category, reason, submitted summary) and the requester's last 3 messages before the case |
| What the assistant already did | the last 4 assistant answers: lookups and their result, cited documents (title, version, section, page, excerpt), low-confidence evidence, the case offer |
| Claim records | the linked claim, claim numbers the requester wrote, and claims the assistant looked up, **re-read from the database and limited to the requester's own claims** |
| Readiness checklist | the linked checklist's counts and review state, and each missing, unreadable or manual-review item with its evidence page and quote |
| Linked documents | each file's analysis status, detected type and quality, and whether it was deleted or has expired |
| Case history | every event, with the actor and any note |
| Worth checking | gaps visible in the records (no conversation linked; a claim inquiry with no claim; no documents on a document case; answers that were not confident) |

**Guarantees, each tested:**

- Every statement has at least one source. The schema rejects a statement without one (`min_length=1`), and the
  builder drops any statement that has none.
- Message and lookup sources point at messages of the linked conversation.
- A claim number that names another member's claim never appears, even when it is planted in a stored record or
  written in the summary.
- Only the **assigned agent** can open it, the same rule as the conversation excerpt. The queue, other agents,
  admins and the requester get 404, and the refusal is audited as `ACCESS_DENIED`.
- Each view is audited as `SUPPORT_CASE_HANDOFF_VIEWED`, recording only the number of statements.
- It loads only when the agent opens it.

**Limits.** The sentences are templates, so they read mechanically. Statuses are copied, not explained. The summary
reflects the records when it was built and does not refresh by itself.

## 2. Possibly related cases

`GET /api/v1/support-cases/{id}/similar` · `app/cases/similar.py` · shown in the case panel as "Possibly related
cases".

**How it works.** Each case is compared with the cases the viewer can already see: an agent's own cases and the
open queue, or all case metadata for an admin. The comparison covers the 300 most recent such cases. The score is
made of three parts:

- the cosine similarity of the summaries' local embeddings (`BAAI/bge-small-en-v1.5`, with the chat template text
  removed);
- plus the keyword overlap (Jaccard, with stop words removed and plurals reduced);
- plus 0.10 when both cases name the same claim or procedure.

At most 3 suggestions at or above 0.80 are shown. Each comes with its reasons: similar wording, a shared claim,
the same category, and shared words. Nothing is merged, linked or changed. Members cannot call it. Each view is
audited with counts only.

**Evaluation.** The labelled synthetic sets are in `backend/data/evaluation/similar_cases/`:

- `dev.json`: 28 cases, used to choose the settings;
- `test.json`: 32 cases, held out, written and hashed before any scoring.

Every case is used once as the target. Each method's threshold was chosen by the best F1 on `dev`, then `test`
was scored once (`scripts/evaluate_similar_cases.py`; results in `backend/data/evaluation/results/similar_cases_*.json`).

| Method (threshold from dev) | Dev precision | Dev recall | Test precision | Test recall | Test: quiet on unrelated |
|---|---|---|---|---|---|
| Keyword overlap only (0.15) | 14/14 | 14/26 | 10/14 (71%) | 10/28 (36%) | 10/10 |
| Embeddings only (0.72) | 19/35 | 19/26 | 10/25 (40%) | 10/28 (36%) | 6/10 |
| **Hybrid, used (0.80)** | 24/30 | 24/26 | **17/29 (59%)** | **17/28 (61%)** | 8/10 |

Precision is the share of shown suggestions that were related. Recall is the share of related cases that were
shown, counting at most 3 per target. "Quiet" is the share of cases with no related case that got no suggestion.

**Reading these results.**

- The hybrid finds clearly more related cases than either baseline on the held-out set: 61% recall against 36%.
- About 4 in 10 of its suggestions are wrong.
- It did much worse on `test` than on `dev` (precision 59% against 80%), so the threshold fits the dev set better
  than new cases.
- The local embedding model on its own separates these short summaries poorly: related and unrelated pairs overlap in the 0.70–0.80 range, and no pair reached 0.82 on dev.

This is why the feature is labelled "for review only" and shows its reasons. A stronger model, or more labelled
data, is future work.

**Limits.** The sets are small (60 cases) and synthetic, and were written by the team that wrote the scoring
code. Related pairs that share a claim number here are always related; real data would include unrelated cases
about the same claim. Embeddings are cached in the API process, not stored.

## 3. Support and document operations analytics

`GET /api/v1/admin/support-operations?from=&to=` (admin `metrics:read`) · `app/services/operations_analytics.py` ·
Admin dashboard → "Support operations".

| Block | Measures |
|---|---|
| Backlog ageing (now) | open cases by age since creation (under 1 day … over 14 days), oldest open case, cases not updated for 3+ days, unassigned count |
| Workload by agent (now) | each active agent's open cases by status and their oldest case; staff display names only |
| Timing (period) | hours to first assignment and to resolution (median and 90th percentile, overall and by category), cases reopened after resolution |
| Document processing (period) | failure, unreadable-page, poor-quality and same-text rates; processing time for text-layer and OCR documents; open and resolved field reviews; checklist items sent to manual review |
| Avoidable rework (period) | the same file uploaded again by the same user, questions asked again by the same user, requesters with several cases in one category, claims with more than one case |

Every figure is a database aggregate. A median or percentile over fewer than 3 records is withheld: it is shown
as "—" with its sample size, never as 0. The response and the page list the limitations: synthetic volumes, the
difference between snapshot and period figures, rework patterns that may be legitimate, and no forecasting. Viewing
the page is audited (`ADMIN_METRICS_VIEWED`, resource `support_operations`).

The figures were checked against hand-computed values on dated test records. For example, from assignment times of
2, 4 and 6 hours, the API returns a median of 4.0 and a 90th percentile of 5.6. Snapshot figures were checked
before and after adding a 10-day-old case.

## 4. Tests and checks (2026-12-18, local)

| Check | Result |
|---|---|
| New backend tests | 12 API tests (`tests/api/test_ihsa2_phase9_staff.py`), 8 unit tests (`tests/unit/test_phase9_staff.py`) |
| Backend suite | 875 passed, 95% line coverage; ruff and `alembic check` clean, no migration |
| Frontend | 148 tests passed (3 new); type check, lint and build clean; npm audit 0 vulnerabilities |
| Browser suite (Playwright, Chrome) | 5/5 on a new database. Step 8 now opens the handoff summary, checks that every statement has a source and none states an approval, opens the related cases, finds the handoff view in the audit log and checks the agent's workload on the operations tab. axe-core found 0 WCAG 2.1 A/AA violations on these screens. |

Writing the browser test found one gap, now fixed: a case created from "I'd like a person to look at claim
SYN-CLM-…" did not show that claim, because the assistant had not looked it up. Claim numbers the requester writes
are now read too, still limited to their own claims.

## 5. What is not done

- The `final_v2` failures from Phase 8: to be measured on `final_v3` in the evaluation phase.
- The explainability view, private object storage with short-lived links, the PII detection helper, CI migration
  checks and a verified Docker build: still on the roadmap (see `upgrade-plan.md`).
- The similar-case embeddings are not persisted, and the comparison is capped at 300 cases. A persisted vector
  column would be needed at larger volumes.
