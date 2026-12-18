# IHSA 2.0 Phase 13 on held-out final_v4

- Evaluation set: `final_v4`
- Before Phase 13: commit `9c6e58e` · run 2026-12-18T06:01:25+00:00
- After Phase 13: commit `9c6e58e` + uncommitted changes under app/ · run 2026-12-18T06:20:09+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Before Phase 13 | After Phase 13 |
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
| Classification accuracy | 6.2% (1/16) | 62.5% (10/16) |
| Field precision (exact match) | 0.0 | 0.923 |
| Field recall (exact match) | 0.0 | 0.61 |
| Field F1 | n/a | 0.735 |
| Page reference correct (matched fields) | n/a | 100.0% (36/36) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 33.4 | 88.0 |
| Analysis time p95 (ms) | 3002.0 | 5342.6 |
| **Readiness (7 packets)** | | |
| Checklist item accuracy | 17.5% (7/40) | 62.5% (25/40) |
| Missing-item recall | 0.0% (0/3) | 66.7% (2/3) |
| Missing-item precision | 0.0% (0/24) | 15.4% (2/13) |
| Manual-review routing | 77.8% (7/9) | 77.8% (7/9) |
| Planted contradictions detected | 0/1 | 0/1 |
| Evidence value and page correct | n/a | 100.0% (21/21) |
| Overall status correct | 42.9% (3/7) | 42.9% (3/7) |
| **Security (12 checks)** | | |
| Checks passed | 11 | 11 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
