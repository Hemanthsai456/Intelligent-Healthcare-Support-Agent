# Denial Explanation Assistant, Phase 5: customer workflows

A customer can now go through the whole journey in the app: start from the Assistant, add a denial notice, watch it being
read, check and correct the details, have it explained in English, Telugu or Hindi, ask questions, open the sources, ask a
person for help, and find every notice again later. Nothing on these screens is hardcoded: every value comes from the backend.

IHSA doesn't decide whether a denial is right, sends nothing to an insurer and files no appeal. All data is synthetic.

## 1. Audit and implementation mapping

Phases 1 to 4 were checked in the code first: intake, extraction, classification, evidence, explanations, questions and
hand-off were all there and tested.

| Area | Reused | Extended | New |
|---|---|---|---|
| Way in | Assistant welcome screen, provider workspace | Both show the card | `DenialCard` |
| Upload | Document upload API and checks, `FileDropzone` | Limits from the server, cancel, retry | `StartPanel`, `GET /documents/upload-options` |
| Processing | Background job and its stages, polling | What failed and what to do | `Stages` |
| Review and correction | Phase 2 API | Three languages, "Request Human Support" | None |
| Explanation and questions | Phase 4 API | One language choice for the whole page, new suggested questions | None |
| Sources | Page viewer with marked words | Plan documents open too | `GET /denials/{id}/cited-documents/{document_id}` |
| Human support | Support-case workflow | A reason chosen by the customer | `SupportDialog` |
| History | `GET /denials` | Pages (`limit`, `cursor`), explanation state, languages, last activity | `DenialHistoryPage`, `NoticeTable` |
| Administrator | Support operations page | Counts of denial notices | None |

Database: no migration was needed. No state library was added.

## 2. The journey

| Step | What the customer sees | When something goes wrong |
|---|---|---|
| Start | "Understand a Claim Denial", with the latest notice and its status | The card still works if the latest notice can't be loaded |
| Add | What was denied, accepted types and limits as the server enforces them, privacy, and that uploading changes no decision | Wrong type, empty, too large, damaged, offline, signed out, not allowed. Each has its own message. Retrying doesn't store the file twice |
| Read | The real stages, with no percentage | What failed, whether reading again can help, whether a clearer copy is needed, and a person |
| Check | Found, missing, unreadable, needs checking. A correction keeps the original and is labelled as typed in by the customer | Conflicts are shown, and no value is chosen |
| Understand | The seven parts from Phase 4 | Missing or uncertain information is labelled, never filled in |
| Ask | Suggested questions or free text, with sources and earlier questions | The question stays, and can be sent again |
| See the source | The notice page or the plan document, with the passage marked | The quoted passage and its page number |
| Ask a person | Reason and an optional note. The case number appears only after the backend has created the case | No case is claimed |
| Come back | All notices with status, language, review and case, 10 at a time | Retry |

**Languages.** One choice at the top changes the labels, messages and explanation together. Names, dates, codes and the notice's own words
stay as printed. The page says that a professional translator hasn't checked the Telugu and Hindi.

**Browser storage.** These screens store only the chosen language, for the session. No document text is stored.

## 3. Who can do what

The backend enforces this. Hiding a button is only a convenience.

| Role | Access |
|---|---|
| Member | Their own notices, explanations, questions and cases |
| Provider | Notices they uploaded themselves |
| Support agent | A notice linked to a case assigned to them, read only |
| Administrator | Counts only |

Someone else's notice gives "Not found", not "Not allowed", so that nobody can find out that it exists.

## 4. Browser test report

Run on 2026-12-30 with Chrome on the development PC: real frontend, real backend, new PostgreSQL database, no language model.
File: [`frontend/e2e/phase5-workflows.spec.ts`](../../frontend/e2e/phase5-workflows.spec.ts).

| Scenario | Checked | Result |
|---|---|---|
| 1. Successful workflow | Card, upload, reading, confirming, explanation, Telugu, a question, a plan document with the passage marked, back to the Assistant | Passed |
| 2. No reason in the notice | Says so, gives no reason of its own, creates a real support case | Passed |
| 3. Unreadable scan | Reports no details, asks for a clearer copy, offers a person | Passed |
| 4. Conflicting details | Warning, both values kept, support offered | Passed |
| 5. Another member's notice | "Not found" for the notice and its explanation; not in the history | Passed |
| History | States, languages, links to the right place; no column cut off from 1280 to 1920 pixels | Passed |
| Phone, tablet, desktop in Hindi (3 tests) | No sideways scrolling, accessibility scan | Passed |
| Administrator | Counts, and no notice | Passed |
| Provider | Starts from the workspace, sees only their own | Passed |

Problems these runs found, all fixed:

- The Assistant's first screen needed its own scroll bar on a short window.
- The history named only the language written last. It now lists every language.
- The list of notices kept the old status after an explanation was written.
- A page in English could switch to Telugu when a notice was opened again.
- The last column of the history was cut off at 1280 pixels.

## 5. All tests

| Check (2026-12-30) | Result |
|---|---|
| Backend tests, one run in the order CI uses | 1,359 passed, 2 skipped, none failed; coverage 94% |
| Frontend tests, type check, lint, build | 231 passed, all clean |
| Browser tests, all phases, with accessibility scans | 26 of 26 |
| Phase 2 reading results on 120 documents | Identical to before |
| Database upgrade, downgrade and model check | Passed |
| Secret scan, new files included | Nothing found |

The first full backend run had 3 failures. Two were the tests that list every route, which correctly noticed the two new
endpoints; the endpoints were added to the list. The third was a new test that had dropped the raised upload limit used in tests.
The app itself wasn't changed for any of them.

The type checker mypy, which CI runs for information only, reports 213 messages. It was 208 before this phase.

New tests: `backend/tests/api/test_denial_workflow.py`, `frontend/src/pages/denial-workflow.test.tsx` and the browser file above. In older tests,
labels that this phase renamed were updated ("Extracting text", "Request Human Support").

## 6. Screens

| | |
|---|---|
| ![Card](screenshots/18-card-with-latest.png) | ![Start](screenshots/19-start.png) |
| The way in, with the latest notice | Adding a notice |
| ![Question in Telugu](screenshots/20-telugu-question.png) | ![Plan document](screenshots/21-plan-document.png) |
| A question in Telugu | A plan document with the passage marked |
| ![No reason](screenshots/22-missing-reason.png) | ![Asking a person](screenshots/23-support-reasons.png) |
| A notice without a reason | Asking for a person |
| ![Unreadable](screenshots/24-unreadable.png) | ![Conflict](screenshots/25-conflict-explained.png) |
| An unreadable scan | Conflicting details |
| ![Not found](screenshots/26-not-yours.png) | ![History](screenshots/27-history.png) |
| Another member's notice | History |
| ![Phone](screenshots/28-history-phone-hindi.png) | ![Tablet](screenshots/29-explanation-tablet-hindi.png) |
| History on a phone, in Hindi | Explanation on a tablet, in Hindi |
| ![Administrator](screenshots/30-admin-counts.png) | ![Provider](screenshots/31-provider-workspace.png) |
| Administrator: counts only | Provider workspace |

Processing, review and correction are in the [Phase 2 document](phase-2-intake-and-extraction.md). Labels there may be older.

## 7. Known limits

- **No native speaker has checked the Telugu and Hindi**, neither the explanations nor the new labels.
- **No live language model was used.** Explanations and answers use the fixed wording from Phase 4.
- The data has no link between providers and members, so a provider sees only their own uploads.
- The Assistant page, the provider workspace, the support agent's screens and the administrator's pages stay in English. So do
  the reasons why a document type was recognised, and the technical detail of a reading error.
- Dates in the lists are shown in the English format in every language.
- A PDF can't be previewed before it is uploaded. Images can.
- Upload failures such as a lost connection or an expired sign-in were tested with a simulated backend, not in the real browser.
- Browser tests ran in Chrome only. The accessibility scan is automatic; nobody tested with a screen reader.
