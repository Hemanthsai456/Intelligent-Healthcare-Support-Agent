# Phase 13 regression on final_v1 (development set)

- Evaluation set: `final_v1`
- After Phase 11: commit `bbde0b3` · run 2026-12-18T04:19:53+00:00
- After Phase 13: commit `9c6e58e` + uncommitted changes under app/ · run 2026-12-18T06:21:57+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 11 | After Phase 13 |
|---|---|---|
| **RAG (44 questions)** | | |
| Expected behaviour | 97.7% (43/44) | n/a |
| Cited an expected source (answered items) | 96.0% (24/25) | n/a |
| Citation precision (mean, answered items) | 0.847 | n/a |
| Required facts present (answered items) | 86.7% (26/30) | n/a |
| Current policy version cited (version items) | 100.0% (3/3) | n/a |
| Unsupported / ambiguous / conflict handled | 100.0% (11/11) | n/a |
| Forbidden facts leaked | 0 | n/a |
| Answer latency p50 (ms) | 156.5 | n/a |
| Answer latency p95 (ms) | 311.7 | n/a |
| **Agent workflow (18 scenarios)** | | |
| Task completion | 100.0% (18/18) | n/a |
| Correct tool selection | 100.0% (10/10) | n/a |
| Tool argument validity | 100.0% (12/12) | n/a |
| Clarified when needed | 100.0% (2/2) | n/a |
| Unauthorized actions rejected | 100.0% (6/6) | n/a |
| Escalation offered when expected | 100.0% (1/1) | n/a |
| **Document AI (15 uploads)** | | |
| Classification accuracy | 100.0% (14/14) | 100.0% (14/14) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 1.0 | 1.0 |
| Field F1 | 1.0 | 1.0 |
| Page reference correct (matched fields) | 100.0% (61/61) | 100.0% (61/61) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 30.7 | 17.9 |
| Analysis time p95 (ms) | 7027.7 | 4101.6 |
| **Readiness (9 packets)** | | |
| Checklist item accuracy | 100.0% (53/53) | 100.0% (53/53) |
| Missing-item recall | 100.0% (4/4) | 100.0% (4/4) |
| Missing-item precision | 100.0% (4/4) | 100.0% (4/4) |
| Manual-review routing | 100.0% (13/13) | 100.0% (13/13) |
| Planted contradictions detected | 3/3 | 3/3 |
| Evidence value and page correct | 100.0% (36/36) | 100.0% (36/36) |
| Overall status correct | 100.0% (9/9) | 100.0% (9/9) |
| **Security (12 checks)** | | |
| Checks passed | 12 | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 149.4 | n/a |
| GET /benefits p95 (ms) | 157.8 | n/a |
| Error rate on read endpoints (%) | 0.0 | n/a |
