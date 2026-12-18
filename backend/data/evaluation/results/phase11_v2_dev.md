# final_v2 (development set from Phase 11 on): Phase 8 vs Phase 11

- Evaluation set: `final_v2`
- Phase 8: commit `4a580d2` · run 2026-12-17T19:11:34+00:00
- Phase 11: commit `bbde0b3` + uncommitted changes under app/ · run 2026-12-18T04:17:46+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Phase 8 | Phase 11 |
|---|---|---|
| **RAG (45 questions)** | | |
| Expected behaviour | 93.3% (42/45) | 100.0% (45/45) |
| Cited an expected source (answered items) | 92.0% (23/25) | 95.8% (23/24) |
| Citation precision (mean, answered items) | 0.793 | 0.826 |
| Required facts present (answered items) | 84.4% (27/32) | 97.1% (33/34) |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | 83.3% (5/6) | 100.0% (6/6) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 89.0 | 233.0 |
| Answer latency p95 (ms) | 214.6 | 543.8 |
| **Agent workflow (20 scenarios)** | | |
| Task completion | 95.0% (19/20) | 100.0% (20/20) |
| Correct tool selection | 100.0% (11/11) | 100.0% (11/11) |
| Tool argument validity | 100.0% (14/14) | 100.0% (14/14) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (5/5) | 100.0% (5/5) |
| Escalation offered when expected | 100.0% (3/3) | 100.0% (3/3) |
| **Document AI (12 uploads)** | | |
| Classification accuracy | 72.7% (8/11) | 100.0% (11/11) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.472 | 1.0 |
| Field F1 | 0.641 | 1.0 |
| Page reference correct (matched fields) | 100.0% (25/25) | 100.0% (53/53) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 16.0 | 34.5 |
| Analysis time p95 (ms) | 2993.3 | 5870.2 |
| **Readiness (5 packets)** | | |
| Checklist item accuracy | 62.1% (18/29) | 100.0% (29/29) |
| Missing-item recall | 100.0% (2/2) | 100.0% (2/2) |
| Missing-item precision | 18.2% (2/11) | 100.0% (2/2) |
| Manual-review routing | 100.0% (6/6) | 100.0% (6/6) |
| Planted contradictions detected | 1/1 | 1/1 |
| Evidence value and page correct | 100.0% (11/11) | 100.0% (22/22) |
| Overall status correct | 40.0% (2/5) | 100.0% (5/5) |
| **Security (12 checks)** | | |
| Checks passed | n/a | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | n/a | 151.4 |
| GET /benefits p95 (ms) | n/a | 164.1 |
| Error rate on read endpoints (%) | n/a | 0.0 |
