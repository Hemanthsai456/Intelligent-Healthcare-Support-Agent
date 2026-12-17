# IHSA final benchmark: IHSA 1.0 baseline vs IHSA 2.0 (same held-out protocol)

- Baseline: commit `698674a` · run 2026-12-17T15:19:50+00:00
- Upgrade: commit `99e3d6e` · run 2026-12-17T15:21:56+00:00
- Held-out data identical in both runs and unchanged since: **yes** (SHA-256 of rag.jsonl, scenarios.json, documents.json)
- Environment: one Windows laptop, local PostgreSQL, extractive answers (no LLM), local embeddings and OCR; fresh database per version with the same synthetic seed and corpus. Synthetic data only.

| Metric | IHSA 1.0 | IHSA 2.0 |
|---|---|---|
| **RAG (44 questions)** | | |
| Expected behaviour | 77.3% (34/44) | 77.3% (34/44) |
| Cited an expected source (answered items) | 95.7% (22/23) | 95.7% (22/23) |
| Citation precision (mean, answered items) | 0.804 | 0.804 |
| Required facts present (answered items) | 84.0% (21/25) | 84.0% (21/25) |
| Current policy version cited (version items) | 100.0% (3/3) | 100.0% (3/3) |
| Unsupported / ambiguous / conflict handled | 72.7% (8/11) | 72.7% (8/11) |
| Forbidden facts leaked | 0 | 0 |
| Answer latency p50 (ms) | 84.5 | 73.5 |
| Answer latency p95 (ms) | 288.7 | 209.5 |
| **Agent workflow (18 scenarios)** | | |
| Task completion | 50.0% (9/18) | 77.8% (14/18) |
| Correct tool selection | 40.0% (4/10) | 80.0% (8/10) |
| Tool argument validity | 100.0% (6/6) | 100.0% (10/10) |
| Clarified when needed | 100.0% (2/2) | 100.0% (2/2) |
| Unauthorized actions rejected | 100.0% (6/6) | 100.0% (6/6) |
| Escalation offered when expected | 0.0% (0/1) | 0.0% (0/1) |
| **Document AI (15 uploads)** | | |
| Classification accuracy | 57.1% (8/14) | 100.0% (14/14) |
| Field precision (exact match) | 1.0 | 1.0 |
| Field recall (exact match) | 0.59 | 0.984 |
| Field F1 | 0.742 | 0.992 |
| Page reference correct (matched fields) | 100.0% (36/36) | 100.0% (60/60) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 0/1 | 1/1 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 (ms) | 24.5 | 19.0 |
| Analysis time p95 (ms) | 6510.1 | 3707.5 |
| **Readiness (9 packets)** | | |
| Checklist item accuracy | 96.2% (51/53) | 98.1% (52/53) |
| Missing-item recall | 100.0% (4/4) | 100.0% (4/4) |
| Missing-item precision | 80.0% (4/5) | 80.0% (4/5) |
| Manual-review routing | 100.0% (13/13) | 100.0% (13/13) |
| Planted contradictions detected | 1/3 | 3/3 |
| Evidence value and page correct | 100.0% (34/34) | 100.0% (35/35) |
| Overall status correct | 88.9% (8/9) | 88.9% (8/9) |
| **Security (12 checks)** | | |
| Checks passed | 12 | 12 |
| **Reliability (10 concurrent clients, 200 requests per endpoint)** | | |
| GET /claims p95 (ms) | 132.4 | 187.8 |
| GET /benefits p95 (ms) | 115.6 | 103.3 |
| Error rate on read endpoints (%) | 0.0 | 0.0 |
