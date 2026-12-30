# Testing and evaluation

How IHSA is tested, how to run the tests, and what came out. The details and all failures are in the [Phase 7 report](denial-assistant/phase-7-report.md);
an overview is in its [dashboard](denial-assistant/phase-7-dashboard.html).

All data is synthetic. Everything ran on one Windows PC with 12 logical processors and 16 GB.

## 1. What each kind of test uses

| Kind | Database | Embedding model | OCR | Language model |
|---|---|---|---|---|
| Unit tests | None | Simulated | Simulated | Simulated |
| Integration and API tests | Real PostgreSQL | Mostly simulated | Simulated | Simulated |
| Frontend tests | Backend simulated | – | – | – |
| Browser tests | Real | **Real** | **Real** (local) | None |
| Evaluations | Real | **Real** | Real where stated | None |
| Live language model, translation, S3, ClamAV | – | – | – | **Never tested** |

A passed test with a simulated service shows that IHSA handles the reply. It says nothing about the real service.

## 2. How to run them

Backend, from `backend/`, with the database running. **The tests delete everything in the database named by `TEST_DATABASE_URL`**, whose name must end in `_test`.

```powershell
.\.venv\Scripts\python -m pytest
```

```powershell
.\.venv\Scripts\python -m pytest --cov=app --cov-branch
```

One kind only: add `tests/unit`, `tests/integration` or `tests/api`.

Frontend, from `frontend/`:

```powershell
npm test
```

```powershell
npm run test:coverage
```

```powershell
npm run lint; npm run typecheck; npm run build
```

Browser tests: see [frontend/e2e](../frontend/e2e/README.md). Evaluations: see [the strategy](denial-assistant/phase-7-testing-strategy.md) and [AI and RAG](ai-and-rag.md#8-how-to-repeat-it).

## 3. Test suites

| Suite | Result on 2026-12-30, final version |
|---|---|
| Backend, real PostgreSQL | **1,483 passed, 2 skipped**, in 386 s. The two skipped ones need a real embedding model or a local secret file, which the test setup hides |
| Backend coverage | 93% of statements and branches together |
| Frontend | **253 passed** in 24 files. Types, lint and build without problems |
| Frontend coverage (Phase 7) | Statements 88.6%, branches 83.3% |
| Browser: Chrome, real backend, search model and local OCR | **39 of 39** on a new database, with automatic accessibility checks on the main screens |

Security tests are part of the backend suite. They try foreign records, forged tokens, bad files and orders hidden in documents. Nothing gave access: [security](security-and-privacy.md#8-what-was-tested).

## 4. Evaluations

| What | Data | Method | Result | Limit |
|---|---|---|---|---|
| Reasons for denial | 75 new notices | Exact set of categories, rules frozen before | **26 of 75**, micro F1 0.39, macro F1 0.40. No wrong category | The older set gave 55 of 60 and was too optimistic |
| Search for plan rules | 55 questions | Known document and section | Recall@1 0.642, @3 0.864, @5 0.927, MRR 0.832, nDCG@5 0.846 | No clear difference to searching by meaning alone |
| Search safety | 1,999 passages found | Plan, role and date | None that wasn't allowed or valid | Synthetic plans |
| Explanations | 24 new notices | Fixed rules | 20 of 24 without any problem | Small set |
| Citations | the same | Quote looked up in the source | 173 of 173 found | Doesn't show that a better source exists |
| Statements without support | the same | Compared with labels | 1 of 209 | – |
| Follow-up questions | 44 | Expected answer | 32 of 44, 34 after fixes | Fixed patterns |
| Checks on reworded text | 15 planted mistakes, new set | Without a model | **7 of 15 caught** | Reason why rewording is off |
| Telugu and Hindi, values | 64 notices each | Compared with English | 64 of 64 each | Nothing about language quality |
| Telugu and Hindi, quality | 127 texts each | A native speaker | **Not done** | [Review sheet](denial-assistant/translation-review-sheet.csv) is ready |
| Assistant | 48 questions, `final_v3` | Expected behaviour | 40 of 48 first, 43 after fixes | Older set |
| Voice | 36 synthesized English clips | Word errors | 6.2% | No real voices, no Telugu or Hindi |

These results aren't added up into one score: they measure different things.

## 5. Speed

One PC, short run of 469 requests, no unexpected result:

| Step | Median | p95 |
|---|---|---|
| Read a notice with text | 102 ms | 112 ms |
| Read a scan with local OCR (3 runs) | about 6.6 s on average | 8.0 s |
| Find reasons and plan rules | 58 ms | 69 ms |
| Explain in English | 46 ms | 51 ms |
| Answer a question | 51 ms | 57 ms |

It was no load test. With five people at once, reading a notice took 550 ms at the median.

## 6. What the tests can't show

- That IHSA works with real notices. Everything was written within the project.
- That the wording is understandable: no user was asked.
- That it is secure: no independent test took place.
- That Claude, a translation service, S3, ClamAV or Tesseract work in operation.
- That an independent person would write similar notices. A set written by a team member who doesn't know the rules is planned but not available yet.
