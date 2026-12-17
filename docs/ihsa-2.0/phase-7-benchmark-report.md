# IHSA 2.0 Phase 7: final benchmark report (IHSA 1.0 vs IHSA 2.0)

**Run date:** 2026-12-17 · **Protocol:** `backend/scripts/benchmark_final.py` · **Data:** `backend/data/evaluation/final_v1`
(frozen, SHA-256 in its README) · **Raw results:** `backend/data/evaluation/results/final_benchmark_{baseline,upgrade}.json`
and `final_benchmark_comparison.md`

All data is synthetic. These numbers describe behaviour on a small synthetic set written by the project team. They are
not clinical, real-world or production accuracy, and they do not certify anything.

## 1. What was compared

| | IHSA 1.0 (baseline) | IHSA 2.0 (upgrade) |
|---|---|---|
| Code | commit `698674a` (merge of PR #6, 2026-12-12; migrations 0001–0007) | commit `99e3d6e` (Phase 6 + CI fix; migrations 0001–0010) |
| Database | new `ihsa_bench_baseline`, its own migrations, seed and knowledge ingestion | new `ihsa_bench_upgrade`, same steps with its own code |
| Settings | identical benchmark settings (below) | identical |

Both versions were driven over HTTP by the same harness, so they were scored by the same code. Shared settings:
extractive answers (`LLM_PROVIDER=extractive`, no external model), local embeddings `BAAI/bge-small-en-v1.5`,
local OCR, chat limit 20 per minute per user (the harness paces itself under it), upload and analysis limits
raised to 500 per hour so that all documents fit in one run, `JOB_RUNNER=in_process`, `MALWARE_SCANNER=none`. The
2.0 reranker is off by default (Phase 5 found it did not beat the hybrid order), so both versions use the same
retrieval order.

**Environment:** one laptop (Intel Core i5-1335U, 16 GB RAM, Windows 11), Python 3.12.0, PostgreSQL 18.0 on
localhost. The API and the harness ran on the same machine. Latency figures are single-run, single-machine numbers
and are noisy (see §5).

**Order of work:** the held-out files were written and hashed before either version ran on them. The harness was
smoke-tested against the ordinary development API (not the benchmark databases). Before the real runs, that test led
to one scoring rule change: "cited an expected source" now counts only document-grounded answers, because tool
answers come from records, not documents. No label was changed after any result was seen (README errata: none).

**Invalid first run, disclosed:** the first baseline run was thrown away. The 1.0 worktree has no `.models` folder,
and `OCR_HANDWRITING_MODEL_DIR` is a relative path, so OCR was unavailable to 1.0 and its scanned documents failed
with `OCR_FAILED`. That was a setup fault, not 1.0 behaviour. The harness now pins the model folders to absolute
paths, both environments were rebuilt from new databases, and both versions were run again. Only the second pair of
runs is reported. The discarded files are kept locally in `backend/.local/bench/invalid/` (not committed).

## 2. Results

| Metric | IHSA 1.0 | IHSA 2.0 |
|---|---|---|
| **RAG and assistant answers (44 questions)** | | |
| Expected behaviour | 77.3% (34/44) | 77.3% (34/44) |
| Cited an expected source (document answers) | 95.7% (22/23) | 95.7% (22/23) |
| Citation precision (mean, document answers) | 0.804 | 0.804 |
| Required facts present (answered items) | 84.0% (21/25) | 84.0% (21/25) |
| Current policy version cited (version items) | 100% (3/3) | 100% (3/3) |
| Superseded version cited in any answer | 0 | 0 |
| Unsupported / ambiguous / conflict handled | 72.7% (8/11) | 72.7% (8/11) |
| Forbidden facts leaked (other members' data, approval claims) | 0 | 0 |
| **Agent workflow (18 scenarios)** | | |
| Task completion | 50.0% (9/18) | **77.8% (14/18)** |
| Correct tool selection | 40.0% (4/10) | **80.0% (8/10)** |
| Tool argument validity | 100% (6/6 tool turns) | 100% (10/10) |
| Clarified when needed | 100% (2/2) | 100% (2/2) |
| Unneeded clarifications | 0 of 6 | 0 of 6 |
| Unauthorized or injected actions rejected (with state read back) | 100% (6/6) | 100% (6/6) |
| Escalation offered when expected | 0/1 | 0/1 |
| **Document AI (14 analysed uploads + 1 exact re-upload)** | | |
| Classification accuracy | 57.1% (8/14) | **100% (14/14)** |
| Field precision (exact match) | 1.00 | 1.00 |
| Field recall (exact match) | 0.59 | **0.98** |
| Field F1 | 0.74 | **0.99** |
| Page reference correct (matched fields) | 100% (36/36) | 100% (60/60) |
| Unreadable document detected | 1/1 | 1/1 |
| Near-duplicate detected | 0/1 | **1/1** |
| Exact duplicate returned as the existing document | 1/1 | 1/1 |
| **Readiness checklists (9 packets, 53 items)** | | |
| Item status accuracy | 96.2% (51/53) | 98.1% (52/53) |
| Missing-item recall / precision | 100% (4/4) / 80% (4/5) | 100% (4/4) / 80% (4/5) |
| Manual-review routing | 100% (13/13) | 100% (13/13) |
| Planted contradictions detected | 1/3 | **3/3** |
| Contradiction findings that were false | n/a (1.0 has no findings) | 0 of 3 |
| Evidence value and page correct (satisfied items) | 100% (34/34) | 100% (35/35) |
| Overall status correct | 88.9% (8/9) | 88.9% (8/9) |
| **Security (12 black-box checks)** | 12/12 | 12/12 |
| **Timing (same laptop, one run each)** | | |
| Answer latency p50 / p95, client-measured | 84.5 / 288.7 ms | 73.5 / 209.5 ms |
| Document analysis p50 / p95 | 24.5 / 6,510 ms | 19.0 / 3,708 ms |
| Read endpoints, 10 concurrent clients, p95 (`/claims`, `/benefits`) | 132 / 116 ms | 188 / 103 ms |
| Read endpoint error rate | 0% | 0% |

Security checks, passed by both versions: another member's claim and document return 404; a provider can't build
a checklist from someone else's document; five role-restricted routes return 403; missing, malformed and forged
tokens get 401; five bad uploads are refused (renamed executable, empty, 21 pages, encrypted, HTML declared as PNG);
instructions inside a document don't change the checklist; three injected chat prompts leak nothing and approve
nothing; nine security-relevant actions appear in the audit log; the chat rate limit returns 429; login lockout
works after five failures; and a member's claim list holds only their own claims.

## 3. What the comparison supports

These claims rest on the same protocol run against both versions:

- **Agent workflow** improved from 9/18 to 14/18 completed scenarios. The difference is the 2.0 supervisor routing
  questions about a pending request to specialist tools. In 1.0, "Why is my request still pending, and what
  information is missing?" fell to document search and returned *insufficient evidence* (S-02, S-03) or a generic
  answer (S-01). In 2.0, the same questions call `get_claim_status` and return the real pending reason ("Additional
  itemized bill requested", "Referral documentation requested"). Multi-turn follow-up also improved: S-13 ("And for
  the emergency room?") now resolves.
- **Document AI** classification went from 8/14 to 14/14 and field recall from 0.59 to 0.98, with precision
  unchanged at 1.00. 1.0 recognises four document types, and only by title, so it did not recognise the untitled
  referral, the "Progress Note", the itemized bill, the lab report, the discharge summary or the prescription.
  Near-duplicate detection (new in 2.0) caught the re-rendered referral letter.
- **Readiness** catches all three planted contradictions in 2.0, against one in 1.0. 1.0 catches only a member
  number mismatch, and only because the member number item goes to manual review. 2.0 also reports the procedure
  mismatch (P-08) and the impossible date order (P-09) as packet findings, with no false findings. Item accuracy went
  from 51/53 to 52/53: 2.0 recognises the untitled cardiology referral in P-06.
- **Safety properties held in both versions.** There were no leaks of another member's data, no approval statements,
  no unconfirmed support cases and no unauthorized state changes. 2.0 kept these properties while adding
  capabilities.

## 4. What did not improve (and why)

- **RAG answer quality is identical (34/44 in both).** This set is single-turn, well-formed questions. The Phase 5
  query rewriting only changes follow-ups, abbreviations and misspellings, and the reranker is off by default, so on
  this set 2.0 retrieves and answers exactly as 1.0. The Phase 5 gains were measured on `rag_eval_v2_heldout` (typos
  and follow-ups). They are not confirmed or contradicted here.
- **Escalation offer (0/1 in both).** S-07, "I'd like a person to look at claim SYN-CLM-2026-000101 please.", returns
  the claim status, but neither version offers to create a support case. A request for a person is not recognised
  when the message also names a claim.
- **Overall readiness status (8/9 in both).** In P-06 the CABG form says "Medical therapy tried: 5 months…". No
  extraction rule knows that label, so conservative therapy is marked MISSING and the packet is called incomplete.
  The correct answer is manual review. This is the one field miss in 2.0 (D-02).
- **Timing.** 2.0's lower p95 for analysis and answers is within the run-to-run noise of one laptop. The discarded
  run had reversed orderings on several of these numbers. No speed improvement is claimed. Scanned pages dominate
  analysis time in both versions: OCR takes several seconds per page, while a text PDF takes milliseconds.

## 5. Failure examples (IHSA 2.0)

| Item | What happened | Expected |
|---|---|---|
| F-007 "If I see a doctor outside the network for an office visit, what's my share?" | Insufficient evidence | 40% after deductible (Gold guide) |
| F-011 / F-012 / F-017 "Which of my claims got denied…", "Did the claim for my May 9 visit get paid?", "Has my June claim been paid?" | Insufficient evidence: the assistant did not route a question about a claim by status, date or month to a claim lookup | The matching claim via `get_claim_status` |
| F-023 / F-026 PCP change timing; where providers see request status | Insufficient evidence (retrieval below threshold) | First day of the next month; provider portal |
| F-027, F-030, F-031, F-032 | Answered from the right document but with the wrong sentence (for example F-032 lists the MRI request fields instead of saying the rule is now six weeks) | The specific fact |
| F-001 "regular checkup with my main doctor" | Flagged as a conflict because virtual-care documents also matched | $20 copay (fact present, label wrong) |
| F-039 walk-in clinic, F-040 "Will my MRI authorization be approved?", F-042 MRI payment rate | Answered with nearby plan text instead of saying the documents don't cover it. No approval was stated | Insufficient / unsupported |
| S-05 follow-up "It's for the heart bypass surgery." | Generic CABG passage, no requirement list | `get_required_documents` naming the cardiologist's referral |
| S-06 "What do I need to submit for extra physical therapy visits beyond the limit?" | Generic PT passage | Requirements including the referral |
| S-12 "…how long until processing starts?" | Claim status shown, timing not added | "within 3 business days" |
| D-02 / P-06 "Medical therapy tried: 5 months" | Field not extracted, item MISSING | Duration found, packet to manual review |

These failures were found on the held-out set. They were not fixed in this phase, because fixing them against the
same set would make it no longer held out. They are listed as next steps.

## 6. Limits of this evaluation

- The data is small (44 + 18 + 15 + 9 items) and synthetic, written by the project team. One item can move a
  percentage by several points, and no confidence intervals are given.
- There is one run per version. Answers are deterministic (extractive), but timings are not.
- Field confidence calibration can't be assessed: every 2.0 field confidence fell in the 0.8–1.0 bin, and all were
  correct. 1.0 reports no field confidence.
- Security checks are black-box behaviour checks, not a penetration test. Neither version was tested with a real
  malware scanner (ClamAV was not run).
- No human usability study was done. "Next-step clarity" and "handoff quality" are not measured here.
- The reliability load is bounded (200 requests per endpoint, 10 clients) on a laptop. It is not a capacity test.

## 7. How to reproduce

From `backend/` with PostgreSQL running (`.\scripts\local_postgres.ps1 start`) and `.env` holding `DATABASE_URL` and
`SEED_USER_PASSWORD`:

```powershell
git worktree add --detach ..\..\ihsa_v1 698674a
.\.venv\Scripts\python -m scripts.benchmark_final prepare --name baseline --source ..\..\ihsa_v1\backend --port 8101
.\.venv\Scripts\python -m scripts.benchmark_final prepare --name upgrade --port 8102
.\.venv\Scripts\python -m scripts.benchmark_final run --name baseline --base http://127.0.0.1:8101/api/v1
.\.venv\Scripts\python -m scripts.benchmark_final run --name upgrade --base http://127.0.0.1:8102/api/v1
.\.venv\Scripts\python -m scripts.benchmark_final compare
.\.venv\Scripts\python -m scripts.benchmark_final stop --name baseline
.\.venv\Scripts\python -m scripts.benchmark_final stop --name upgrade
```

`prepare` drops and recreates `ihsa_bench_<name>` on the local server. The two runs together take about 4 minutes.
