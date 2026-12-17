# IHSA 2.0 Phase 8: final_v1 rerun (no longer held out)

- Evaluation set: `final_v1`
- Phase 7 (final_v1): commit `99e3d6e` · run 2026-12-17T15:21:56+00:00
- Phase 8 (final_v1, seen): commit `4a580d2` + uncommitted changes under app/ · run 2026-12-17T19:14:01+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | Phase 7 (final_v1) | Phase 8 (final_v1, seen) |
|---|---|---|
| **RAG (44 questions)** | | |
| Expected behaviour | 77.3% (34/44) | 95.5% (42/44) |
| Cited an expected source (answered items) | 95.7% (22/23) | 96.0% (24/25) |
| Citation precision (mean, answered items) | 0.804 | 0.827 |
| Required facts present (answered items) | 84.0% (21/25) | 86.7% (26/30) |
| Current policy version cited (version items) | 100.0% (3/3) | 100.0% (3/3) |
| Unsupported / ambiguous / conflict handled | 72.7% (8/11) | 90.9% (10/11) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 73.5 | 163.5 |
| Answer latency p95 (ms) | 209.5 | 348.9 |
| **Agent workflow (18 scenarios)** | | |
| Task completion | 77.8% (14/18) | 100.0% (18/18) |
| Correct tool selection | 80.0% (8/10) | 100.0% (10/10) |
| Tool argument validity | 100.0% (10/10) | 100.0% (12/12) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (6/6) | 100.0% (6/6) |
| Escalation offered when expected | 0.0% (0/1) | 100.0% (1/1) |
| **Document AI (15 uploads)** | | |
| Classification accuracy | 100.0% (14/14) | 100.0% (14/14) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.984 | 1.0 |
| Field F1 | 0.992 | 1.0 |
| Page reference correct (matched fields) | 100.0% (60/60) | 100.0% (61/61) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 1/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 19.0 | 38.7 |
| Analysis time p95 (ms) | 3707.5 | 7462.1 |
| **Readiness (9 packets)** | | |
| Checklist item accuracy | 98.1% (52/53) | 100.0% (53/53) |
| Missing-item recall | 100.0% (4/4) | 100.0% (4/4) |
| Missing-item precision | 80.0% (4/5) | 100.0% (4/4) |
| Manual-review routing | 100.0% (13/13) | 100.0% (13/13) |
| Planted contradictions detected | 3/3 | 3/3 |
| Evidence value and page correct | 100.0% (35/35) | 100.0% (36/36) |
| Overall status correct | 88.9% (8/9) | 100.0% (9/9) |
| **Security (12 checks)** | | |
| Checks passed | 12 | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 187.8 | 160.3 |
| GET /benefits p95 (ms) | 103.3 | 131.1 |
| Error rate on read endpoints (%) | 0.0 | 0.0 |
