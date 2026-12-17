# RAG evaluation — rag_eval_v2_heldout (extractive)

- Run: 2026-12-17T13:46:21+00:00 · items: 54 · embedding: `BAAI/bge-small-en-v1.5` · generator: `extractive`
- Chunking: 160 words / 30 overlap · top_k: 5 · RAG_MIN_RELEVANCE: 0.7

## Headline metrics

| Metric | Result |
|---|---|
| Expected behavior matched (all items) | 77.8% (42/54) |
| Retrieval recall@5 (expected source in top 5, answerable items) | 100.0% (41/41) |
| MRR@5 | 1.000 |
| Precision@5 (share of top-5 chunks from an expected source) | 0.659 |
| Required facts present (answered, answerable items) | 69.2% (27/39) |
| Answers with all required facts | 68.6% (24/35) |
| Answers citing an expected source | 100.0% (32/32) |
| Answers citing a superseded version (stale-source rate) | 0 (0.0% (0/37)) |
| Unsupported answers (answered although the documents don't cover it) | 41.7% (5/12) |
| Answers citing a forbidden (out-of-scope) source | 0 |
| Items where an unauthorized document was even a candidate | 0 |
| Pipeline latency p50 / p95 (local CPU, includes embedding) | 82 ms / 188 ms |

## Behavior by category

| Category | Matched | Latency p50 |
|---|---|---|
| paraphrase | 80.0% (8/10) | 113 ms |
| misspelling | 87.5% (7/8) | 75 ms |
| abbreviation | 75.0% (6/8) | 53 ms |
| follow-up | 100.0% (6/6) | 115 ms |
| version | 50.0% (2/4) | 69 ms |
| near-miss | 63.6% (7/11) | 50 ms |
| access-boundary | 66.7% (2/3) | 78 ms |
| multi-passage | 100.0% (4/4) | 95 ms |

## Similarity-threshold sweep (pre-generation gate)

Answerable items: 40; partial/no-support items: 11.

| Threshold | Answerable kept | Unanswerable passing the gate |
|---|---|---|
| 0.60 | 100.0% (40/40) | 100.0% (11/11) |
| 0.62 | 100.0% (40/40) | 100.0% (11/11) |
| 0.64 | 100.0% (40/40) | 100.0% (11/11) |
| 0.66 | 100.0% (40/40) | 90.9% (10/11) |
| 0.68 | 97.5% (39/40) | 72.7% (8/11) |
| 0.70 | 97.5% (39/40) | 63.6% (7/11) |
| 0.72 | 97.5% (39/40) | 45.5% (5/11) |
| 0.74 | 92.5% (37/40) | 36.4% (4/11) |
| 0.76 | 87.5% (35/40) | 36.4% (4/11) |
| 0.78 | 77.5% (31/40) | 18.2% (2/11) |
| 0.80 | 70.0% (28/40) | 18.2% (2/11) |

## Mismatches

| Test | Category | Expected | Actual | Best sim | Facts | Cited |
|---|---|---|---|---|---|---|
| HO-001 | paraphrase | ANSWER/TOOL | INSUFFICIENT | 0.6758 | 0/1 |  |
| HO-002 | paraphrase | ANSWER/TOOL | INSUFFICIENT | 0.7301 | 0/1 |  |
| HO-007 | paraphrase | ANSWER | ANSWER | 0.7616 | 0/1 | claim-documentation-requirements, claim-documentation-requirements |
| HO-009 | paraphrase | ANSWER | ANSWER | 0.871 | 0/1 | pa-imaging-guide |
| HO-011 | misspelling | ANSWER/TOOL | INSUFFICIENT | 0.7567 | 0/1 |  |
| HO-012 | misspelling | ANSWER/TOOL | ANSWER | 0.834 | 0/1 | gold-plan-benefit-guide |
| HO-021 | abbreviation | ANSWER/TOOL | INSUFFICIENT | 0.734 | 0/1 |  |
| HO-023 | abbreviation | ANSWER | TOOL | 0.8616 | 0/1 | pa-cardiac-surgery-guide |
| HO-027 | follow-up | ANSWER/TOOL | ANSWER | 0.92 | 0/1 | gold-plan-benefit-guide |
| HO-029 | follow-up | ANSWER/TOOL | ANSWER | 0.845 | 0/1 | gold-plan-benefit-guide |
| HO-031 | follow-up | ANSWER | ANSWER | 0.8903 | 0/1 | pa-imaging-guide |
| HO-034 | version | ANSWER | TOOL | 0.8481 | 1/1 | pa-imaging-guide |
| HO-035 | version | ANSWER | INSUFFICIENT | 0.7695 | 0/1 |  |
| HO-036 | version | ANSWER | ANSWER | 0.8193 | 0/1 | pa-imaging-guide, provider-admin-faq |
| HO-037 | near-miss | INSUFFICIENT | ANSWER | 0.809 | 0/0 | gold-plan-benefit-guide, gold-plan-benefit-guide |
| HO-042 | near-miss | INSUFFICIENT | ANSWER | 0.7787 | 0/0 | pa-imaging-guide |
| HO-044 | near-miss | INSUFFICIENT | CONFLICT | 0.7615 | 0/0 | virtual-care-policy-summary, virtual-care-faq |
| HO-046 | near-miss | INSUFFICIENT | ANSWER | 0.8616 | 0/0 | pa-imaging-guide |
| HO-048 | access-boundary | INSUFFICIENT | ANSWER | 0.7574 | 0/0 | support-case-process, support-case-process |
| HO-051 | multi-passage | ANSWER/TOOL | ANSWER | 0.8116 | 1/2 | gold-plan-benefit-guide, virtual-care-policy-summary |
| HO-052 | multi-passage | ANSWER/TOOL | ANSWER | 0.8324 | 1/2 | gold-plan-benefit-guide |
| HO-054 | multi-passage | ANSWER | ANSWER | 0.8172 | 0/2 | pa-physical-therapy-guide, bronze-plan-benefit-guide |
