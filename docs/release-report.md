# Release report

State of IHSA at the end of Phase 8, 2026-12-30. It says what works and how that is known, what is only partly done, what was tested only with stand-ins, and what is missing.

**Conclusion.** IHSA is complete as a **demonstration with synthetic data on one computer**. It isn't ready for real patients, and no such claim is made. The most important weakness is how it handles new wording: 26 of 75 new notices were
classified exactly. It handles the rest safely, but not helpfully.

## 1. What Phase 8 did

- Wrote or renewed: README, architecture, database, AI and RAG, API, security, setup, testing, user guide, presentation guide, and this report.
- The API and database references are generated from the code, and a test fails when they are out of date.
- Installed the project from a clean copy by following the instructions. That found three problems, all fixed:

| Problem | Fix |
|---|---|
| The instructions named Node.js 20, but the test tool needs 22.22.2, 24.15 or 26 | Requirement corrected in the documents and in `package.json` |
| 11 frontend tests failed on Node.js 26, which has its own `localStorage` | The test setup uses the browser-like one |
| Some answers of the API showed times in the time zone of the server instead of UTC | All use UTC now, with a test |

- Took all pictures from the running app with a repeatable browser test.
- Added no new product feature.

## 2. Feature inventory

`IMPLEMENTED_AND_TESTED` means: automatic tests or measurements exist, and they ran on this version.

| Feature | Status | Evidence and limits |
|---|---|---|
| Sign-in, sign-out, block after wrong passwords | IMPLEMENTED_AND_TESTED | API tests, browser tests |
| Roles, ownership, access of agents by case | IMPLEMENTED_AND_TESTED | API tests with foreign records for each role |
| Claims and benefits | IMPLEMENTED_AND_TESTED | API tests. Fictional records |
| Upload with checks of type, content, size and pages | IMPLEMENTED_AND_TESTED | API and unit tests |
| Reading PDF text, denial details with page and position | IMPLEMENTED_AND_TESTED | Tests and evaluation |
| Local OCR for printed scans | IMPLEMENTED_AND_TESTED | Real OCR in the browser tests, few samples |
| Handwriting | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | Model runs, results on few samples. Experimental |
| Tesseract | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | Unit tests with a stand-in. The program was never run |
| Classification of denial reasons | PARTIALLY_IMPLEMENTED | Works and is tested, but recognises only known wording: 26 of 75 |
| Embeddings and hybrid search | IMPLEMENTED_AND_TESTED | Real model. Recall@5 0.927 on 55 questions. Not shown to be better than searching by meaning alone |
| Evidence check with dates, versions and conflicts | IMPLEMENTED_AND_TESTED | Unit tests, evaluation |
| Explanation with fixed wording and sources | IMPLEMENTED_AND_TESTED | 20 of 24 notices without any problem |
| Questions about a notice | PARTIALLY_IMPLEMENTED | Fixed topics: 32 of 44 as expected |
| Telugu and Hindi | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | Values tested. Language not reviewed by a person |
| Human review of denials | IMPLEMENTED_AND_TESTED | API and browser tests |
| Support cases | IMPLEMENTED_AND_TESTED | Unit, API and browser tests |
| Assistant without a language model | IMPLEMENTED_AND_TESTED | Tests, 43 of 48 questions in the last older evaluation |
| Prior-authorization readiness | IMPLEMENTED_AND_TESTED | Tests, evaluations in Phases 7 to 15 |
| Comparison of documents and of policy versions | IMPLEMENTED_AND_TESTED | API tests |
| History of notices | IMPLEMENTED_AND_TESTED | API and browser tests |
| Audit log with hash chain | IMPLEMENTED_AND_TESTED | Tests on the real database |
| Limits per account | IMPLEMENTED_AND_TESTED | API tests. Slightly passable by simultaneous requests |
| Metrics, health, Operations page | IMPLEMENTED_AND_TESTED | API tests. Never connected to a monitoring system |
| Queue and separate worker | IMPLEMENTED_AND_TESTED | Integration tests. Not tried under load |
| Voice questions | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | 36 synthesized English clips. No real voices, Telugu or Hindi |
| Reading answers aloud | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | Tested with a simulated browser voice |
| Docker images | IMPLEMENTED_BUT_NOT_FULLY_VERIFIED | Built and started in CI for commit `f452cfa`. Worker, demo data and scanner services not run |
| Claude for assistant answers and missing fields | MOCKED | Simulated replies only |
| Rewording of explanations by Claude | MOCKED | Simulated replies. Off, because the checks caught only 7 of 15 planted mistakes |
| Translation of free text | MOCKED | Simulated replies. Off |
| S3 storage | MOCKED | Tested with a stand-in client |
| ClamAV | MOCKED | Protocol tested with a stand-in, quarantine with a test engine |
| Users: list and create | IMPLEMENTED_AND_TESTED | API tests |
| Changing or blocking an account in the app | NOT_IMPLEMENTED | The backend refuses blocked accounts, but blocking needs a change in the database |
| Registration, password reset, multi-factor sign-in, refresh tokens | NOT_IMPLEMENTED | Administrators create accounts |
| Provider–member relationship | NOT_IMPLEMENTED | Providers therefore have no access to member records |
| Email or text notifications | NOT_IMPLEMENTED | Messages are shown in the app |
| Approving or denying, deciding on medical necessity | OUT_OF_SCOPE | On purpose |
| Sending appeals, connection to an insurer | OUT_OF_SCOPE | On purpose |
| Deployment to a server | OUT_OF_SCOPE | Not authorised, and never done |

## 3. Final tests

| Suite | Result on 2026-12-30, final version |
|---|---|
| Backend, real PostgreSQL | **1,483 passed, 2 skipped**, in 386 s. The two skipped ones need a real embedding model or a local secret file, which the test setup hides |
| Backend coverage | 93% of statements and branches together |
| Frontend | **253 passed** in 24 files. Types, lint and build without problems |
| Frontend coverage (Phase 7) | Statements 88.6%, branches 83.3% |
| Browser: Chrome, real backend, search model and local OCR | **39 of 39** on a new database, with automatic accessibility checks on the main screens |
| Clean copy, following the instructions | Packages, migrations, demo data, indexing, start, sign-in and frontend build worked |
| Secret scan | 796 files and 81 commits, nothing found |
| Backend packages (pip-audit) | One known entry for Pillow without a fix. CI ignores it, because IHSA doesn't use that function |
| Frontend packages (npm audit) | One moderate entry in a lint tool. It isn't part of the delivered page |
| Lint (ruff) | Clean |
| Links in the documents, diagrams, generated references | 511 links and 25 diagrams checked, no broken one. References up to date |

The browser tests needed a second run. In the first one, 36 passed and the new demonstration test failed, because a scan was read faster than the test expected. The test was corrected, not the app.

Evaluations weren't repeated in Phase 8, because no rule, search or explanation code changed after they ran. Their results: [testing and evaluation](testing-and-evaluation.md#4-evaluations).

## 4. Release checklist

| Area | Point | State |
|---|---|---|
| Backend | Starts from a clean copy with the written instructions | Yes |
| | Migrations run on an empty database and match the code | Yes |
| | All tests pass | Yes |
| | No unused imports, debug output or open to-do notes in the code | Yes |
| | Type check without errors | **No.** mypy reports 214 messages, as before. It is informational only |
| Frontend | Tests, types, lint and build | Yes |
| | Reachable without a mouse and readable by screen readers | Automatic checks only, no person tested it |
| | Browsers other than Chrome | **Not tested** |
| Security | Secret scan, package check | Yes, see section 3 |
| | Access tests for all roles | Yes |
| | Independent security test | **No** |
| Testing | Search, reasons, explanations measured | Yes |
| | Translations reviewed by a person | **No** |
| | Language model tested live | **No** |
| Documentation | Describes what exists. Links checked by script | Yes |
| | Real pictures with synthetic data | Yes |
| | License | **Not chosen.** The owners have to decide |
| Delivery | Docker | In CI only |
| | Published version | Pushing needs the owners' approval |

## 5. Known limits

1. **New wording** of denial reasons is mostly called unclear (D7-01).
2. Questions outside the fixed topics get no answer or a general one (D7-08). Some notices go to a person without need (D7-09).
3. All data and test sets are synthetic and written by the team. Results can't be carried over to real letters.
4. No native speaker has checked the Telugu and Hindi.
5. No live test of Claude, translation, S3, ClamAV or Tesseract.
6. No independent security test and no compliance assessment. The malware scanner is off by default.
7. Search compares all passages one by one. That suits hundreds of passages, not millions.
8. Speed was measured on one PC with up to five people at once.
9. For a file over the limit the connection may close before the message arrives (D7-10). The page checks the size first.
10. The content security policy of the web server names only localhost and must be changed for any other address.
11. The older presentation and PDF documents don't cover the denial assistant.

## 6. Recommended next steps

| Priority | Step | Why |
|---|---|---|
| 1 | Decide whether a learned method may suggest reasons, always marked as a guess and checked by a person | Would help with new wording: 58 instead of 29 of 78 reasons in a trial, with 3 wrong ones |
| 2 | Have a Telugu and a Hindi speaker fill in the [review sheet](denial-assistant/translation-review-sheet.csv) | The biggest untested promise |
| 3 | Measure with notices written by someone who doesn't know the rules | Fairer results |
| 4 | Improve the checks for reworded text, then test Claude live with synthetic data | Needs a key and an approval |
| 5 | Answer more kinds of questions | 12 of 44 weren't answered as expected |
| 6 | Try Docker with all services on a PC, with Tesseract and ClamAV | Closes the gap to CI |
| 7 | Independent security test | Before anything real |
| 8 | A vector index and a load test | Only if the collection or the number of users grows |
