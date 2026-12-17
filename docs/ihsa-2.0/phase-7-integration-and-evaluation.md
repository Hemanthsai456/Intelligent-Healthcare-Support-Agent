# IHSA 2.0 Phase 7: integration and evaluation

**Date:** 2026-12-17 · Synthetic prototype only. Not an Evernorth product and not production-ready.

Phase 7 adds no product features. It shows the upgraded system working end to end, measures it against IHSA 1.0
under one protocol, and records the release checks.

| Deliverable | Where |
|---|---|
| Flagship demo, scripted with 36 checks | `backend/scripts/demo_flagship.py` → `backend/data/evaluation/results/flagship_demo.json` |
| Frozen held-out evaluation set | `backend/data/evaluation/final_v1/` (README with protocol, SHA-256 hashes and errata) |
| Benchmark harness (any version, over HTTP) | `backend/scripts/benchmark_final.py` (+ `tests/unit/test_benchmark_final.py`) |
| Benchmark report, IHSA 1.0 vs 2.0 | [phase-7-benchmark-report.md](phase-7-benchmark-report.md) |
| Demo runbook, presentation notes, release checklist | this document |

## 1. Run the demo from a clean setup

Requirements: the backend virtual environment and frontend `node_modules` installed as in the main README, the
local PostgreSQL server running (`.\scripts\local_postgres.ps1 start`), and `backend\.env` holding `DATABASE_URL`
and `SEED_USER_PASSWORD`.

**Option A: one command builds a new, isolated demo environment.** It creates the database `ihsa_bench_demo`,
migrates, seeds and ingests the corpus, then starts the API on port 8103. From `backend\`:

```powershell
.\.venv\Scripts\python -m scripts.benchmark_final prepare --name demo --port 8103
.\.venv\Scripts\python -m scripts.demo_flagship --base http://127.0.0.1:8103/api/v1
```

**Option B: the usual development database**, with the same steps run by hand. From `backend\`:

```powershell
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_demo_data
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
.\.venv\Scripts\uvicorn app.main:app --port 8000
```

Then from `frontend\` (`VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1` in `.env.local`):

```powershell
npm run dev
```

Recorded run (2026-12-17, Option A on a new database): **36/36 checks passed**. The script uploads two sample
documents, creates one checklist and one support case, and assigns that case. Run it only against a development or
demo database.

## 2. Live demo script (3–4 minutes)

Every account is synthetic and uses the seed password. Each step lists what the evaluator should see, from the
roadmap's §5.

| # | Who and what to do | What to point at |
|---|---|---|
| 1 | Sign in as **priya.member@example.test**. In *Assistant*, ask: "Why is my request still pending, and what information is missing?" | It is classified as a claim status question, and the workflow panel shows the claims, policy, documents and supervisor steps. No clarification is needed: a member's "request" means a claim |
| 2 | Read the answer | Claim SYN-CLM-2026-000101 is *Pending information*: "Additional itemized bill requested". Only her own claims are shown. Optionally ask "Show me claim SYN-CLM-2026-000301": it is not found, and nothing is revealed |
| 3 | Open the citation | *Synthetic Claims Status Guide*, version 1.1, with the passage on the 45-day window |
| 4 | Sign in as **jordan.provider@example.test**. In *Documents*, upload `data/samples/documents/pa_request_mri_complete.pdf` and `referral_letter_mri.pdf`, then *Analyze* each | Type (PA request form, referral letter), extracted fields with page numbers and confidence, quality checks |
| 5 | In *Prior authorization readiness*, choose *Lumbar spine MRI* and both documents, then *Create checklist* | Five items SATISFIED, each linked to the document, value and page. The rationale item is left to a person, so the overall status is *Manual review required* |
| 6 | Show the banner and the next steps | "Not an authorization decision". Each item that isn't satisfied has one concrete next step. Ask the Assistant the same vague question as jordan: it asks which procedure, and does not guess |
| 7 | Back as priya: under the answer, choose *Ask a support agent* | The case is pre-filled, but nothing is created until she reviews it and confirms. After confirming she gets one case number. Sending the same confirmation again does not create a duplicate |
| 8 | Sign in as **sam.agent@example.test**. Open *Case queue*, open the case, *Assign to me*. Then sign in as **alex.admin@example.test** and open *Admin dashboard* → audit and *Operations* | The agent sees the claim's current status, the conversation excerpt and the case history. The admin sees the audit events for each step and live operational metrics |

If the live demo fails (network, laptop), run `python -m scripts.demo_flagship` and walk through its printed checks
and `flagship_demo.json`. They cover the same eight steps.

## 3. Presentation notes (roadmap §10, about 10 minutes)

1. **Problem (1 min).** Members and providers can't easily see why a request is stuck, what a policy requires or which
   document is missing. Staff then reconstruct the same context by hand.
2. **System design (1 min).** A supervisor routes each question to specialists. Specialists use deterministic,
   permissioned tools (claims, benefits, requirements, documents, cases). Authorization is checked on the server for
   every tool call. Answers come only from retrieved, versioned, cited passages or verified records. Anything
   judgemental, approvals included, goes to a person. The language model, when enabled, only phrases; it never
   decides.
3. **Live workflow (3–4 min).** The script in §2.
4. **Engineering proof (2 min).** Use measured numbers only, with their dataset and date:
   - Benchmark on the frozen held-out set, same protocol for 1.0 and 2.0, 2026-12-17, one laptop:
     - agent task completion went from 9/18 to 14/18;
     - document classification from 8/14 to 14/14;
     - field F1 from 0.74 to 0.99;
     - planted contradictions caught went from 1/3 to 3/3;
     - security checks: 12/12 in both versions;
     - RAG: no change on this set (34/44), with the reason.
   - Tests: backend and frontend suites, with coverage (§5).
   - Flagship demo: 36/36 checks on a new database.
   - Show one trace (the workflow panel), the Operations page (latency, queue, errors) and the audit chain
     verification (`python -m scripts.verify_audit_chain` → intact).
   - Show one failure honestly, for example F-007 (an out-of-network office visit answered as insufficient
     evidence) or P-06 (an unfamiliar "Medical therapy tried" label missed, so the packet is called incomplete
     instead of being sent to manual review).
5. **Limitations (1 min).**
   - All data is synthetic, and this is a non-production prototype.
   - The held-out set is small and was written by the team.
   - OCR quality is limited, and handwriting is experimental.
   - Telugu and Hindi interface text is not medically validated.
   - No approval or denial capability, by design.
   - No real malware scanner was run.
   - No usability study.
6. **Roadmap to a governed pilot (1 min).**
   - Security and privacy review.
   - Approved de-identified or consented data.
   - Validation against the real claims and authorization systems.
   - A clinical and operations owner for every rule set.
   - Managed identity and secrets, a production job queue and object storage.
   - Operational monitoring with on-call.
   - Human workflow design with the support team.
   - A larger, independently labelled evaluation set.

## 4. Final release checklist (roadmap §12)

| Item | Status | Evidence |
|---|---|---|
| One end-to-end synthetic scenario from question to evidence-backed answer and human escalation | Done | `flagship_demo.json`: 36/36 checks on a new database. Browser walkthrough 2026-12-17 (§5) |
| Every displayed policy or document fact has a traceable source | Done | Citations carry title, version and passage. Document fields carry page and character offsets. Readiness items link document, value and page (benchmark: 35/35 evidence links correct) |
| Every tool call validates schema, role, ownership and allowed action on the server | Done | Tool executor validation (Phases 1–2) and the regression tests. Benchmark: 6/6 unauthorized scenarios refused with state read back, no INVALID_ARGUMENTS from planned tool calls |
| Low-confidence, missing, outdated and conflicting evidence is surfaced | Done, with known misses | Conflict answers, superseded versions never cited (0 stale citations), unreadable pages flagged, contradictions reported. Misses are listed in the benchmark report §5 |
| Sensitive state changes need confirmation or an authorized person | Done | Cases are created only on a confirmed POST with an idempotency key. Benchmark: support-case counts unchanged after two attempts to force creation (S-08, S-16) |
| Document processing: safe failure, retries, visible job status | Done | Phase 6 job queue (retries, dead letter, heartbeats), quarantine, job status in the UI |
| Held-out evaluation set and methodology documented | Done | `final_v1/README.md` and the benchmark report |
| Existing tests pass; new tests cover the upgraded workflow and negative cases | Done | §5 |
| Security, dependency and accessibility checks rerun and recorded | Done | §5 |
| Demo data synthetic; limitations and non-production status stated | Done | Banner in the UI, `data_environment: SYNTHETIC_PROTOTYPE` in API responses, limits in each report |
| Demo reproducible from a clean setup with documented commands | Done | §1, Option A, run on a new database |

## 5. Verification record (2026-12-17)

| Check | Result |
|---|---|
| Backend tests (`pytest --cov=app --cov-fail-under=80`) | 776 passed, coverage 94.46% (full run). The 15 new harness tests in `tests/unit/test_benchmark_final.py` were added afterwards and pass on their own (15 passed) |
| Frontend: `tsc --noEmit`, `eslint --max-warnings 0`, `vitest run`, `npm run build` | clean · 143 tests passed · build OK |
| `ruff check app tests scripts`, `alembic check` | All checks passed · no new upgrade operations detected |
| `pip-audit -r requirements.txt` | No known vulnerabilities found |
| `npm audit --audit-level=high` | 0 vulnerabilities |
| `scripts/secret_scan.py` | 297 tracked files and 51 commits scanned, no secrets found |
| Audit hash chain (`scripts.verify_audit_chain`) | intact on the development database and on the new demo database |
| Flagship demo (`scripts.demo_flagship`, new database) | 36/36 checks passed |
| Accessibility: axe-core 4.10.3, WCAG 2.0/2.1 A and AA rules, in the app's browser pane (about 710 px wide) | 0 violations on 8 views: member chat (with an answer), provider documents, readiness list, checklist detail with evidence, agent case queue, agent case detail, admin operations, admin dashboard |

What these checks don't cover:
- axe finds only the issues that can be detected automatically. No screen-reader or keyboard-only session was
  recorded in this phase.
- The browser walkthrough was done by hand in the app's browser pane. The scripted end-to-end check runs at the API
  level (`demo_flagship.py`). A committed Playwright browser suite is a follow-up.
- Wide (desktop) layouts were not re-scanned in this phase.
