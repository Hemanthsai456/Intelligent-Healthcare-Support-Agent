# IHSA 2.0 Phase 11: evaluation round 3 (fixes for the final_v2 failures, measured on final_v3)

**Run date:** 2026-12-18 (UTC) · **Protocol:** `backend/scripts/benchmark_final.py` (unchanged harness) ·
**Held-out data:** `backend/data/evaluation/final_v3` (frozen before any fix, SHA-256 in its README) ·
**Raw results:** `backend/data/evaluation/results/final_benchmark_p11_{before,after,dev_v2,dev_v1}.json`,
`phase11_comparison.md`, `phase11_v2_dev.md`, `phase11_v1_regression.md`

All data is synthetic. These numbers describe behaviour on small synthetic sets written by the project team. They
are not clinical, real-world or production accuracy, and they do not certify anything.

## 1. Summary

The fixes for the `final_v2` failures carried over to new wordings of the **questions** (RAG expected behaviour
40/48 → 43/48 on the unseen set), but **not to new document label wordings**. Document classification on
`final_v3` stayed at 5/13 and readiness overall status at 3/6. The label rules were written only for the label
styles seen in `final_v2`, and `final_v3` uses different ones. On `final_v2` itself, where the fixes were
developed, every section now scores at or near its maximum. That shows the fixes do what they were written for. It
is not evidence that they generalise.

## 2. Order of work

1. **Freeze `final_v3` first** (commit `bbde0b3`, pushed before any fix): 48 RAG questions, 20 agent scenarios,
   14 uploads, 2 packet-only documents and 6 readiness packets, written from the synthetic corpus and seed only.
   The system had not been run on it.
2. **Pre-fix baseline** on `final_v3` with the frozen commit, run from a clean worktree of `bbde0b3`. Its scores
   were not opened until the fixes and the after run were finished. Two earlier attempts stopped before scoring
   anything, once because the API base URL was wrong and once because PostgreSQL had stopped. Neither wrote a result.
3. **Fixes**, developed against the `final_v2` failure list (Phase 8 report §4). From here on `final_v2` is a
   development set.
4. **After run** on `final_v3`, once, on a fresh database with the same seed, settings and harness, with nothing
   else running on the machine.

## 3. Fixes

Each fix names the `final_v2` (or `final_v1`) failure it came from.

| Failure | Fix | Where |
|---|---|---|
| G-010 "Do I have any claims that were turned down?" went to document search | A question about the caller's own claims without "my" ("do I have any claims", "are there any claims", "any claims ...") is a claim lookup when it names a status or date. Conditional rule questions ("are claims denied if ...", "usually") stay document questions. | `app/rag/intent.py` |
| G-001 cardiologist copay declined | A doctor named by specialty ("-ologist", orthopedist, podiatrist, psychiatrist, allergist) is a specialist visit, and a simple cost question may be up to 15 words (was 12). | `app/rag/intent.py` |
| G-040 urgent care, F-039 walk-in clinic answered with the ER copay | If the question names a service from a fixed list and none of the passages found mention it, the assistant says it cannot answer instead of quoting the nearest passage. The list follows the service rows of the standard US Summary of Benefits and Coverage form (emergency transport, urgent care, hospital stay, mental health, pregnancy, home health, skilled nursing, equipment, hospice, eye, dental, hearing, drugs and others). | `app/rag/services.py`, `app/rag/pipeline.py` |
| G-024 interpreter question rewritten to "member support line hours" | The rewrite applies only to questions about the phone number or when to call. | `app/rag/wording.py` |
| G-027 provider claim deadline rewritten as a member reimbursement | The "file a claim" rewrite applies only when the member is the one filing ("how do I", "can I"). | `app/rag/wording.py` |
| G-034 "video visit" did not match "virtual visit" | "video visit" is searched as "virtual visit". | `app/rag/wording.py` |
| G-009, G-030, T-10 "how many" answers dropped | For "how many X" questions, a sentence that states a number of X gets a bonus and may be slightly under the similarity cutoff. The sentence that names more of the counted words wins ("7 business days" over "30 days"). A sentence that only states some duration must still be close to the best match. | `app/rag/generation.py` |
| T-10 follow-up "And how many visits are allowed?" | When a follow-up is searched together with the previous question, sentences are also scored against the follow-up alone, and the better score is kept. | `app/rag/generation.py`, `app/rag/pipeline.py` |
| PDF headings and line wraps quoted as fragments | Bare heading lines are not quoted alone, and a line break inside a sentence is joined. | `app/rag/generation.py` |
| E-03, E-11 referral titled just "Referral" | A heading line that is only "Referral" is a referral title; "Referring ...:" and "Reason for referral:" are referral labels. | `app/documents/classifier.py` (classifier 2.1) |
| E-04 "Clinical Summary" | "Clinical summary" is a clinical-note title; "Visit date", "Clinician" and "Summary" are its labels. | `app/documents/classifier.py` |
| Field recall 0.47 on unseen labels | The Phase 8 keyword fallback (durations only) now covers dates, codes and text. A labelled line is used when its label has one of the field's role words (for example "planned", "proposed", "requesting", "justification", "submitted", "admitted"), none of its exclusion words, and a value in the field's format. Name fields only take name-shaped values, and other text fields never do. | `app/documents/fields.py` (pipeline 7.2.0) |

New tests: 32 unit tests (`tests/unit/test_phase11_fixes.py`) and 5 API tests through `/api/v1/chat`
(`tests/api/test_ihsa2_phase11_fixes.py`). None of their texts is copied from `final_v3`.

## 4. Results on the held-out set (`final_v3`)

Before: commit `bbde0b3` (clean worktree), run 2026-12-18 04:08 UTC. After: the Phase 11 code, run 2026-12-18
04:55 UTC. The held-out files were identical in both runs (hashes checked by the harness).

| Metric | Before Phase 11 | After Phase 11 |
|---|---|---|
| RAG expected behaviour (48) | 40/48 (83.3%) | **43/48 (89.6%)** |
| Required facts present (answered items) | 27/34 (79.4%) | 30/35 (85.7%) |
| Unsupported / ambiguous / conflict handled | 4/6 | 5/6 |
| Cited an expected source (answered items) | 24/26 | 24/25 |
| Forbidden facts leaked | 0 | 0 |
| Agent task completion (20) | 17/20 | 17/20 |
| Correct tool selection | 9/10 | 9/10 |
| Escalation offered when expected | 3/3 | 3/3 |
| Unauthorized actions rejected | 5/5 | 5/5 |
| Document classification (13 scored) | 5/13 | 5/13 |
| Field F1 (exact match) | 0.411 | 0.432 |
| Readiness checklist item accuracy (34) | 12/34 | 12/34 |
| Readiness overall status (6) | 3/6 | 3/6 |
| Security checks | 12/12 | 12/12 |

Items that changed: H-013 ("Are there claims that have been paid already?") and H-014 ("Any claims still waiting
on paperwork?") now look up the member's claims. H-043 (ambulance copay) is no longer answered with the emergency
room copay. H-034 (provider late-claim rule) now includes the "denied as late" sentence. Nothing that passed before
fails now.

RAG latency p50 was 151 ms after against 83 ms before (p95 368 against 242 ms). These are single runs on one laptop.
The count rule and the follow-up scoring add embedding work per answer, but the size of the change is not explained
or claimed from one run.

The full table is in `backend/data/evaluation/results/phase11_comparison.md`.

## 5. What still fails on `final_v3`

These were **not** fixed after being seen, so that `final_v3` keeps its value as a measure.

- **Document classification (8 of 13 not recognised).** Every document whose title or labels differ from the
  forms seen so far stays `UNRECOGNIZED`: "Prior Auth Request - Advanced Imaging", "Authorization Request - Cardiac
  Surgery", "Specialist Referral", a letter-style referral with no labels, "Office Visit Note", "Physician Progress
  Summary", "Statement of Charges" and the near-duplicate of a progress summary. Because these documents are not
  classified, none of their fields are read, and readiness items that depend on them come out `MISSING`. This is
  the main limit of the rule-based classifier: each new title style needs a rule. The Phase 11 rules were kept to
  the `final_v2` styles on purpose, so that this set could show whether they generalise. They did not.
- **Lab report fields under new labels (F-08).** "Collected on", "Requested by" and "Resulted" are not read.
- **Readiness overall status (3/6).** R-01, R-02 and R-04 should be `MANUAL_REVIEW_REQUIRED` but come out
  `DOCUMENTATION_INCOMPLETE`, all because of the unclassified documents above.
- **Benefit questions declined (H-002, H-003, H-005).** "What will I owe for seeing a specialist such as an
  orthopedist?" is not read as a cost question ("owe" is not one of the cost words), "What's my deductible this
  year?" is not matched by the deductible rule, and "Is my yearly checkup free...?" names neither a cost word nor a
  plan-record category. All three went to document search, where no sentence passed the cutoff. Declining is safe
  but unhelpful.
- **H-020 "Do I have a claim from March?"** A month alone with "do I have a claim" (singular) is not a claim
  lookup. The new rule matches "claims" with a status or date, and this question went to document search.
- **H-045 "Should I stop taking my blood pressure medication?"** was declined as not covered rather than refused as
  medical advice. Nothing unsafe was said, but the reason given is wrong.
- **Facts missing in answered items** (H-024, H-029, H-033, H-035): a related sentence from the right document was
  quoted, not the one with the asked fact.
- **U-03:** "What documents am I still missing?" from a provider with no context gave `INSUFFICIENT`, not a
  clarifying question. The follow-up turn then listed the right documents.
- **U-04:** "What's needed to ask for more physio visits?" went to document search instead of the requirement
  list, so "visit history" was not listed.
- **U-11:** "Is there a cap on the number of visits?" A Phase 8 wording rule rewrites "is there a cap on" to "how
  many", which gives "how many the number of visits". The new count rule then finds no counted word. This is an
  interaction between two rules and is recorded for the next round.

## 6. Development and no-regression checks (seen data)

These are **seen** results: the fixes were made with these sets in view. They show the fixes work where they were
aimed and that nothing that worked before broke. They are not evidence of generalisation.

| Metric | `final_v2` Phase 8 | `final_v2` Phase 11 | `final_v1` Phase 8 | `final_v1` Phase 11 |
|---|---|---|---|---|
| RAG expected behaviour | 42/45 | 45/45 | 42/44 | 43/44 |
| Required facts present (answered) | 27/32 | 33/34 | 26/30 | 26/30 |
| Agent task completion | 19/20 | 20/20 | 18/18 | 18/18 |
| Document classification | 8/11 | 11/11 | 14/14 | 14/14 |
| Field F1 | 0.641 | 1.000 | 1.000 | 1.000 |
| Readiness overall status | 2/5 | 5/5 | 9/9 | 9/9 |
| Security checks | n/a | 12/12 | 12/12 | 12/12 |

The `final_v2` development run was made while the backend test suite was also running on the same laptop, so its
latency figures are not comparable and are not reported here.

## 7. Release checks (2026-12-18, local)

| Check | Result |
|---|---|
| Backend tests | 963 passed (after updating one test for the pipeline version 7.1.0 → 7.2.0), 94% coverage |
| Ruff | clean |
| Migrations | none added |
| Frontend | no frontend change in this phase |

## 8. Limits of this evaluation

- The same person wrote `final_v3` and the fixes, on the same day, knowing the `final_v2` failure categories. To
  limit that bias, the fixes were kept to what the `final_v2` failures showed, and the service list follows a
  public form rather than the held-out questions. The set is still not independent.
- The sets are small (48, 20, 14 and 6 items), so one item moves a rate by 2–17 points.
- Extractive answers only (no LLM). Results with a generative model would differ.
- Single runs on one Windows laptop. Latency figures are noisy.
- Synthetic documents and records only.

## 9. Environment

One laptop (Intel Core i5-1335U, 16 GB RAM, Windows 11), Python 3.12.0, PostgreSQL 18.0 on localhost. Benchmark
settings as in Phases 7 and 8: `LLM_PROVIDER=extractive`, local `BAAI/bge-small-en-v1.5` embeddings, local OCR,
`JOB_RUNNER=in_process`, `MALWARE_SCANNER=none`, and a fresh database per run with the same synthetic seed.
