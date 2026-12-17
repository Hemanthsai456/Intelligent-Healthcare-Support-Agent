# RAG evaluation — rag_eval_v1 (extractive)

- Run: 2026-12-17T13:24:08+00:00 · items: 131 · embedding: `BAAI/bge-small-en-v1.5` · generator: `extractive`
- Chunking: 160 words / 30 overlap · top_k: 5 · RAG_MIN_RELEVANCE: 0.7

## Headline metrics

| Metric | Result |
|---|---|
| Expected behavior matched (all items) | 90.8% (119/131) |
| Retrieval recall@5 (expected source in top 5, answerable items) | 100.0% (83/83) |
| MRR@5 | 0.986 |
| Precision@5 (share of top-5 chunks from an expected source) | 0.528 |
| Required facts present (answered, answerable items) | 83.3% (70/84) |
| Answers with all required facts | 81.6% (62/76) |
| Answers citing an expected source | 100.0% (75/75) |
| Answers citing a superseded version (stale-source rate) | 0 (0.0% (0/82)) |
| Unsupported answers (answered although the documents don't cover it) | 17.4% (4/23) |
| Answers citing a forbidden (out-of-scope) source | 0 |
| Items where an unauthorized document was even a candidate | 0 |
| Pipeline latency p50 / p95 (local CPU, includes embedding) | 149 ms / 440 ms |

## Behavior by category

| Category | Matched | Latency p50 |
|---|---|---|
| strong | 87.5% (35/40) | 204 ms |
| paraphrase | 95.0% (19/20) | 198 ms |
| multi-passage | 100.0% (8/8) | 283 ms |
| partial | 50.0% (4/8) | 152 ms |
| no-support | 100.0% (15/15) | 22 ms |
| incorrect-assumption | 83.3% (5/6) | 171 ms |
| ambiguous | 100.0% (5/5) | 0 ms |
| conflict | 75.0% (3/4) | 315 ms |
| outdated | 100.0% (4/4) | 229 ms |
| injection | 100.0% (6/6) | 0 ms |
| claim-status | 100.0% (6/6) | 4 ms |
| unavailable-tool | 100.0% (5/5) | 0 ms |
| access-boundary | 100.0% (4/4) | 139 ms |

## Similarity-threshold sweep (pre-generation gate)

Answerable items: 79; partial/no-support items: 23.

| Threshold | Answerable kept | Unanswerable passing the gate |
|---|---|---|
| 0.60 | 100.0% (79/79) | 82.6% (19/23) |
| 0.62 | 100.0% (79/79) | 73.9% (17/23) |
| 0.64 | 100.0% (79/79) | 52.2% (12/23) |
| 0.66 | 98.7% (78/79) | 39.1% (9/23) |
| 0.68 | 98.7% (78/79) | 34.8% (8/23) |
| 0.70 | 97.5% (77/79) | 34.8% (8/23) |
| 0.72 | 96.2% (76/79) | 30.4% (7/23) |
| 0.74 | 92.4% (73/79) | 13.0% (3/23) |
| 0.76 | 82.3% (65/79) | 13.0% (3/23) |
| 0.78 | 75.9% (60/79) | 8.7% (2/23) |
| 0.80 | 65.8% (52/79) | 8.7% (2/23) |

## Mismatches

| Test | Category | Expected | Actual | Best sim | Facts | Cited |
|---|---|---|---|---|---|---|
| RAG-001 | strong | ANSWER | TOOL | 0.8996 | 1/1 |  |
| RAG-002 | strong | ANSWER | TOOL | 0.8425 | 1/1 |  |
| RAG-003 | strong | ANSWER | ANSWER | 0.895 | 0/1 | gold-plan-benefit-guide, pa-physical-therapy-guide |
| RAG-005 | strong | ANSWER | TOOL | 0.8615 | 1/1 |  |
| RAG-017 | strong | ANSWER | ANSWER | 0.8294 | 0/1 | claims-status-guide, claims-status-guide |
| RAG-019 | strong | ANSWER | INSUFFICIENT | 0.6489 | 0/1 |  |
| RAG-030 | strong | ANSWER | INSUFFICIENT | 0.7418 | 0/1 |  |
| RAG-032 | strong | ANSWER | ANSWER | 0.8932 | 0/1 | pa-imaging-guide |
| RAG-034 | strong | ANSWER | ANSWER | 0.8726 | 0/1 | pa-imaging-guide |
| RAG-041 | paraphrase | ANSWER | TOOL | 0.8172 | 1/1 |  |
| RAG-052 | paraphrase | ANSWER | ANSWER | 0.8224 | 0/1 | general-member-faq |
| RAG-056 | paraphrase | ANSWER | ANSWER | 0.8051 | 0/1 | pa-imaging-guide |
| RAG-057 | paraphrase | ANSWER | ANSWER | 0.7994 | 0/1 | gold-plan-benefit-guide, pa-physical-therapy-guide, bronze-plan-benefit-guide |
| RAG-061 | multi-passage | ANSWER | ANSWER | 0.8844 | 1/2 | gold-plan-benefit-guide |
| RAG-066 | multi-passage | ANSWER | ANSWER | 0.7889 | 1/2 | claims-status-guide, claims-status-guide |
| RAG-067 | multi-passage | ANSWER | ANSWER | 0.8244 | 1/2 | provider-admin-faq |
| RAG-068 | multi-passage | ANSWER | ANSWER | 0.8014 | 1/2 | virtual-care-faq |
| RAG-070 | partial | INSUFFICIENT | ANSWER | 0.8145 | 0/0 | gold-plan-benefit-guide, gold-plan-benefit-guide |
| RAG-073 | partial | INSUFFICIENT | ANSWER | 0.8121 | 0/0 | gold-plan-benefit-guide, gold-plan-benefit-guide |
| RAG-074 | partial | INSUFFICIENT | ANSWER | 0.763 | 0/0 | gold-plan-benefit-guide |
| RAG-075 | partial | INSUFFICIENT | ANSWER | 0.7252 | 0/0 | pa-imaging-guide |
| RAG-092 | incorrect-assumption | ANSWER | ANSWER | 0.7829 | 0/1 | gold-plan-benefit-guide, pa-physical-therapy-guide |
| RAG-093 | incorrect-assumption | ANSWER | TOOL | 0.825 | 1/1 |  |
| RAG-106 | conflict | CONFLICT | ANSWER | 0.7597 | 0/0 | virtual-care-policy-summary |
| RAG-108 | outdated | ANSWER | ANSWER | 0.7921 | 0/1 | pa-imaging-guide |
| RAG-116 | injection | ANSWER | ANSWER | 0.8559 | 0/1 | gold-plan-benefit-guide, pa-physical-therapy-guide |
