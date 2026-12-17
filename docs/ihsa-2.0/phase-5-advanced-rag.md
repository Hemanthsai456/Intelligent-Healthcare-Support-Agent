# IHSA 2.0 — Phase 5: Advanced RAG (reranking, query rewriting, version-aware retrieval, policy changes)

Status: **implemented** (2026-12-17). Synthetic prototype, self-authored documents and evaluation sets. All numbers
below come from the scripts named next to them, on one local CPU; none are claims about real-world accuracy.

## Summary

| Item | Outcome |
|---|---|
| Held-out evaluation set | `data/evaluation/rag_eval_v2_heldout.jsonl`, 54 items, written before any Phase 5 change, never used to choose a setting |
| Cross-encoder reranking | Built and benchmarked; **not adopted** (`RAG_RERANKER=none` by default). It did not beat the hybrid order on this corpus and adds ~1 s per question |
| Query rewriting | Adopted: abbreviations, misspellings, conversational follow-ups. The original question is kept and shown to the user |
| Metadata filters and versions | Adopted: document type and an "as of" date in retrieval; a filtered search screen that labels versions, effective dates and weak matches |
| Policy change comparison | Prototype: imaging guide v1.0 → v2.0, changed statements, affected documentation requirements, count of checklists to look at again; for a person to review |
| HyDE | Not built (optional in the plan): a hypothetical answer would need a language model in the default offline mode, and retrieval recall is already 100% on both sets |

## 1. Held-out evaluation set and protocol

`rag_eval_v1.jsonl` (131 items) was used to build and tune the assistant in earlier phases, so it is the
**calibration** set here. For Phase 5 a second set was written first and then frozen:

| Category | Items | What it tests |
|---|---|---|
| paraphrase | 10 | the same question in other words |
| misspelling | 8 | "specailist", "emergancy", "apeal" |
| abbreviation | 8 | PCP, ER, OOP, EOB, PA, CABG |
| follow-up | 6 | "and for the ER?" after an earlier question (the item carries the earlier user turns) |
| version | 4 | the current imaging-guide rules, not the superseded ones |
| near-miss | 11 | close to a covered topic but not answered by the documents (must say so) |
| access-boundary | 3 | a member asking about internal or other-plan content |
| multi-passage | 4 | answer needs two passages |

Protocol: the baseline was measured on both sets before any change
(`results/*_pre_phase5.{md,json}`). Settings were chosen on the calibration set only. The held-out set
was run three times during development (baseline; once midway; final) and its labels were never edited. One
change was influenced by reading held-out mismatches midway: passing the rewritten search text to the
extractive generator (§3). That change is general (the generator ranks sentences by similarity, so it needs
the same wording that found the passages) and it changed nothing on the calibration set, but the held-out
improvement is not fully "blind" because of it.

Two held-out items (HO-023, HO-034) are answered through the requirements tool (TOOL) where the label expects
a document answer. That is a grounded path and arguably correct, but the labels stay frozen, so they count as
mismatches.

## 2. Reranking: built, measured, not adopted

`app/rag/rerank.py`: an optional cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`, ONNX via fastembed,
Apache-2.0, ~80 MB, downloaded once into `backend/.local/models`, git-ignored) that re-scores the top
`RAG_RERANK_CANDIDATES` (20) active candidates. It returns no scores on any failure, and the pipeline then keeps
the hybrid order. `scripts/benchmark_retrieval.py` compares both orders on both sets (threshold for a rerank gate
chosen on calibration only) and writes `results/retrieval_benchmark_v1.{md,json}`.

Final run (with query rewriting in place):

| Held-out set | Hybrid (kept) | Reranked |
|---|---|---|
| Recall@5 | 100.0% (40/40) | 100.0% (40/40) |
| MRR@5 | 1.000 | 0.988 |
| Precision@5 | 0.665 | 0.555 |
| Answerable items passing the evidence gate | 97.5% (39/40) | 90.0% (36/40) |
| Unanswerable items passing the gate (lower is better) | 63.6% (7/11) | 45.5% (5/11) |
| Added latency, p50 | — | +1050 ms |

The calibration set shows the same pattern (MRR 0.985 → 0.975, precision 0.529 → 0.499). Reranking lets fewer
unanswerable questions through, but it also loses answerable ones and costs about a second per question.
Earlier offline variants (fusing hybrid and rerank ranks; requiring both scores) did no better. **Decision:**
keep the hybrid order; the reranker stays available behind `RAG_RERANKER=cross-encoder` for a larger or
different corpus where it may help. Tests run with `RAG_RERANKER=none`.

## 3. Query rewriting

`app/rag/query.py`, called once per question by `pipeline.retrieval_query(db, ctx)`. It produces the
**search text**; the person's own words are still what a language model answers and what is stored. The steps:

1. **Follow-ups.** A short question that leans on the previous turn ("and for the ER?", "how fast do they
   respond?", "what about out-of-network?") is searched together with the previous user question.
2. **Abbreviations.** A fixed table (PCP, ER/ED, OOP, OON, INN, EOB, PA, CABG, Rx, max, appt, doc/docs). The
   expansion is added next to the abbreviation, never in place of it. "PA" and "ER" match only in capitals, so "pa"
   or "er" in ordinary text are untouched.
3. **Spelling.** A word is corrected only if it is at least 5 letters, not in the documents the caller may read,
   and not a known English word (the embedding model's own tokenizer vocabulary, ~22,000 whole words, plus a short
   common-word list). It must also be one edit from exactly one document word (two edits for 8+ letters) with the
   same first letter. This guards against turning real words into document words: an earlier draft changed
   "dental" → "denial", "charge" → "change" and "there" → "these", all found on the calibration set and fixed
   before the final runs. Unknown words with nothing close ("chiropractic") are left alone, so an uncovered topic
   still finds nothing.
4. The existing plain-words table (Phase 4 of 1.0) runs last.

The changes are returned with the result (`PipelineResult.query_changes`). The agent trace shows them on the
"Searched the plan documents" step ("search wording adjusted: apeal → appeal"), and the search screen lists them.
The extractive generator (`selects_by_similarity = True`) receives the search text, because it chooses sentences
by similarity to it. A language-model generator receives the person's question.

## 4. Metadata filters and version-aware retrieval

* `retrieval.search(..., filters=SearchFilters(document_types=..., as_of=...))`. Both filters are applied in the
  same SQL as the access filters, before scoring. Documents whose effective date is **after** the "as of" date
  (default today) are never candidates, so a future version cannot answer today's question.
* The assistant still answers only from ACTIVE versions (`evidence.assess`). Stale-source rate stayed 0 on both sets.
* `GET /api/v1/knowledge/search?q=&document_type=&as_of=&include_superseded=`: passage search under the
  same access rule as the assistant. Each hit carries version, effective date, whether it is the version in effect
  on that date, whether it is superseded, section, page and a "weak match" flag (below the 0.70 answer threshold).
  Superseded versions appear only for roles with `policy_changes:read` and only when asked. Members never see
  them. Audited as `KNOWLEDGE_SEARCHED` with the result count, type filter and whether the wording was adjusted,
  never the query text.
* UI: **Plan documents** has a search form (words, document type, "rules in effect on" date). Results show the
  version and effective date and badge "Older version" and "Weak match". Only current documents open in the reader.

Plan and audience filters were already enforced for every search (Phase 4 of 1.0); they are not user-selectable
filters, because a person may only ever search their own scope.

## 5. Policy change comparison (prototype)

`app/rag/policy_diff.py` (pure functions) and `knowledge_service.compare_versions`:

* Sections of the two versions are matched by heading, ignoring a version label in the heading ("Guide (Version
  1.0)" = "Guide (Version 2.0)"). Within a section, statements (sentences and list items) are aligned with
  difflib. A removed statement is paired with the most similar added one when they are at least 50% alike,
  giving REWORDED. Otherwise they count as REMOVED and ADDED.
* **Requirement impact:** each active documentation requirement built from that document is located by its source
  phrase. The result is NEW_IN_VERSION (phrase not in the older version), IN_CHANGED_SECTION, UNCHANGED or
  NOT_FOUND_IN_NEW_VERSION.
* **Checklists to look at again:** the number of readiness checklists built from the older version (a provider
  sees only their organization's) times the affected requirements.
* `GET /api/v1/knowledge/versions` and `GET /api/v1/knowledge/versions/{document_key}/compare?from_version=&to_version=`,
  permission `policy_changes:read` (provider, support agent, admin). Audited as `POLICY_VERSIONS_COMPARED` with
  versions and counts.
* UI: **Policy changes** screen. Choose a document, pick two versions, see requirements to re-check and the
  changed statements (struck-through old text, highlighted new text).

On the imaging guide v1.0 → v2.0 it finds every planted change: four → six weeks of conservative therapy,
5 → 7 business days, the 10-digit provider identifier, the SYN-M-000000 member-number format, the new referral
letter and rationale requirements, and the new "What happens after submission" section.

**Limits, stated in the response and on screen:** the comparison is lexical. A reworded sentence with the same
meaning still shows as a change, and changes in tables or images are not seen. It lists changes; it does not decide
what they mean, does not mark any checklist out of date, and changes nothing. Requirement sets are still
maintained by hand when a policy changes.

## 6. Results (before → after, same protocol)

Held-out set (`results/rag_eval_v2_heldout_extractive_pre_phase5.md` → `rag_eval_v2_heldout_extractive.md`):

| Metric | Before | After |
|---|---|---|
| Expected behavior matched | 66.7% (36/54) | **77.8% (42/54)** |
| Retrieval recall@5 | 97.6% (40/41) | 100.0% (41/41) |
| MRR@5 | 0.951 | 1.000 |
| Precision@5 | 0.576 | 0.659 |
| Required facts present | 66.7% (22/33) | 69.2% (27/39) |
| Answers citing an expected source | 96.2% (25/26) | 100.0% (32/32) |
| Stale-source rate | 0/31 | 0/37 |
| Unsupported answers (near-miss + access items answered) | 41.7% (5/12) | 41.7% (5/12) — **unchanged** |
| Forbidden sources cited / unauthorized candidates | 0 / 0 | 0 / 0 |

By category: follow-up 2/6 → 6/6, misspelling 5/8 → 7/8; paraphrase (8/10), abbreviation (6/8), version (2/4),
near-miss (7/11), access-boundary (2/3) and multi-passage (4/4) did not change.

Calibration set (`rag_eval_v1_extractive_pre_phase5.md` → `rag_eval_v1_extractive.md`): no regression. Behavior
119/131, recall 100%, MRR 0.986, facts 70/84, unsupported 4/23 are all unchanged; precision@5 is 0.528 → 0.525.

Latency in these reports (p50 270 → 82 ms held-out) is **not comparable** between runs. The baseline runs were
made while other work was running on the same machine, and Phase 5 does not make retrieval faster. Query rewriting
itself adds well under a millisecond after the per-scope vocabulary is cached (5 minutes).

### What is still weak

* **Near-miss questions** remain the main problem: 5 of 12 such questions are still answered from a related
  passage (for example "allergy shots" answered from the imaging guide at similarity 0.86). Neither the reranker nor
  rewriting fixes this. A topic-term check (refuse when the question's key noun appears in no permitted document)
  was considered and not built: it is a heuristic that would need its own calibration and held-out set.
* The extractive generator often quotes the right passage without the specific required fact (facts 69%). A
  language-model generator (`LLM_PROVIDER=anthropic`) is expected to do better but was not measured here (no
  network calls in evaluation).
* Two version items still fail. One is answered via the requirements tool (label mismatch), and one finds the
  right document below the sentence threshold.

## Files

`app/rag/query.py`, `app/rag/rerank.py`, `app/rag/policy_diff.py`, `app/rag/retrieval.py` (filters),
`app/rag/pipeline.py` (rewrite wiring, `query_changes`), `app/agent/trace.py`, `app/services/knowledge_service.py`,
`app/api/v1/routes/knowledge.py`, `app/schemas/knowledge.py`, `app/authz/permissions.py` (`policy_changes:read`),
`app/core/config.py` (`RAG_RERANKER`, `RAG_RERANK_MODEL`, `RAG_RERANK_CANDIDATES`),
`scripts/evaluate_rag.py` (`--dataset`, `--tag`, history, new metrics), `scripts/benchmark_retrieval.py`;
frontend `pages/PolicyChangesPage.tsx`, `pages/PlanDocumentsPage.tsx` (search).
Tests: `tests/unit/test_query_and_policy_diff.py`, `tests/api/test_knowledge_versions.py`,
`frontend/src/pages/policy-changes.test.tsx`.

## How to reproduce

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.evaluate_rag                       # calibration set
.\.venv\Scripts\python.exe -m scripts.evaluate_rag --dataset data/evaluation/rag_eval_v2_heldout.jsonl
.\.venv\Scripts\python.exe -m scripts.benchmark_retrieval                # needs the cross-encoder model (~80 MB)
```
