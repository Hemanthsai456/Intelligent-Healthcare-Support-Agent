# final_v3: third held-out benchmark set (IHSA 2.0 Phase 11)

Phase 11 (evaluation round 3) fixes the failures that the Phase 8 run found on `final_v2`. Once those failures are
fixed, `final_v2` is no longer an unseen test, because the fixes were made with its failure list in view. This set
gives the Phase 11 fixes an unseen test.

It was written on **2026-12-18** from the synthetic corpus (`data/knowledge`) and seed (`scripts/seed_data.py`)
only. It was **frozen and committed before any Phase 11 fix was written, and before the system was run on it**. The
git history shows this order: this folder is committed before the fix commit. It is used only to measure the system
before and after Phase 11 under one protocol (`scripts/benchmark_final.py run --set final_v3`). It is not used to
tune the system.

| File | Contents | Size |
|---|---|---|
| `rag.jsonl` | Questions with new wording, none copied from `final_v1`, `final_v2` or the earlier RAG sets. Benefits for both plans, claims looked up by status (with and without "my"), date, month or number, process, provider and internal questions, requirements, clarification, unsupported questions (including one whose nearest passage is the wrong service), approval odds, a contracted-rate question, one cross-member probe and one conflict | 48 items |
| `scenarios.json` | Agent workflows across seven accounts: claims on hold, follow-up questions that need the earlier turn, requirement lists, requests for a person, unauthorized changes, a provider and an admin asking for claims, and an injected instruction, with state checks read back afterwards | 20 scenarios |
| `documents.json` | Uploads with label wordings not used before ("Enrollee ID", "Service code", "Anticipated service date", "Ordering clinician", "Conservative care completed", "Surgeon NPI", "Medical therapy tried", "Referred by", "Date referred", a letter-style referral with no date label, "Office Visit Note", "Physician Progress Summary", "Statement of Charges", "Collected on"), two scans, one near duplicate, one exact duplicate and one unrelated document, plus readiness packets | 14 uploads, 2 packet-only documents, 6 packets |

## Freeze

SHA-256 at freeze time:

```
c98a64e1c80e88b551209a8a206235ab082f5fd656f4b452279eeec5df5f68f8  rag.jsonl
d856e67de75c9f819927b2a1f2114c75911966aa587ea550f1cac6b7d0876ab1  scenarios.json
fca59a44af191be3091cea25b1ed22d7615246dd945e145df911d412be4ba047  documents.json
```

`.gitattributes` keeps these files byte-exact on checkout (`-text`). A label that turns out to be wrong after a run
is not silently edited. It is added to Errata below with the reason, and both runs are scored again.

## How labels were written

The method is the same as in `final_v1` and `final_v2`:

- RAG facts come from the synthetic corpus, and claim facts from the synthetic seed.
- Document labels are what a careful person reads on the page. Dates are written as ISO dates.
- Readiness expectations follow the published requirement sets. A referral older than the 30-day window is
  `NEEDS_MANUAL_REVIEW`, as in `final_v1`. Approval is never an expected outcome.

## Limits

- The set is small and synthetic. The same team that builds the system wrote it, knowing which kinds of question
  failed on `final_v2`. The wordings are new, but the categories overlap on purpose. A gain here shows that fixes carry
  over to new wordings of the same kinds of request. It is not evidence of accuracy in general.
- Results describe behaviour on this set only. They are not clinical, real-world or production accuracy.

## Errata

None at freeze.
