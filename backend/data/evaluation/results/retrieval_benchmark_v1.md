# Retrieval benchmark — hybrid order vs. cross-encoder reranking (IHSA 2.0 Phase 5)

Reranker `Xenova/ms-marco-MiniLM-L-6-v2` over the top 20 active candidates · top K 5 · similarity gate 0.7. Rerank threshold chosen on the calibration set only: **0.43**. Synthetic, self-authored data.

## calibration (rag_eval_v1.jsonl, 106 retrieval items)

| Metric | Hybrid (today) | Reranked |
|---|---|---|
| Recall@5 | 100.0% (79/79) | 100.0% (79/79) |
| MRR@5 | 0.985 | 0.975 |
| Precision@5 | 0.529 | 0.499 |
| Answerable items passing the gate | 97.5% (77/79) | 97.5% (77/79) |
| Unanswerable items passing the gate (lower is better) | 34.8% (8/23) | 26.1% (6/23) |
| Latency p50 (hybrid search / + rerank) | 91 ms | +1076 ms (p95 +1257 ms) |

Rerank-threshold sweep:

| Threshold | Answerable kept | Unanswerable passing |
|---|---|---|
| 0.05 | 100.0% (79/79) | 30.4% (7/23) |
| 0.10 | 98.7% (78/79) | 30.4% (7/23) |
| 0.20 | 97.5% (77/79) | 30.4% (7/23) |
| 0.30 | 97.5% (77/79) | 30.4% (7/23) |
| 0.40 | 97.5% (77/79) | 26.1% (6/23) |
| 0.50 | 96.2% (76/79) | 26.1% (6/23) |
| 0.60 | 93.7% (74/79) | 21.7% (5/23) |
| 0.70 | 91.1% (72/79) | 21.7% (5/23) |
| 0.80 | 87.3% (69/79) | 17.4% (4/23) |
| 0.90 | 82.3% (65/79) | 8.7% (2/23) |

## heldout (rag_eval_v2_heldout.jsonl, 52 retrieval items)

| Metric | Hybrid (today) | Reranked |
|---|---|---|
| Recall@5 | 100.0% (40/40) | 100.0% (40/40) |
| MRR@5 | 1.000 | 0.988 |
| Precision@5 | 0.665 | 0.555 |
| Answerable items passing the gate | 97.5% (39/40) | 90.0% (36/40) |
| Unanswerable items passing the gate (lower is better) | 63.6% (7/11) | 45.5% (5/11) |
| Latency p50 (hybrid search / + rerank) | 68 ms | +1050 ms (p95 +1258 ms) |

Rerank-threshold sweep:

| Threshold | Answerable kept | Unanswerable passing |
|---|---|---|
| 0.05 | 92.5% (37/40) | 54.5% (6/11) |
| 0.10 | 92.5% (37/40) | 54.5% (6/11) |
| 0.20 | 92.5% (37/40) | 54.5% (6/11) |
| 0.30 | 90.0% (36/40) | 45.5% (5/11) |
| 0.40 | 90.0% (36/40) | 45.5% (5/11) |
| 0.50 | 90.0% (36/40) | 36.4% (4/11) |
| 0.60 | 90.0% (36/40) | 27.3% (3/11) |
| 0.70 | 87.5% (35/40) | 18.2% (2/11) |
| 0.80 | 82.5% (33/40) | 18.2% (2/11) |
| 0.90 | 82.5% (33/40) | 9.1% (1/11) |

