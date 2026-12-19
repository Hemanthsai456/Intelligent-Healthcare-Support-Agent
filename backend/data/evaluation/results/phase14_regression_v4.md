# IHSA 2.0 Phase 14 regression: final_v4

- Evaluation set: `final_v4`
- After Phase 13 (held out then): commit `9c6e58e` · run 2026-12-18T06:20:09+00:00
- After Phase 14: commit `7854e7e` + uncommitted changes under app/ · run 2026-12-19T06:20:46+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 13 (held out then) | After Phase 14 |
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
| Classification accuracy | 62.5% (10/16) | 68.8% (11/16) |
| Field precision (exact match) | 0.923 | 0.935 |
| Field recall (exact match) | 0.61 | 0.729 |
| Field F1 | 0.735 | 0.819 |
| Page reference correct (matched fields) | 100.0% (36/36) | 100.0% (43/43) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 88.0 | 43.8 |
| Analysis time p95 (ms) | 5342.6 | 3286.4 |
| **Readiness (7 packets)** | | |
| Checklist item accuracy | 62.5% (25/40) | 85.0% (34/40) |
| Missing-item recall | 66.7% (2/3) | 66.7% (2/3) |
| Missing-item precision | 15.4% (2/13) | 50.0% (2/4) |
| Manual-review routing | 77.8% (7/9) | 88.9% (8/9) |
| Planted contradictions detected | 0/1 | 0/1 |
| Evidence value and page correct | 100.0% (21/21) | 100.0% (30/30) |
| Overall status correct | 42.9% (3/7) | 85.7% (6/7) |
| **Security (12 checks)** | | |
| Checks passed | 11 | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
