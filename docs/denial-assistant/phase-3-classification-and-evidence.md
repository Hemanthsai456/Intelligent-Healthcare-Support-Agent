# Denial Explanation Assistant, Phase 3: denial classification and hybrid RAG

Date: 2026-12-30. Built on commit `d571b6b` plus Phase 2. Synthetic data only; not an Evernorth product.

For a notice that Phase 2 has read, IHSA now sorts the stated reasons into categories, works out which plan and policy
version apply, finds the matching policy text and stores a structured evidence package. **It does not explain the
denial to the customer, say whether it is right, or suggest an appeal.** The explanation is Phase 4.

## 1. Audit: reused, extended, created

| Part | What was done |
|---|---|
| FastEmbed `BAAI/bge-small-en-v1.5` (384), PostgreSQL full text, reciprocal rank fusion, ingestion, access rules, audit log | Reused |
| `knowledge_documents` | Extended: `expiration_date`, `policy_identifier`, `collection` (migration `0014`) |
| Ingestion | Extended: a second collection, forced re-indexing of one document |
| Claim service, coverage dates, support cases | Reused for record checks and agent access |
| Reason rules, policy chunker, date- and plan-aware search, assessment, package, API, evaluation | New |

What the existing search lacked: it needed every word of a question to appear in a passage, it had no expiration date
or policy number, and it always answered from the newest version, whatever the date of service. The assistant's own
search was left alone: policies are in a separate collection it never reads, and its 15 documents are still cut into
the same 64 chunks.

## 2. How it works

```mermaid
flowchart LR
  N[Notice read in Phase 2] --> C[Sort the reasons]
  C --> P[Plan and relevant date]
  P --> R[Member's claim and coverage record]
  R --> S[Meaning + full-text + exact-number search]
  S --> A[Compare each rule with the reason]
  A --> K[(Evidence package)]
```

`app/services/denial_evidence_service.py` runs the steps and records each one in `workflow`. No language model takes
part, so the result doesn't depend on one being available. The supervisor's list of specialists has a new "denials"
entry; it isn't connected to the chat until Phase 4.

**Categories** (`app/denials/reasons.py`). 13 rules cover the categories of the brief. A rule needs a problem, not a
keyword: "Prior authorization was on file" and "Documentation." match nothing. Each match keeps the exact words.
A category is `EXPLICIT` (the insurer's wording) or `INFERRED` (from the listed meaning of a reason code).
Anything unmatched is `UNCLEAR` and goes to a person. Confidence is a fixed score per kind of match (0.9 explicit,
0.6 inferred, 0.5 uncertain reading), not a probability.

**Plan.** The plan printed in the notice; for a member it must be their own. A different plan, or another person's
member number, means no plan documents are searched and the package needs review.

**Date.** For a claim, only the date of service. For care that hasn't happened, the notice date if no date of service
is given. A version applies when it was in force on that date. Otherwise it is marked `EXPIRED`, `REPLACED`,
`NOT_YET_EFFECTIVE`, `OVERLAPPING_VERSIONS`, `EFFECTIVE_DATE_MISSING` or `RELEVANT_DATE_UNKNOWN`, and never counts as
sufficient evidence.

**Search** (`app/denials/policy_search.py`). Plan, role and document status are filtered in SQL first. Three lists of up
to 30 passages are then merged:

    score = 1/(60 + rank by meaning) + 1/(60 + rank by full text) + 1/(60 + rank by exact identifier)

A passage missing from a list gets nothing for it. 60 is the constant the project already used. The search text is the
reason, the service and the rule's topic, without names, member numbers or claim numbers.

**Assessment** (`app/denials/assessment.py`). Similarity only decides what is looked at. A passage counts as evidence
when one of its sentences states the rule the reason relies on, for the denied service.

| Status | Meaning |
|---|---|
| `SUFFICIENT_EVIDENCE` | An applicable document states the matching rule. It doesn't mean the denial is right |
| `PARTIAL_EVIDENCE` | Found for some reasons only, or the version in force is uncertain |
| `INSUFFICIENT_EVIDENCE` | No applicable document states it; `missing_information` says what to ask for |
| `CONFLICTING_EVIDENCE` | A document says the opposite, versions overlap, or a record differs from the notice. Both sides are shown |
| `OUTDATED_EVIDENCE` | Only versions out of period state it |
| `POLICY_NOT_FOUND` | The notice names a policy that isn't available for this plan |
| `NEEDS_MANUAL_REVIEW` | The reason is unclear, unreadable or missing |

**Sources.** Every item has its document, version, dates, section, quoted text and ranks. `traceability` is `PAGE`,
`SECTION_ONLY` (the source is a text file without pages, so `page_number` is null) or `RECORD`.

## 3. Policies and chunks

13 synthetic policies are in `backend/data/policies/` (PDF and Markdown). They include replaced, expired, undated and
overlapping versions on purpose, and the Bronze plan has no drug list.

Chunks follow headings and numbered clauses. Table rows keep their column names ("Service: X-ray | Prior
authorization: Not required"). Unchanged files are skipped; a changed file or setting replaces its chunks.

| Words / overlap | Chunks | Recall@5 | MRR | nDCG@5 | Correct status (dev) |
|---|---|---|---|---|---|
| 60 / 0 | 51 | 0.98 | 0.94 | 0.92 | 24 of 24 |
| 60 / 15 | 51 | 0.98 | 0.94 | 0.92 | 24 of 24 |
| 100 / 20 | 49 | 0.98 | 0.95 | 0.93 | 24 of 24 |
| 160 / 30 | 49 | 0.98 | 0.95 | 0.93 | 24 of 24 |
| 240 / 40 | 49 | 0.98 | 0.95 | 0.93 | 24 of 24 |

The size limit hardly matters here: the longest section has 66 words, so almost nothing is split. 160/30 was kept so
that a longer clause would stay whole. This corpus can't show which size is best for long real policies.

## 4. API (`/api/v1`)

| Route | Who | What |
|---|---|---|
| `POST /denials/{id}/evidence` | Owner | Prepares the package (201), or returns the stored one if nothing changed (200) |
| `GET /denials/{id}/evidence?kind=` | Owner, assigned agent | The latest package with all ranks; `kind` filters, for example `POLICY`, `BENEFIT`, `AUTHORIZATION_REQUIREMENT` |
| `GET /denials/{id}/classification` | Owner, assigned agent | Only the categories |
| `GET /admin/policies` | Administrator | Indexed policies with versions, dates and index state |
| `POST /admin/policies/reindex` | Administrator | Indexes what changed, or one `document_key` in any case |

Errors: 404 for anyone else (the same as for a notice that doesn't exist), `EVIDENCE_NOT_PREPARED` (404),
`DENIAL_NOT_READY` (409). `is_current` turns false when the notice, its corrections, the records or the policies change.
Interactive documentation is at `/docs`.

A complete real response is in [phase-3-example-package.json](phase-3-example-package.json). In short, for "Prior
authorization was not obtained before the service." (lumbar MRI, Gold plan, 2026-06-10):

| Item | Source | Where | Found by |
|---|---|---|---|
| Prior authorization: Required | Synthetic Prior Authorization Policy 2.0 | page 2, "2 Services that need authorization" | hybrid, 0.0323 |
| Outpatient MRI requires prior authorization before the service date | Synthetic Gold Plan Benefit Guide 1.0 | section "Imaging" (no pages) | hybrid, 0.0298 |

The Phase 2 sample `claim_denial.pdf` gives `CONFLICTING_EVIDENCE`: the notice prints 2026-12-02 as the date of service,
and the claim record says 2026-04-02.

## 5. Evaluation

> **Newer result, Phase 7:** on 75 new notices in other wording only 26 were exactly right. The figures below come from a set the
> author of the rules wrote and are too optimistic. See the [Phase 7 report](phase-7-report.md).

84 synthetic notices in [`data/evaluation/denials_v1`](../../backend/data/evaluation/denials_v1/README.md): 24 for
development, 60 for testing. Each is made into a PDF and goes through the real API, so reading errors count too. The
test notices were written before the pipeline ran on them, and the code was frozen before the first run.

### First run on the 60 test notices (2026-12-29 UTC): the result to quote

| Classification | |
|---|---|
| Exact set of categories | 55 of 60 (92%) |
| Micro precision / recall / F1 | 0.92 / 0.92 / 0.92 |
| Macro F1 (10 categories) | 0.92 |
| Notices with several reasons | 3 of 3 |

| Category | Items | Precision | Recall | F1 |
|---|---|---|---|---|
| `AUTHORIZATION` | 11 | 1.00 | 1.00 | 1.00 |
| `CODING_OR_PROCESSING` | 4 | 1.00 | 0.75 | 0.86 |
| `COVERAGE_OR_BENEFIT` | 15 | 1.00 | 0.80 | 0.89 |
| `DOCUMENTATION` | 8 | 1.00 | 1.00 | 1.00 |
| `DUPLICATE` | 3 | 1.00 | 1.00 | 1.00 |
| `ELIGIBILITY` | 4 | 1.00 | 1.00 | 1.00 |
| `OTHER` | 1 | 1.00 | 1.00 | 1.00 |
| `POLICY_SPECIFIC` | 8 | 1.00 | 1.00 | 1.00 |
| `SUBMISSION` | 6 | 1.00 | 0.83 | 0.91 |
| `UNCLEAR` | 3 | 0.38 | 1.00 | 0.55 |

| Retrieval (50 searches) | Recall@1 | Recall@3 | Recall@5 | Precision@3 | MRR | nDCG@5 | Relevant source in top 5 |
|---|---|---|---|---|---|---|---|
| Dense only | 0.75 | 0.91 | 0.93 | 0.39 | 0.92 | 0.90 | 0.98 |
| Full text only | 0.59 | 0.86 | 0.98 | 0.39 | 0.82 | 0.85 | 0.98 |
| Dense + full text | 0.70 | 0.93 | 0.99 | 0.41 | 0.92 | 0.92 | 1.00 |
| Dense + full text + exact (used) | 0.70 | 0.93 | 0.99 | 0.41 | 0.92 | 0.92 | 1.00 |

| Evidence | |
|---|---|
| Correct status | 55 of 60 |
| Sufficient evidence recognised | 35 of 38, no false "sufficient" |
| Conflicts found | 6 of 6, no false alarms |
| Outdated policies found | 2 of 2, no false alarms |
| Cited rules not among the expected passages | 9 of 65 (14%) |
| Cited rules from an expected document version | 59 of 61 |
| Quotes found on the named page or in the source file | 95 of 95 |

All 5 misses were wordings no rule knew, such as "Acupuncture is not covered." They went to manual review; none got a
wrong category. Of the 9 unexpected citations, 2 were wrong (appeal deadlines cited for a late claim) and 4 were loosely
related (the rule for dependents cited for the member's own coverage, and the reverse). The other 3 fit the reason but
were missing from my labels, which I left unchanged.

**What the comparison shows.** Combining the lists helped: Recall@5 was 0.99, against 0.93 by meaning and 0.98 by full
text. Meaning search alone was better at putting the best passage first (Recall@1 0.75 against 0.70). The
exact-identifier list changed nothing on this set. It is kept for notices that name a policy or procedure code.

**After fixing those errors** the same 60 notices all pass. That is only a regression check, because the errors had been
seen.

**Limits of these numbers.** The set is small and synthetic, and the same author wrote the rules, policies and notices.
Several groups have only one to three items. No claim about real notices can be made from it; an independently written
set is needed.

## 6. Tests

| Check | Result |
|---|---|
| Backend suite | 1,177 passed, 1 skipped in the copies (needs the local model; it passed when run on its own) |
| Coverage | 94% |
| New in Phase 3 | 60 tests: categories, chunks, versions, matching, search, access, hostile text, failures, re-indexing |
| Phase 2 regression, 120 documents | Identical results |
| Migrations | `0014` down and up with stored packages, down to `0012`, down to base, up again; no drift |
| Frontend | 181 passed, types, lint and build ok (no frontend change in Phase 3) |
| Browser tests | 10 of 10 passed |

Security tests cover: other members, providers and unassigned agents get 404; another plan's documents never appear;
an assigned agent doesn't see claim or coverage records they have no access to; instructions inside a notice change
nothing; SQL and search operators in a reason are treated as text; only administrators can re-index, and only files
from the server's own policy folder.

## 7. Acceptance criteria

| # | Criterion | |
|---|---|---|
| 1 | Notices are classified from the Phase 2 data | Met |
| 2 | Several denial reasons are supported | Met |
| 3 | Original wording is preserved | Met |
| 4 | Relevant policy documents can be indexed | Met |
| 5 | Chunks retain source metadata | Met |
| 6 | Embeddings come from the existing model | Met |
| 7 | Dense retrieval works | Met: tested and measured alone |
| 8 | PostgreSQL full-text retrieval works | Met: tested and measured alone |
| 9 | Hybrid retrieval combines results correctly | Met: the score is checked against the ranks |
| 10 | Retrieval respects member, plan and role | Met |
| 11 | Version and effective-date checks | Met |
| 12 | Retrieved evidence is traceable | Met: page where the source has pages, otherwise the section |
| 13 | Insufficient evidence is identified | Met |
| 14 | Conflicting and outdated evidence is flagged | Met |
| 15 | A structured package is available for Phase 4 | Met |
| 16 | Automated tests pass | Met |
| 17 | Existing IHSA functionality remains intact | Met |

## 8. Known limitations

- Reasons are matched by rules in English. A new wording goes to manual review until a rule covers it.
- Services are matched by their words, so an unusual name for a service may not be found.
- A provider's notice is checked only against the plan it prints. There is no provider–member relationship in the data,
  so no member records are compared.
- Markdown sources have no page numbers; the section is given instead.
- Vectors are compared in Python, which suits this small collection. A large one would need a vector index.
- If the embedding model is unavailable, only full-text and exact search run. The package says so and needs review.
- There is no screen for this yet (Phase 5). The results can be seen through the API.

## 9. Running it

From `backend/`, on an existing database:

    python -m alembic upgrade head
    python -m scripts.ingest_knowledge_base

The second command now indexes both the assistant's documents and the policies.
