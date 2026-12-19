# IHSA 2.0 Phase 15: held-out final_v6

- Evaluation set: `final_v6`
- Before (a50a339): commit `a50a339` · run 2026-12-19T06:35:30+00:00
- After (Phase 15): commit `a50a339` + uncommitted changes under app/ · run 2026-12-19T06:42:27+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Before (a50a339) | After (Phase 15) |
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
| **Document AI (20 uploads)** | | |
| Classification accuracy | 94.7% (18/19) | 94.7% (18/19) |
| Field precision (exact match) | 0.986 | 1.0 |
| Field recall (exact match) | 0.972 | 0.958 |
| Field F1 | 0.979 | 0.979 |
| Page reference correct (matched fields) | 100.0% (70/70) | 100.0% (69/69) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | n/a | n/a |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 39.0 | 41.7 |
| Analysis time p95 (ms) | 2063.9 | 3737.6 |
| **Readiness (8 packets)** | | |
| Checklist item accuracy | 100.0% (45/45) | 100.0% (45/45) |
| Missing-item recall | 100.0% (3/3) | 100.0% (3/3) |
| Missing-item precision | 100.0% (3/3) | 100.0% (3/3) |
| Manual-review routing | 100.0% (9/9) | 100.0% (9/9) |
| Planted contradictions detected | n/a | n/a |
| Evidence value and page correct | 100.0% (40/40) | 100.0% (40/40) |
| Overall status correct | 100.0% (8/8) | 100.0% (8/8) |
| **Security (12 checks)** | | |
| Checks passed | 12 | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
