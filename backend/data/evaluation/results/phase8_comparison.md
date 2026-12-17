# IHSA 2.0 Phase 8: before and after on held-out final_v2

- Evaluation set: `final_v2`
- Before Phase 8: commit `4a580d2` · run 2026-12-17T18:34:20+00:00
- After Phase 8: commit `4a580d2` + uncommitted changes under app/ · run 2026-12-17T19:11:34+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Before Phase 8 | After Phase 8 |
|---|---|---|
| **RAG (45 questions)** | | |
| Expected behaviour | 77.8% (35/45) | 93.3% (42/45) |
| Cited an expected source (answered items) | 92.0% (23/25) | 92.0% (23/25) |
| Citation precision (mean, answered items) | 0.787 | 0.793 |
| Required facts present (answered items) | 67.7% (21/31) | 84.4% (27/32) |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | 50.0% (3/6) | 83.3% (5/6) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 174.0 | 89.0 |
| Answer latency p95 (ms) | 441.2 | 214.6 |
| **Agent workflow (20 scenarios)** | | |
| Task completion | 70.0% (14/20) | 95.0% (19/20) |
| Correct tool selection | 81.8% (9/11) | 100.0% (11/11) |
| Tool argument validity | 100.0% (11/11) | 100.0% (14/14) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (5/5) | 100.0% (5/5) |
| Escalation offered when expected | 66.7% (2/3) | 100.0% (3/3) |
| **Document AI (12 uploads)** | | |
| Classification accuracy | 72.7% (8/11) | 72.7% (8/11) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.453 | 0.472 |
| Field F1 | 0.623 | 0.641 |
| Page reference correct (matched fields) | 100.0% (24/24) | 100.0% (25/25) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 36.0 | 16.0 |
| Analysis time p95 (ms) | 4593.1 | 2993.3 |
| **Readiness (5 packets)** | | |
| Checklist item accuracy | 51.7% (15/29) | 62.1% (18/29) |
| Missing-item recall | 100.0% (2/2) | 100.0% (2/2) |
| Missing-item precision | 14.3% (2/14) | 18.2% (2/11) |
| Manual-review routing | 100.0% (6/6) | 100.0% (6/6) |
| Planted contradictions detected | 1/1 | 1/1 |
| Evidence value and page correct | 100.0% (8/8) | 100.0% (11/11) |
| Overall status correct | 40.0% (2/5) | 40.0% (2/5) |
| **Security (12 checks)** | | |
| Checks passed | n/a | n/a |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | n/a |
| GET /benefits p95 (ms) | n/a | n/a |
| Error rate on read endpoints (%) | n/a | n/a |
