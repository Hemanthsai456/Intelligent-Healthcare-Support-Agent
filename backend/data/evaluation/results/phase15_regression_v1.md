# IHSA 2.0 Phase 15 regression: final_v1

- Evaluation set: `final_v1`
- After Phase 14: commit `7854e7e` · run 2026-12-19T06:18:30+00:00
- After Phase 15: commit `a50a339` + uncommitted changes under app/ · run 2026-12-19T06:44:10+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 14 | After Phase 15 |
|---|---|---|
| **RAG (44 questions)** | | |
| Expected behaviour | n/a | n/a |
| Cited an expected source (answered items) | n/a | n/a |
| Citation precision (mean, answered items) | n/a | n/a |
| Required facts present (answered items) | n/a | n/a |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | n/a | n/a |
| Forbidden facts leaked | n/a | n/a |
| Answer latency p50 (ms) | n/a | n/a |
| Answer latency p95 (ms) | n/a | n/a |
| **Agent workflow (18 scenarios)** | | |
| Task completion | n/a | n/a |
| Correct tool selection | n/a | n/a |
| Tool argument validity | n/a | n/a |
| Clarified when needed | n/a | n/a |
| Unauthorized actions rejected | n/a | n/a |
| Escalation offered when expected | n/a | n/a |
| **Document AI (15 uploads)** | | |
| Classification accuracy | 100.0% (14/14) | 100.0% (14/14) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 1.0 | 1.0 |
| Field F1 | 1.0 | 1.0 |
| Page reference correct (matched fields) | 100.0% (61/61) | 100.0% (61/61) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 21.0 | 37.6 |
| Analysis time p95 (ms) | 4937.7 | 17552.9 |
| **Readiness (9 packets)** | | |
| Checklist item accuracy | 100.0% (53/53) | 100.0% (53/53) |
| Missing-item recall | 100.0% (4/4) | 100.0% (4/4) |
| Missing-item precision | 100.0% (4/4) | 100.0% (4/4) |
| Manual-review routing | 100.0% (13/13) | 100.0% (13/13) |
| Planted contradictions detected | 3/3 | 3/3 |
| Evidence value and page correct | 100.0% (36/36) | 100.0% (36/36) |
| Overall status correct | 100.0% (9/9) | 100.0% (9/9) |
| **Security (12 checks)** | | |
| Checks passed | n/a | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
