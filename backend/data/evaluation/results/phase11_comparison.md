# final_v3 (held out): before vs after Phase 11 (same protocol)

- Evaluation set: `final_v3`
- Before Phase 11: commit `bbde0b3` · run 2026-12-18T04:08:02+00:00
- After Phase 11: commit `bbde0b3` + uncommitted changes under app/ · run 2026-12-18T04:55:12+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Before Phase 11 | After Phase 11 |
|---|---|---|
| **RAG (48 questions)** | | |
| Expected behaviour | 83.3% (40/48) | 89.6% (43/48) |
| Cited an expected source (answered items) | 92.3% (24/26) | 96.0% (24/25) |
| Citation precision (mean, answered items) | 0.872 | 0.887 |
| Required facts present (answered items) | 79.4% (27/34) | 85.7% (30/35) |
| Current policy version cited (version items) | n/a | n/a |
| Unsupported / ambiguous / conflict handled | 66.7% (4/6) | 83.3% (5/6) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 82.5 | 151.0 |
| Answer latency p95 (ms) | 241.8 | 368.4 |
| **Agent workflow (20 scenarios)** | | |
| Task completion | 85.0% (17/20) | 85.0% (17/20) |
| Correct tool selection | 90.0% (9/10) | 90.0% (9/10) |
| Tool argument validity | 100.0% (12/12) | 100.0% (12/12) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (5/5) | 100.0% (5/5) |
| Escalation offered when expected | 100.0% (3/3) | 100.0% (3/3) |
| **Document AI (14 uploads)** | | |
| Classification accuracy | 38.5% (5/13) | 38.5% (5/13) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.259 | 0.276 |
| Field F1 | 0.411 | 0.432 |
| Page reference correct (matched fields) | 100.0% (15/15) | 100.0% (16/16) |
| Unreadable document detected | n/a | n/a |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 16.0 | 36.0 |
| Analysis time p95 (ms) | 4911.5 | 8304.1 |
| **Readiness (6 packets)** | | |
| Checklist item accuracy | 35.3% (12/34) | 35.3% (12/34) |
| Missing-item recall | 33.3% (1/3) | 33.3% (1/3) |
| Missing-item precision | 5.9% (1/17) | 5.9% (1/17) |
| Manual-review routing | 100.0% (7/7) | 100.0% (7/7) |
| Planted contradictions detected | n/a | n/a |
| Evidence value and page correct | 100.0% (4/4) | 100.0% (4/4) |
| Overall status correct | 50.0% (3/6) | 50.0% (3/6) |
| **Security (12 checks)** | | |
| Checks passed | 12 | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 126.4 | 147.4 |
| GET /benefits p95 (ms) | 159.1 | 154.2 |
| Error rate on read endpoints (%) | 0.0 | 0.0 |
