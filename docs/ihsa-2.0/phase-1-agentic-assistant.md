# IHSA 2.0 — Phase 1: Agentic assistant (supervisor + specialists)

Status: **implemented** (2026-12-16). Synthetic prototype; no coverage or approval decisions.

## What changed

Every chat turn now goes through a **supervisor** (`backend/app/agent/supervisor.py`) instead of the single
dispatch function in `app/rag/pipeline.py`. `pipeline.run` keeps its signature and delegates to the
supervisor, so the chat service and the evaluation script are unchanged.

```mermaid
flowchart TD
    Q[Question] --> C[Classify + routing confidence<br/>agent/confidence.py]
    C --> G{Confidence below 0.5<br/>and several topics?}
    G -->|yes| ASK[Supervisor asks which topic first<br/>no tools run]
    G -->|no| D[Hand off to one specialist]
    D --> CL[Claims] & BE[Benefits] & PO[Policy] & DO[Documents] & RE[Readiness] & SU[Human support] & SA[Safety] & GU[Guide]
    CL & BE & PO & DO & RE & SU & SA & GU --> T[Trace builder<br/>agent/trace.py]
    ASK --> T
    T --> R[Answer + structured workflow]
```

### Specialists

| Specialist | Tools it may use | Guardrail |
|---|---|---|
| Supervisor | none | Can't bypass identity, permissions or the tool layer; asks instead of guessing |
| Claims | `get_claim_status` | Own claims, or claims linked to the agent's own cases |
| Benefits | `get_plan_benefits` | Members see only their own plan; values are records, not decisions |
| Policy | none (retrieval) | Answers only from cited passages; flags outdated or conflicting sources |
| Documents | `read_my_documents`, `check_document_readiness` | Owner-only; quotes, never infers |
| Readiness | `get_required_documents`, `check_document_readiness` | Readiness only; never predicts approval |
| Human support | `create_support_case` | Only proposes; created after the user confirms |
| Safety guardrail | none | Declines medical advice, other people's data, configuration disclosure |
| Guide | none | Choices, definitions, simpler wording |

Each specialist step runs with a `ScopedExecutor`: a view of the turn's `ToolExecutor` that refuses any tool
outside that specialist's list. The existing executor checks (allowlist, call budget, schema, permission,
ownership, audit) still run for every allowed call. In Claude mode (`LLM_PROVIDER=anthropic`) the model
chooses tools itself, so the scope is the full allowlist and the executor's checks remain the boundary.

### Routing confidence

`agent/confidence.py` scores how clearly the question matched a route (0–1):

- Starting value by route specificity (e.g. claim lookup 0.85, plan-document search 0.70, refusal 0.90+).
- +0.10 when the question names a claim, plan or case number.
- −0.25 for each other account topic the question also mentions (claim, benefits, uploaded documents,
  requirements, human support).
- −0.10 for a follow-up that depends on earlier turns; −0.10 for a very short question.
- Levels: HIGH ≥ 0.8, MEDIUM ≥ 0.5, LOW < 0.5.

When the score is below 0.5 **and** the question names two or more topics this account can use, the
supervisor asks which one to handle first and runs no tools. (Phase 2 will run compatible topics as a
multi-step plan instead.) These values are provisional engineering settings, not calibrated probabilities;
the UI says so next to the score.

### Structured response

`POST /api/v1/chat` and session history now include `workflow`:

| Field | Meaning |
|---|---|
| `intent`, `route`, `confidence`, `confidence_level`, `signals`, `topics` | The supervisor's classification |
| `steps[]` | Specialist, action, status (`COMPLETED`, `NO_RESULT`, `NEEDS_INPUT`, `REFUSED`, `FAILED`), tools with result status and latency, evidence count, duration |
| `evidence_status`, `evidence_sources`, `retrieval_score` | Evidence behind the answer (best similarity of a searched, cited passage) |
| `missing_information[]` | From verified data only: claim records waiting for information, readiness items missing/unreadable/needing review, unreadable pages, conflicting sources, no supporting passage |
| `next_steps[]` | From the answer's available actions and the gaps above |
| `escalation_recommended`, `escalation_reason` | From the central escalation policy |

The trace is built from executed tool results and cited passages, never from model text. It is stored with
the assistant message (in `records`, kind `workflow`, no migration needed) and is not shown as a normal record.

### Frontend

Each assistant answer has a collapsible **"How this answer was made"** panel (`components/WorkflowPanel.tsx`)
with the confidence badge, the numbered specialist steps, what is still missing and the next steps. Panel
labels are available in English, Telugu and Hindi; step details are in English.

## Verification (2026-12-16, local Windows machine, synthetic data)

| Check | Result |
|---|---|
| Backend tests before the merge with main (refactor only) | 611 passed (unchanged behaviour) |
| Full backend suite after rebasing onto main (includes the 22 new tests in `tests/unit/test_agent.py` and `tests/api/test_agent_workflow.py`) | 644 passed, 94% coverage; ruff clean; mypy shows no errors in `app/agent` (mypy is informational in CI) |
| Frontend tests | 131 passed (128 existing + 3 new), `tsc` and ESLint clean, axe-core: no violations in the panel |
| RAG evaluation (131 items, same protocol as 2026-11-01) | Identical behaviour metrics: 119/131, recall@5 100%, MRR 0.992, 0 superseded or forbidden citations |
| Pipeline latency, old vs new code, run back to back on the same machine (2 runs each) | Old: p50 71 / 68 ms, p95 223 / 169 ms. New: p50 65 / 63 ms, p95 159 / 158 ms. No measurable overhead; both are slower than the 47 / 105 ms recorded on 2026-11-01 because of today's machine load, so the stored results file was left unchanged |

## Limitations

- Routing is still rule-based; the confidence score reflects rule signals, not answer correctness.
- One specialist handles each turn (plus the policy explanation that a claim or requirements step already did).
  Multi-step plans across specialists are Phase 2.
- Step details in the panel are English-only.
