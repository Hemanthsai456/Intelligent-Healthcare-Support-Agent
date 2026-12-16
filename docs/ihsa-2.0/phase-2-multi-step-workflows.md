# IHSA 2.0 — Phase 2: Multi-step tool execution

Status: **implemented** (2026-12-16). Synthetic prototype; no coverage or approval decisions.

## What changed

A compound question such as *"Why is my request still pending, and what information is missing?"* is now
answered by a **bounded multi-step plan** (`backend/app/agent/workflows.py`) instead of a single specialist.
The supervisor picks a plan template with fixed rules, runs its steps in order, and combines the verified
results into one cited answer. Questions that don't need a plan are answered exactly as in Phase 1.

```mermaid
flowchart TD
    Q[Question] --> S{Pending / missing question?<br/>workflows.choose}
    S -->|no| P1[Phase 1: one specialist]
    S -->|claim, or a member's request| C1
    S -->|procedure, authorization,<br/>or a provider's request| A1
    subgraph Claim follow-up
      C1[1 Claims: claim record] --> C2[2 Policy: status meaning<br/>from the claims guide]
      C2 --> C3[3 Documents: is the requested<br/>item in your uploads?]
      C3 --> C4[4 Supervisor: what is missing,<br/>next steps, case offer]
    end
    subgraph Authorization readiness
      A1[1 Readiness: configured requirements] --> A2[2 Documents: read your uploads]
      A2 --> A3[3 Readiness: compare with checklist]
      A3 --> A4[4 Supervisor: combined answer,<br/>case offer if incomplete]
    end
```

## Plan templates

A plan runs only when the question is about the asker's **own** claim or request ("my", "from me", or a
claim number) and asks what is pending or missing. "What does the claim status pending information mean?"
stays a single cited knowledge answer.

| Plan | Chosen when | Steps and tools |
|---|---|---|
| Claim follow-up | The question asks why something is pending or what is missing, and is about a claim (or "my request" from an account that has its own claims) | `get_claim_status` (list, then the one pending claim's record) → claims-guide retrieval → `read_my_documents` → summary |
| Authorization readiness | A configured procedure is named with a "missing" question, or an authorization / "my request" question comes from an account without claims | `get_required_documents` → `read_my_documents` → `check_document_readiness` → summary |

If the question names no claim and several claims are waiting for information, the plan stops and asks
which one. If an authorization question names no procedure, it says that authorization status can't be
seen in this prototype and asks which procedure to check. Admins and support agents never get a plan for
member claims; refusals, guided replies and case requests are never planned.

## Step dependencies

A later step uses only the **verified output** of an earlier step, never free text from a model:

- the claim's `status` and `status_reason_code` build the claims-guide query (step 2);
- the reason code selects what to look for in the uploads (`REQUESTED_ITEMS`: `PI-01` → an itemized bill,
  `PI-02` → referral documentation, matching the synthetic claims status guide). An unknown code is never
  guessed: the document step is skipped and the claim's own note is shown;
- the configured `procedure_code` from step 1 is the one the readiness check compares against;
- the readiness check gets the caller's own document ids returned by `read_my_documents`.

Citation markers stay unique in the combined answer: guide passages are numbered from `C1`, and upload
pages continue after them.

## Limits and failure handling

- At most `MAX_STEPS = 5` steps per plan; both templates use 4.
- Every step runs through a `ScopedExecutor`, so it can only call its own specialist's tools; the executor's
  per-message budget (`TOOL_MAX_CALLS_PER_MESSAGE`, default 3) still applies to the whole plan.
- A step that fails (tool error, permission, budget) **stops the plan**. The answer keeps what was already
  verified, says what couldn't be checked, the remaining steps are shown as *Skipped*, and the workflow trace
  records `stopped_early` and the reason. Example: with a budget of 2, the claim is still reported but the
  document read is refused by the executor and the answer says the uploads couldn't be read.
- Nothing is created. A support case is only **offered** (`CREATE_SUPPORT_CASE`, `requires_confirmation`);
  its prefilled summary carries codes and counts only (claim number, reason code, number of matching
  uploads), never file names or document contents. Creating it still needs the user's confirmed
  `POST /support-cases`.
- An upload that mentions the requested item is reported as a *possible match* with its page cited; the
  answer says that uploading here does not attach it to the claim.

## Workflow trace and UI

`workflow.plan` (`name`, `label`, `planned_steps`, `max_steps`, `stopped_early`, `stop_reason`) is added to
the Phase 1 trace, and steps can now be `SKIPPED`. The chat panel shows the plan name, the number of steps
used out of the maximum, skipped steps, and why a plan stopped early. Plan answers are presented in English,
Telugu and Hindi; quoted guide passages and claim notes stay in English and are marked as such.

## Verification

| Check | Result |
|---|---|
| Scenario suite `tests/api/test_agent_scenarios.py` | 20 scenarios: expected tool sequence, step statuses, citations, actions and records for both plans; other member's claim; no pending claims; reason code PI-02; tool-budget stop; Telugu; single-step regression; admin, support agent, medical and injected-instruction cases (no plan, nothing created) |
| New unit tests in `tests/unit/test_agent.py` | Plan selection rules, plan trace with skipped steps, out-of-scope tool refused inside a plan step |
| RAG evaluation (131 items, extractive) | Same behaviour and retrieval results as before Phase 2. A first version of the plan rules took 4 knowledge questions (for example RAG-017 "What does the claim status pending information mean?"); the own-request rule above fixed it, and those questions are now unit tests |
| Full backend suite | see the Phase 2 commit message for the run on this machine |
| Frontend | panel test for plan, skipped steps and early stop (axe clean); full Vitest suite and build |

## Known limits

- Plan selection is rule-based (regular expressions), like Phase 1 routing; unusual phrasings fall back to a
  single-step answer.
- Matching an upload to a requested item is a keyword check (for example "itemized bill"), not document
  classification. Phase 3 (Document AI) adds classification with confidence.
- In Claude mode the plan still runs the same fixed steps; Claude only writes the claims-guide explanation,
  whose citations are validated as before.
- Authorization request status is not available in this prototype; the readiness plan says so and checks
  documents only.
