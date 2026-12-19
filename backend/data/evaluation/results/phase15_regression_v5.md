# IHSA 2.0 Phase 15 regression: final_v5

- Evaluation set: `final_v5`
- After Phase 14 (held out then): commit `7854e7e` · run 2026-12-19T06:17:01+00:00
- After Phase 15: commit `a50a339` + uncommitted changes under app/ · run 2026-12-19T06:51:35+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | After Phase 14 (held out then) | After Phase 15 |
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
| Classification accuracy | 75.0% (12/16) | 100.0% (16/16) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.714 | 0.871 |
| Field F1 | 0.833 | 0.931 |
| Page reference correct (matched fields) | 100.0% (50/50) | 100.0% (61/61) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | n/a | n/a |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 35.0 | 174.5 |
| Analysis time p95 (ms) | 3516.2 | 11238.3 |
| **Readiness (10 packets)** | | |
| Checklist item accuracy | 86.0% (49/57) | 98.2% (56/57) |
| Missing-item recall | 50.0% (2/4) | 100.0% (4/4) |
| Missing-item precision | 33.3% (2/6) | 80.0% (4/5) |
| Manual-review routing | 91.7% (11/12) | 100.0% (12/12) |
| Planted contradictions detected | 1/1 | 1/1 |
| Evidence value and page correct | 100.0% (36/36) | 100.0% (45/45) |
| Overall status correct | 60.0% (6/10) | 90.0% (9/10) |
| **Security (12 checks)** | | |
| Checks passed | 12 | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
