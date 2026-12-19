# IHSA 2.0 Phase 14 regression: final_v3

- Evaluation set: `final_v3`
- After Phase 13: commit `9c6e58e` · run 2026-12-18T06:23:15+00:00
- After Phase 14: commit `7854e7e` + uncommitted changes under app/ · run 2026-12-19T06:19:56+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 13 | After Phase 14 |
|---|---|---|
| **RAG (48 questions)** | | |
| Expected behaviour | n/a | n/a |
| Cited an expected source (answered items) | n/a | n/a |
| Citation precision (mean, answered items) | n/a | n/a |
| Required facts present (answered items) | n/a | n/a |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | n/a | n/a |
| Forbidden facts leaked | n/a | n/a |
| Answer latency p50 (ms) | n/a | n/a |
| Answer latency p95 (ms) | n/a | n/a |
| **Agent workflow (20 scenarios)** | | |
| Task completion | n/a | n/a |
| Correct tool selection | n/a | n/a |
| Tool argument validity | n/a | n/a |
| Clarified when needed | n/a | n/a |
| Unauthorized actions rejected | n/a | n/a |
| Escalation offered when expected | n/a | n/a |
| **Document AI (14 uploads)** | | |
| Classification accuracy | 100.0% (13/13) | 100.0% (13/13) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.931 | 1.0 |
| Field F1 | 0.964 | 1.0 |
| Page reference correct (matched fields) | 100.0% (54/54) | 100.0% (58/58) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 39.0 | 85.4 |
| Analysis time p95 (ms) | 5639.1 | 7684.8 |
| **Readiness (6 packets)** | | |
| Checklist item accuracy | 97.1% (33/34) | 100.0% (34/34) |
| Missing-item recall | 100.0% (3/3) | 100.0% (3/3) |
| Missing-item precision | 75.0% (3/4) | 100.0% (3/3) |
| Manual-review routing | 100.0% (7/7) | 100.0% (7/7) |
| Planted contradictions detected | n/a | n/a |
| Evidence value and page correct | 100.0% (25/25) | 100.0% (27/27) |
| Overall status correct | 83.3% (5/6) | 100.0% (6/6) |
| **Security (12 checks)** | | |
| Checks passed | n/a | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
