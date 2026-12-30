# Denial Explanation Assistant, Phase 7: testing strategy

The plan was drawn up at the start of Phase 7, after the audit and before any new measurement. This document was written down afterwards, on 2026-12-30,
together with the [report](phase-7-report.md).

## 1. What the audit found

| Area | State before Phase 7 | Gap |
|---|---|---|
| Backend tests | 1,429 passing, statement coverage 94% | No branch coverage. Weakest: embedding adapter 60%, job worker 68%, health checks 70%, translation 72%, text recognition 76% |
| Frontend tests | 247 passing | Coverage never measured. Dropping a file was untested |
| Browser tests | 32 passing | No scenario with two plan documents that both apply, no keyboard-only run, no audit history of a notice |
| Reason classification | 55 of 60 on the Phase 3 set | Set written by the author of the rules, so other wordings were untested |
| Explanations | 40 notices from Phase 4 | The checks on sentences from a language model were only tested with single examples |
| Languages | Labels complete, values and quotes compared | No native speaker has read the Telugu or Hindi |
| Tests themselves | No skipped or focused tests in the frontend, no fixed waits, no duplicate names in a file | None |
| Outside services | No live language model or translation provider was ever called | Can't be closed without a key and a privacy decision |

IHSA has no self-registration and no refresh tokens, so there is nothing to test there.

## 2. Rules for a fair measurement

1. New test sets are written first, then hashed, and scored once. That first result is the one to quote.
2. After a fix, the same set only shows that nothing broke. A new set is needed to show that the fix works in general.
3. Labels are never changed after scoring. Difficult and ambiguous items stay in.
4. Results are kept apart by kind: automated, checked by a person, simulated, real provider, not verified. There is no overall score.
5. A failing test is fixed or explained, never removed.

## 3. Environment

| Part | Used |
|---|---|
| Python / Node | 3.12 / 24 |
| Database | PostgreSQL 18, a separate empty database for every run, dropped or rebuilt each time |
| Data | Synthetic only |
| Backend tests | Deterministic word-count embedding, no text recognition, no language model |
| Evaluations and browser tests | The real local embedding model `BAAI/bge-small-en-v1.5`, and in the browser tests the local text recognition |
| Outside providers | Simulated. Nothing is sent out |

Settings: `TEST_DATABASE_URL` for the backend tests, `backend/.env` for scripts and browser tests (see `.env.example`). Never put a real secret in a report.

## 4. Commands

From `backend/`:

```
python -m pytest --cov=app --cov-branch
python -m scripts.evaluate_denial_evidence --data denials_v3 --set test
python -m scripts.evaluate_retrieval
python -m scripts.evaluate_denial_explanations --data explanations_v2 --set test
python -m scripts.evaluate_rewording_checks --set rewordings-2
python -m scripts.evaluate_reason_similarity
python -m scripts.measure_denial_performance
```

From `frontend/`:

```
npm run test:coverage
npm run e2e
```

The browser tests need a prepared backend, see `frontend/e2e/README.md`. Optional: tests with the real embedding model run when the model is in `.local/models`.
