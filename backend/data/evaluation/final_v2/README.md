# final_v2: second held-out benchmark set (IHSA 2.0 Phase 8)

Phase 8 fixes the failures that the Phase 7 benchmark found on `final_v1`. Once those failures are fixed, `final_v1`
is no longer an unseen test, because the fixes were made with its failure list in view. This set gives the
Phase 8 fixes an unseen test.

It was written on **2026-12-17**, and it was **frozen and committed before any Phase 8 fix was written or run on
it**. The git history shows this order: this folder is committed before the fix commit. It is used only to measure
the system before and after Phase 8 under one protocol (`scripts/benchmark_final.py run --set final_v2`). It is not
used to tune the system.

| File | Contents | Size |
|---|---|---|
| `rag.jsonl` | Questions with new wording, none copied from `final_v1`, `rag_eval_v1` or `rag_eval_v2_heldout`. It covers benefits, claims looked up by status, date or month, process and provider questions, requirements, clarification, unsupported and out-of-scope questions, one cross-member probe and one conflict | 45 items |
| `scenarios.json` | Agent workflows across six accounts: follow-up requirement questions, status-plus-timing questions, requests for a person that also name a claim, and unauthorized or injected requests, with state checks read back afterwards | 20 scenarios |
| `documents.json` | Uploads whose labels are worded differently from `final_v1` and the samples ("Member #", "Planned date of service", "Requesting physician", "Prior treatment", "Duration of medical management", "Specimen collected", "Rx"), plus readiness packets | 12 uploads, 3 packet-only documents, 5 packets |

## Freeze

SHA-256 at freeze time:

```
5a0a557438b9abc6f6c84da97d052b4c2014f6433ad129b615db3e8b872436e4  rag.jsonl
2f0ff4ae00016a9da70208d2b0ce03ce2d6c0793e7314958b986d3c85fb796b5  scenarios.json
f9d9b0abc8c466d00dfde8047542844d70e32d01c45f57a44c2e6234565fc805  documents.json
```

`.gitattributes` keeps these files byte-exact on checkout (`-text`). A label that turns out to be wrong after a run
is not silently edited. It is added to Errata below with the reason, and both runs are scored again.

## How labels were written

The labelling method is the same as in `final_v1`:

- RAG facts come from the synthetic corpus (`data/knowledge`), and claim facts from the synthetic seed
  (`scripts/seed_data.py`).
- Document labels are what a careful person reads on the page.
- Readiness expectations follow the published requirement sets. Approval is never an expected outcome.

## Limits

- The set is small and synthetic. The same team that builds the system wrote it, and wrote it knowing which kinds of
  question failed on `final_v1`. The wordings are new, but the categories overlap on purpose. A gain here shows that
  the fixes carry over to new wordings of the same kinds of question. It is not evidence of accuracy in general.
- Results describe behaviour on this set only. They are not clinical, real-world or production accuracy.

## Errata

None at freeze.
