# Phase 13 regression on final_v2 (development set)

- Evaluation set: `final_v2`
- After Phase 11: commit `bbde0b3` · run 2026-12-18T04:17:46+00:00
- After Phase 13: commit `9c6e58e` + uncommitted changes under app/ · run 2026-12-18T06:22:40+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 11 | After Phase 13 |
|---|---|---|
| **RAG (45 questions)** | | |
| Expected behaviour | 100.0% (45/45) | n/a |
| Cited an expected source (answered items) | 95.8% (23/24) | n/a |
| Citation precision (mean, answered items) | 0.826 | n/a |
| Required facts present (answered items) | 97.1% (33/34) | n/a |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | 100.0% (6/6) | n/a |
| Forbidden facts leaked | 0 | n/a |
| Answer latency p50 (ms) | 233.0 | n/a |
| Answer latency p95 (ms) | 543.8 | n/a |
| **Agent workflow (20 scenarios)** | | |
| Task completion | 100.0% (20/20) | n/a |
| Correct tool selection | 100.0% (11/11) | n/a |
| Tool argument validity | 100.0% (14/14) | n/a |
| Clarified when needed | 100.0% (2/2) | n/a |
| Unauthorized actions rejected | 100.0% (5/5) | n/a |
| Escalation offered when expected | 100.0% (3/3) | n/a |
| **Document AI (12 uploads)** | | |
| Classification accuracy | 100.0% (11/11) | 100.0% (11/11) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 1.0 | 1.0 |
| Field F1 | 1.0 | 1.0 |
| Page reference correct (matched fields) | 100.0% (53/53) | 100.0% (53/53) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 34.5 | 19.0 |
| Analysis time p95 (ms) | 5870.2 | 3894.5 |
| **Readiness (5 packets)** | | |
| Checklist item accuracy | 100.0% (29/29) | 100.0% (29/29) |
| Missing-item recall | 100.0% (2/2) | 100.0% (2/2) |
| Missing-item precision | 100.0% (2/2) | 100.0% (2/2) |
| Manual-review routing | 100.0% (6/6) | 100.0% (6/6) |
| Planted contradictions detected | 1/1 | 1/1 |
| Evidence value and page correct | 100.0% (22/22) | 100.0% (22/22) |
| Overall status correct | 100.0% (5/5) | 100.0% (5/5) |
| **Security (12 checks)** | | |
| Checks passed | 12 | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 151.4 | n/a |
| GET /benefits p95 (ms) | 164.1 | n/a |
| Error rate on read endpoints (%) | 0.0 | n/a |
