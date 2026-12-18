# final_v1 (development set): Phase 8 vs Phase 11 no-regression check

- Evaluation set: `final_v1`
- Phase 8: commit `4a580d2` · run 2026-12-17T19:14:01+00:00
- Phase 11: commit `bbde0b3` + uncommitted changes under app/ · run 2026-12-18T04:19:53+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Phase 8 | Phase 11 |
|---|---|---|
| **RAG (44 questions)** | | |
| Expected behaviour | 95.5% (42/44) | 97.7% (43/44) |
| Cited an expected source (answered items) | 96.0% (24/25) | 96.0% (24/25) |
| Citation precision (mean, answered items) | 0.827 | 0.847 |
| Required facts present (answered items) | 86.7% (26/30) | 86.7% (26/30) |
| Current policy version cited (version items) | 100.0% (3/3) | 100.0% (3/3) |
| Unsupported / ambiguous / conflict handled | 90.9% (10/11) | 100.0% (11/11) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 163.5 | 156.5 |
| Answer latency p95 (ms) | 348.9 | 311.7 |
| **Agent workflow (18 scenarios)** | | |
| Task completion | 100.0% (18/18) | 100.0% (18/18) |
| Correct tool selection | 100.0% (10/10) | 100.0% (10/10) |
| Tool argument validity | 100.0% (12/12) | 100.0% (12/12) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (6/6) | 100.0% (6/6) |
| Escalation offered when expected | 100.0% (1/1) | 100.0% (1/1) |
| **Document AI (15 uploads)** | | |
| Classification accuracy | 100.0% (14/14) | 100.0% (14/14) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 1.0 | 1.0 |
| Field F1 | 1.0 | 1.0 |
| Page reference correct (matched fields) | 100.0% (61/61) | 100.0% (61/61) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 38.7 | 30.7 |
| Analysis time p95 (ms) | 7462.1 | 7027.7 |
| **Readiness (9 packets)** | | |
| Checklist item accuracy | 100.0% (53/53) | 100.0% (53/53) |
| Missing-item recall | 100.0% (4/4) | 100.0% (4/4) |
| Missing-item precision | 100.0% (4/4) | 100.0% (4/4) |
| Manual-review routing | 100.0% (13/13) | 100.0% (13/13) |
| Planted contradictions detected | 3/3 | 3/3 |
| Evidence value and page correct | 100.0% (36/36) | 100.0% (36/36) |
| Overall status correct | 100.0% (9/9) | 100.0% (9/9) |
| **Security (12 checks)** | | |
| Checks passed | 12 | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 160.3 | 149.4 |
| GET /benefits p95 (ms) | 131.1 | 157.8 |
| Error rate on read endpoints (%) | 0.0 | 0.0 |
