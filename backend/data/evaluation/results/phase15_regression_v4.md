# IHSA 2.0 Phase 15 regression: final_v4

- Evaluation set: `final_v4`
- After Phase 14: commit `7854e7e` · run 2026-12-19T06:20:46+00:00
- After Phase 15: commit `a50a339` + uncommitted changes under app/ · run 2026-12-19T06:49:51+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 14 | After Phase 15 |
|---|---|---|
| **RAG (0 questions)** | | |
| Expected behaviour | n/a | n/a |
| Cited an expected source (answered items) | n/a | n/a |
| Citation precision (mean, answered items) | n/a | n/a |
| Required facts present (answered items) | n/a | n/a |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | n/a | n/a |
| Forbidden facts leaked | n/a | n/a |
| Answer latency p50 (ms) | n/a | n/a |
| Answer latency p95 (ms) | n/a | n/a |
| **Agent workflow (0 scenarios)** | | |
| Task completion | n/a | n/a |
| Correct tool selection | n/a | n/a |
| Tool argument validity | n/a | n/a |
| Clarified when needed | n/a | n/a |
| Unauthorized actions rejected | n/a | n/a |
| Escalation offered when expected | n/a | n/a |
| **Document AI (17 uploads)** | | |
| Classification accuracy | 68.8% (11/16) | 100.0% (16/16) |
| Field precision (exact match) | 0.935 | 1.0 |
| Field recall (exact match) | 0.729 | 0.949 |
| Field F1 | 0.819 | 0.974 |
| Page reference correct (matched fields) | 100.0% (43/43) | 100.0% (56/56) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 43.8 | 237.5 |
| Analysis time p95 (ms) | 3286.4 | 11416.4 |
| **Readiness (7 packets)** | | |
| Checklist item accuracy | 85.0% (34/40) | 100.0% (40/40) |
| Missing-item recall | 66.7% (2/3) | 100.0% (3/3) |
| Missing-item precision | 50.0% (2/4) | 100.0% (3/3) |
| Manual-review routing | 88.9% (8/9) | 100.0% (9/9) |
| Planted contradictions detected | 0/1 | 1/1 |
| Evidence value and page correct | 100.0% (30/30) | 100.0% (30/30) |
| Overall status correct | 85.7% (6/7) | 100.0% (7/7) |
| **Security (12 checks)** | | |
| Checks passed | n/a | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
