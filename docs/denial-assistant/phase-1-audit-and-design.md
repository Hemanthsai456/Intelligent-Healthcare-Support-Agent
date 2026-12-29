# Denial Explanation Assistant: Phase 1 audit and design

Date: 2026-12-29 · Code audited: `d571b6b` · Status: **design only, nothing implemented**

The assistant explains what an insurer's denial notice says, in simple words, with sources. It never decides
coverage, never judges medical necessity and never predicts an appeal result. All data is synthetic.

## 1. Main findings

1. **Most of the foundation exists**: upload, OCR, field extraction with page and confidence, hybrid search,
   support cases, audit log, and English/Telugu/Hindi wording.
2. **Denial notices are not supported today.** Three made-up notices were run through the current classifier.
   All three came back `UNRECOGNIZED` with no fields.
3. **The chat has no denial route.** "Can you explain my denial letter?" goes to general document search, and
   "Which documents are missing?" goes to the prior authorization checklist.
4. **There is no provider–member relationship** in the database, although the brief assumes one. Phase 1 of the
   project deliberately left it out (decision D-08).
5. **Free text can't be translated offline.** Telugu and Hindi exist only as fixed wording. Machine translation
   is off by default and needs an approved privacy design.

### Probe results

| Made-up notice | Type found | Why |
|---|---|---|
| Claim denial letter | `UNRECOGNIZED` (0.37) | Best guess, claim support letter, is below 0.50 |
| Explanation-of-benefits style | `UNRECOGNIZED` (0.40) | Best guess, itemized bill, is below 0.50 |
| Prior authorization denial | `UNRECOGNIZED` (0.00) | Titles of two known types conflict |

This is a three-notice probe to see behaviour, not an accuracy measurement.

## 2. What the brief assumes and what the code does

| Brief | Actual code | Effect on the design |
|---|---|---|
| Provider–member relationship | None. A test asserts that providers have no member record access | Providers work only from notices they upload themselves |
| PostgreSQL vector retrieval | Embeddings are `REAL[]`; similarity is computed in Python (no pgvector) | Reused as is |
| Optional Tesseract OCR | A local OCR engine is the default; Tesseract is an alternative. English only | Notices printed in Telugu or Hindi are out of scope |
| Policy versions by date | Search can filter "as of" a date, but the answer step accepts only `ACTIVE` versions | A version picker by date of service is needed |
| Document preview | Download only. The Docker site's content policy also blocks `blob:` previews | Small preview component and a policy change |
| Upload progress | `fetch` can't report upload progress | One `XMLHttpRequest` path, for uploads only |
| Duplicate case prevention | Only by request key, so a second request with a new key creates a second case | One open case per denial, enforced in the database |
| Customer corrects a value | Only the assigned support agent can record corrections | New customer confirmation records |
| Several denial reasons | `extracted_fields` allows one value per field per run | Reasons get their own table |

## 3. Reuse map

| Need | Reused | Change |
|---|---|---|
| Upload, validation, malware scan, storage, signed links | `document_service`, `documents/validation.py`, `storage.py`, `links.py` | Add the purpose `DENIAL_NOTICE` |
| Text and OCR | `documents/extraction.py`, `ocr.py` | None |
| Document type | `documents/classifier.py` | Add the type `DENIAL_NOTICE` |
| Fields with page, method and confidence | `documents/fields.py` | Add a denial schema |
| Claim record | `claim_service.get_claim` | None; ownership checks stay |
| Benefits | `benefit_service.get_benefits` | None |
| Policy search | `rag/retrieval.py`, reranker, `money_conflicts` | Add the version picker by date |
| Chat | Supervisor, `ScopedExecutor`, `ToolExecutor` | One specialist, one read-only tool, one route |
| Fixed wording and glossary | `rag/friendly_text.py` pattern | New denial wording file |
| Support cases | `support_case_service`, `cases/workflow.py`, handoff summary | Link to a denial; duplicate check |
| Agent field review | `document_review_service` and its queue | None |
| Audit, rate limits, retention | `audit_service`, `retention_service` | New events; delete denial text with its document |
| Frontend | `FileDropzone`, `useRequest`, `MetaBadge`, `ConfirmDialog`, `CasePanel` | New pages use these |

## 4. Design

### 4.1 Flow

1. The customer picks a denial type ("I'm not sure" is allowed), then uploads a notice or picks one already uploaded.
2. The existing job reads the file, recognises a denial notice and extracts fields and reasons.
3. The customer confirms or corrects the details. The original file and the extracted values never change.
4. The evidence step matches the reasons with the claim record, benefits and policy text in force on the date of service.
5. Fixed rules decide whether the evidence is sufficient. The explanation is then built from it in the chosen language.
6. The customer can ask follow-up questions or send the notice to a person.

The customer's chosen denial type is a hint. It never overrides what the notice says.

### 4.2 Extraction

The current extractor reads single `Label: value` lines. Denial reasons are often a paragraph or a list, so a new
`documents/denial.py` adds reason blocks (several lines, several reasons) and sentences without a label, such as
"was not approved because …". Every reason is an exact quote with its page and position.

| Stored status | Shown as |
|---|---|
| `ABSENT` | MISSING |
| `ILLEGIBLE` | UNREADABLE |
| `LOW_CONFIDENCE`, `INCONSISTENT`, `INVALID_FORMAT` | NEEDS_MANUAL_REVIEW |

### 4.3 Reasons

There are nine categories: documentation, authorization, eligibility, coverage or benefit, submission, duplicate,
coding or processing, policy-specific, and other or unclear. A reason can have more than one category. Rules decide
first, then similarity to labelled examples. Below the threshold the result is "unclear". Reason codes are explained
only when the claims guide lists them (it lists `DN-04`); any other code is shown without a meaning.

### 4.4 Evidence rules

| Situation | Result |
|---|---|
| No recorded reason, or it can't be read | Needs manual review, no definitive explanation |
| Reason found, no applicable policy text | Explain the notice only, and say the policy wasn't found |
| Notice and claim record disagree | Show both, needs manual review |
| Member number isn't the signed-in member's | No record lookup, needs manual review |
| Only a policy version from another period matches | Not used as support; stated as a limitation |
| No date of service | Ask the customer; until then no policy version is quoted as applicable |
| Notice deadline differs from the general appeal guide | Show the notice's deadline and mention the difference |

A deadline is shown only when the notice or an authorised document states it, with its source. For providers, the
search is limited to the plan named in the notice, so text from different plans is never mixed.

### 4.5 Explanation and languages

The seven sections (A to G) come from templates per category, filled only with extracted values and cited passages.
No language model is needed, which matches the current default, and no local model is added.

In Telugu and Hindi the explanation, headings and next steps are translated wording. The insurer's own sentence and
quoted policy text stay in English, labelled as the original. Dates, codes, amounts and identifiers never change.
The wording must be checked by native readers before it is described as reliable.

### 4.6 Database (migration `0013`)

| Table | Holds |
|---|---|
| `denial_explanations` | Owner, document, analysis run, chosen type, language, version. One per owner and document |
| `denial_reasons` | Exact quote, code, page, position, categories, confidence, agent correction |
| `denial_detail_confirmations` | Extracted value next to the customer's confirmed or corrected value |
| `denial_evidence` | Which reason is supported by which notice page, record or policy passage and version |
| `denial_human_reviews` | The agent's own explanation, kept separate from the assistant's |

Changes to existing tables, all additive:
- `support_cases.related_denial_id`, with a unique index allowing one open case per denial
- `conversation_sessions.active_denial_id`, so follow-ups know which notice is meant
- `DENIAL_NOTICE` in the document type and purpose checks

The displayed status (Uploaded, Processing, Explanation Ready, More Information Required, Needs Manual Review,
Support Requested) is calculated from these records by one function, so it can't fall out of step.

### 4.7 API (new, under `/api/v1/denials`)

| Method and path | Purpose |
|---|---|
| `POST /denials` | Start from an uploaded document |
| `GET /denials` | History |
| `GET /denials/{id}?language=` | Details, explanation, sources and status |
| `PATCH /denials/{id}` | Language or denial type |
| `POST /denials/{id}/details` | Confirm or correct details |
| `POST /denials/{id}/support-case` | Request a person; returns the existing open case if there is one |
| `POST /denials/{id}/review` | Agent's reviewed explanation or category correction |

Upload and analysis keep using `POST /documents` and `POST /documents/{id}/analyze`. `POST /chat` gains one optional
field, `denial_id`. No existing response changes shape.

### 4.8 Access

| Role | Access |
|---|---|
| Member | Own notices only |
| Provider | Notices they uploaded; no claim or member record lookup |
| Support agent | Only denials linked to a case assigned to them |
| Admin | No notice content |

These rules use the existing permissions, so no new one is planned. Anything else returns 404 and is audited, as today.

### 4.9 Security

- Notice text is data. It can't change routing, tools, permissions or instructions.
- The chat tool takes no identifier from the message. The server uses the notice linked to the conversation after an
  ownership check.
- Quotes from a notice are stored like today's extracted fields and deleted with the document. The full text is never stored.
- Audit entries hold codes and counts only.

### 4.10 Screens

- **Assistant**: "Understand a Claim Denial" on the member and provider welcome screens. Members also get the
  two-choice question from the brief. The rest of the Assistant stays as it is.
- **Denial help** (`/denials`): the steps, result and history. It fits one screen with inner panels scrolling, like the
  rest of the portal, and phones scroll normally.
- **Support agent**: a denial section inside the existing case panel, with the assistant's explanation and the human
  explanation clearly labelled.

## 5. Risks

| Risk | Handling |
|---|---|
| A new document type changes how existing documents are classified | Run `final_v1` to `final_v6` before and after; any changed result blocks the phase |
| The pending `final_v7` test measures "current code" | Pin that measurement to `d571b6b`, before any denial work |
| Prior authorization denials look like request forms | Denial title and decision words are checked before the request-form title |
| Test notices written by the feature's author look too easy | That set is reported as development only; a held-out set needs another author |
| Translation quality can't be measured by the code | Native readers score it; until then it is reported as not reviewed |

## 6. Phases and exit checks

| Phase | Scope | Done when |
|---|---|---|
| 2 | Migration, document type, extraction, confirmation, history API | Notice types, scanned, corrupt and conflicting files tested; old classifications unchanged |
| 3 | Categories, version picker, evidence rules | Several reasons, outdated and conflicting policy tested |
| 4 | Explanation in three languages, chat follow-ups | All seven sections cited; the brief's follow-up questions route correctly |
| 5 | Member, provider and agent screens | Full flow works on desktop and phone sizes |
| 6 | Access tests, audit, cases, duplicates, retention | Every cross-user attempt returns 404 and is audited |
| 7 | Full test suites and evaluation report | Every metric has its set size, date and failures |
| 8 | README, API, database and user guides, screenshots | Final report delivered |

Phase 4 also fixes an existing gap found here: "Can I speak to a support representative?" is not recognised as a
request for a person, because the rule doesn't allow the word "support" before "representative".

## 7. Defaults chosen

These apply unless the team decides otherwise:

1. Providers get no member record access. Adding a relationship model would reverse decision D-08.
2. Machine translation stays off, and the insurer's original wording stays in English.
3. Denial cases use the existing category `CLAIM_INQUIRY`.
4. Denial records follow the existing 30-day document retention, longer while a support case needs them.
5. No automatic appeal submission and no appeal drafting.

## 8. Test baseline before any change

- Backend, run on 2026-12-29 on the development computer: **1048 passed** (449 unit tests without a database, 599 with
  one), no failures.
- Frontend: not run again in this phase. The GitHub checks for the same commit (`d571b6b`) passed for the backend,
  frontend and Docker.
