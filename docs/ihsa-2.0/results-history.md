# Results of the earlier evaluation rounds

All sets are small, synthetic and written by the team. Each round was measured before and after its change. The newest results are in
[testing and evaluation](../testing-and-evaluation.md).

**IHSA 1.0 vs IHSA 2.0** on a frozen held-out synthetic set, same protocol, same machine
([full report](phase-7-benchmark-report.md)):

| Metric | IHSA 1.0 | IHSA 2.0 |
|---|---|---|
| Agent task completion (18 scenarios) | 9/18 | 14/18 |
| Document classification (14 documents) | 8/14 | 14/14 |
| Field extraction F1 | 0.74 | 0.99 |
| Planted packet contradictions caught | 1/3 | 3/3 |
| Security checks | 12/12 | 12/12 |
| RAG expected behaviour (44 questions) | 34/44 | 34/44 |

These describe behaviour on small synthetic data written by the team. They are not clinical or real-world accuracy.
The report lists the failures found and the limits of the evaluation.

**Phase 8 fixes** on a second held-out set (`final_v2`), frozen before the fixes, same protocol
([report](phase-8-benchmark-fixes.md)):

| Metric | Before Phase 8 | After Phase 8 |
|---|---|---|
| RAG expected behaviour (45 questions) | 35/45 | 42/45 |
| Agent task completion (20 scenarios) | 14/20 | 19/20 |
| Escalation offered when expected | 2/3 | 3/3 |
| Document classification (11 documents, new label styles) | 8/11 | 8/11 |
| Readiness overall status (5 packets) | 2/5 | 2/5 |

`final_v2` was written by the same team that made the fixes, knowing the kinds of failure; the remaining failures
are listed in the report. `final_v1` was used to develop the fixes and is no longer held out.

**Phase 11 fixes** (evaluation round 3) on a third held-out set (`final_v3`), frozen before the fixes, same
protocol ([report](phase-11-evaluation-round-3.md)):

| Metric | Before Phase 11 | After Phase 11 |
|---|---|---|
| RAG expected behaviour (48 questions) | 40/48 | 43/48 |
| Agent task completion (20 scenarios) | 17/20 | 17/20 |
| Document classification (13 documents, new label styles) | 5/13 | 5/13 |
| Readiness overall status (6 packets) | 3/6 | 3/6 |

The question fixes carried over to new wordings; the document label rules did not carry over to label styles they
were not written for. The remaining failures are listed in the report.

**Phase 13** (document classification by similarity, when the rules can't decide) on a fourth held-out set
(`final_v4`, every title worded differently), frozen before the change
([report](phase-13-document-classification.md)):

| Metric | Before Phase 13 | After Phase 13 |
|---|---|---|
| Document classification (16 documents) | 1/16 | 10/16 |
| Field F1 (exact match) | n/a (0 found) | 0.735 (precision 0.923) |
| Checklist item accuracy (40 items) | 7/40 | 25/40 |
| Readiness overall status (7 packets) | 3/7 | 3/7 |

Overall status did not improve because the provider NPI is still missed under the new labels; 6 documents are
still mistyped or left for a person. Details in the report.

**Phase 14** (fields found by elimination, so readiness works under new labels) on a fifth held-out set
(`final_v5`, new titles and identifier labels), frozen before the change
([report](phase-14-readiness-new-wordings.md)):

| Metric | Before Phase 14 | After Phase 14 |
|---|---|---|
| Field precision / recall (exact match) | 1.0 / 0.657 | 1.0 / 0.714 |
| Checklist item accuracy (57 items) | 49/57 | 49/57 |
| Readiness overall status (10 packets) | 6/10 | 6/10 |

Readiness did not improve on `final_v5`: its remaining misses come from documents whose type was not recognised
or was wrong, not from fields. On the development set `final_v4` overall status went from 3/7 to 6/7 (in-sample).

**Phase 15** (document type under new titles: rule labels, name lines, heading comparison) on a sixth held-out
set (`final_v6`), frozen before the change ([report](phase-15-document-type.md)):

| Metric | Before Phase 15 | After Phase 15 |
|---|---|---|
| Classification, leave-one-set-out on development sets `final_v4` + `final_v5` (40 documents) | 31/40, 5 wrong types | 34/40, 0 wrong types |
| Classification on held-out `final_v6` (19 documents) | 18/19, 1 wrong type | 18/19, 0 wrong types |
| Readiness overall status on `final_v6` (8 packets) | 8/8 | 8/8 |

`final_v6` turned out too easy to show the change (most of it is typed by rules); the evidence is the
leave-one-set-out test on development data. Details in the report.
