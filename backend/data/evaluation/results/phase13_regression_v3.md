# Phase 13 on final_v3 (now a development set)

- Evaluation set: `final_v3`
- After Phase 11 (held-out then): commit `bbde0b3` · run 2026-12-18T04:55:12+00:00
- After Phase 13 (development now): commit `9c6e58e` + uncommitted changes under app/ · run 2026-12-18T06:23:15+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 11 (held-out then) | After Phase 13 (development now) |
|---|---|---|
| **RAG (48 questions)** | | |
| Expected behaviour | 89.6% (43/48) | n/a |
| Cited an expected source (answered items) | 96.0% (24/25) | n/a |
| Citation precision (mean, answered items) | 0.887 | n/a |
| Required facts present (answered items) | 85.7% (30/35) | n/a |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | 83.3% (5/6) | n/a |
| Forbidden facts leaked | 0 | n/a |
| Answer latency p50 (ms) | 151.0 | n/a |
| Answer latency p95 (ms) | 368.4 | n/a |
| **Agent workflow (20 scenarios)** | | |
| Task completion | 85.0% (17/20) | n/a |
| Correct tool selection | 90.0% (9/10) | n/a |
| Tool argument validity | 100.0% (12/12) | n/a |
| Clarified when needed | 100.0% (2/2) | n/a |
| Unauthorized actions rejected | 100.0% (5/5) | n/a |
| Escalation offered when expected | 100.0% (3/3) | n/a |
| **Document AI (14 uploads)** | | |
| Classification accuracy | 38.5% (5/13) | 100.0% (13/13) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.276 | 0.931 |
| Field F1 | 0.432 | 0.964 |
| Page reference correct (matched fields) | 100.0% (16/16) | 100.0% (54/54) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 36.0 | 39.0 |
| Analysis time p95 (ms) | 8304.1 | 5639.1 |
| **Readiness (6 packets)** | | |
| Checklist item accuracy | 35.3% (12/34) | 97.1% (33/34) |
| Missing-item recall | 33.3% (1/3) | 100.0% (3/3) |
| Missing-item precision | 5.9% (1/17) | 75.0% (3/4) |
| Manual-review routing | 100.0% (7/7) | 100.0% (7/7) |
| Planted contradictions detected | n/a | n/a |
| Evidence value and page correct | 100.0% (4/4) | 100.0% (25/25) |
| Overall status correct | 50.0% (3/6) | 83.3% (5/6) |
| **Security (12 checks)** | | |
| Checks passed | 12 | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 147.4 | n/a |
| GET /benefits p95 (ms) | 154.2 | n/a |
| Error rate on read endpoints (%) | 0.0 | n/a |
