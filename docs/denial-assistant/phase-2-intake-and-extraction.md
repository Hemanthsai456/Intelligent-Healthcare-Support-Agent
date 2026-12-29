# Denial Explanation Assistant, Phase 2: document intake and extraction

Date: 2026-12-30. Built on commit `d571b6b`. Synthetic data only; not an Evernorth product.

A member or provider uploads a denial notice. IHSA stores it privately, reads it, finds what it states, says what is
missing, unreadable or conflicting, and lets the owner correct and confirm the details. **It does not explain the
denial, say whether it is right, or recommend an appeal.** Those are later phases.

## 1. How it works

1. **Upload** uses the existing `POST /documents` (type, content, size, damage and duplicate checks, upload scanning,
   private storage) with `declared_purpose=DENIAL_NOTICE`.
2. **`POST /denials`** starts the reading. The existing pipeline runs and now records its stage: `EXTRACTING_TEXT`,
   `OCR`, `CLASSIFYING`, `EXTRACTING_FIELDS`, `VALIDATING_FIELDS`, `COMPLETED`.
3. **Type.** Rules look for a stated decision, not for the word "denied". The result is `DETECTED`,
   `NEEDS_CONFIRMATION` (the owner must choose the type) or `NOT_DENIAL`, with the evidence.
4. **Fields and quotes.** 21 fields plus the reasons, reason codes, missing documents, requested information, review
   instructions and contact, each with page, position, method and confidence. No language model is used for notices.
5. **Review.** The owner edits, confirms, replaces the document, compares another one or asks for a person.

| Item status | Meaning | Reasons shown |
|---|---|---|
| `SATISFIED` ("Extracted") | Found in the document. Not a statement that it is right | |
| `MISSING` | Not in the document | `ABSENT` |
| `UNREADABLE` | A page or value couldn't be read reliably | `UNREADABLE` |
| `NEEDS_MANUAL_REVIEW` | Someone has to check it | `CONFLICTING_VALUES`, `INVALID_FORMAT`, `LOW_CONFIDENCE` |

Rules that hold throughout:

- An appeal deadline is filled in only when the notice prints a date for it. A period ("within 180 days") is quoted
  and never turned into a date.
- Codes are never changed. Reasons keep their wording.
- Conflicting values are all kept with their sources. Confirming or correcting does not settle a conflict: the notice
  stays at "needs manual review".
- A correction is a new row (who, when, value) beside the extracted value. It is labelled "not checked with the insurer".
- Reading a document again needs a new confirmation, and an old run can't be confirmed.
- Different events are not conflicts: a referral date is not compared with a date of service, and a document about
  another claim is reported only as a different claim number.

## 2. API (`/api/v1`)

| Method and path | Purpose | Who |
|---|---|---|
| `POST /denials` | Start with one of my uploads (`document_id`, `denial_type`). 201 new, 200 already there | Owner |
| `GET /denials` | My notices | Owner |
| `GET /denials/{id}` | Status, stage, fields, quotes, conflicts, corrections, past runs | Owner; agent assigned to a case linking it |
| `POST /denials/{id}/details` | `job_id`, `corrections[]`, `confirm`, `notice_type` | Owner |
| `POST /denials/{id}/reprocess` | Read again; `treat_as_denial` when the owner says it is a notice | Owner |
| `POST /denials/{id}/related-documents`, `DELETE .../{document_id}` | Compare another own document (up to 5) | Owner |
| `POST /denials/{id}/support-case` | Ask a person. One open case per notice | Owner |
| `DELETE /denials/{id}` | Remove the notice and its file. 409 while a case or checklist uses it | Owner |

Everyone else gets 404 and an `ACCESS_DENIED` audit event. Error codes added: `DENIAL_NOT_READY`,
`DENIAL_TYPE_REQUIRED`, `DOCUMENT_IN_USE`. The full schemas are in the OpenAPI page at `/docs`.

## 3. Data (migration `0013`)

New tables: `denial_notices`, `denial_analyses`, `denial_statements`, `denial_corrections`,
`denial_related_documents`. New columns: `document_processing_jobs.stage`, `support_cases.related_denial_id` (one open
case per notice, enforced by a unique index). Retention and "replace" delete the file, values, quotes and corrections.

## 4. Security

- Existing sign-in, roles, ownership, signed downloads, limits and upload scanning apply unchanged.
- Document text is data. It is matched by rules, stored and shown as plain text, and never reaches a prompt or a tool.
  A sample notice containing instructions is part of the tests.
- Audit events hold types, statuses and counts, never values or quotes.

## 5. Test results (2026-12-30, local Windows machine, PostgreSQL 18)

| Check | Result |
|---|---|
| Backend tests | 1,117 passed, 1 skipped; the skipped one needs the embedding model and passed when run separately. After the last small edits, the 67 tests for the changed files were run again and passed |
| Backend coverage | 94% overall; denial service 93%, denial rules 95%, denial routes 100% |
| Existing behaviour | 120 existing evaluation and sample documents: type, confidence, signals and fields identical before and after |
| Migration | Downgrade to 0012 with notices present, upgrade, model check, downgrade to nothing, upgrade: all passed |
| Frontend tests | 181 passed (Node 24); type check, lint and build passed |
| Browser tests | 10 of 10: the 5 original flagship tests and 5 new ones, with the real local OCR and axe WCAG A/AA checks |

Tests changed because behaviour was meant to change: pipeline version `10.0.0`, classifier version `3.3`, the lists of
routes, tables and menu items. `test_document_reviews.py` now lifts the hourly upload limit like the other document
tests, because the new tests upload with the same accounts first. No assertion was removed.

**These are tests, not an accuracy measurement.** The 11 sample notices were written by the same people as the rules.
How well real-world wordings are read is unknown until an independent labelled set exists (planned for Phase 7).

## 6. Acceptance criteria

15 of the 16 criteria are met. **Criterion 2, "an authorized provider can upload a document for an authorized member",
is met only in part.** A provider can upload a notice and sees only their own uploads, but IHSA has no record of which
members a provider treats, so it can't check that the member is theirs. IHSA shows the provider nothing about the
member beyond the uploaded file. A real check needs a provider-to-member relationship, which is a team decision.

## 7. Known limitations

- English notices only, and rules only: unusual wordings can be missed or need confirmation.
- Handwritten notices were not tested. OCR quality depends on the scan.
- Comparing covers names, member number, references, date of service, service, medication, procedure code and, for
  another notice about the same claim, the reason. Services are compared by wording, not by medical meaning.
- The screen polls every 1.5 seconds, so very short stages may not be seen.
- The denial screens are in English. Only the assistant's shortcut is also in Telugu and Hindi; those two labels have
  not been checked by a native speaker.
- Docker and the GitHub checks were not run for this change, because it isn't pushed.

## 8. Try it

From `backend/`, update the database once with `.venv\Scripts\python.exe -m alembic upgrade head`, start the app, sign
in as the member and open **Denial help**. Sample notices are in `backend/data/samples/denials/`
(rebuild them with `python -m scripts.build_denial_samples`).

## 9. Screenshots

| | |
|---|---|
| ![Upload](screenshots/1-upload.png) Upload | ![Processing](screenshots/2-processing.png) Reading a scan |
| ![Review](screenshots/3-review.png) Review | ![Corrected](screenshots/4-corrected-and-confirmed.png) Corrected and confirmed |
| ![Conflict](screenshots/5-conflicting-values.png) Conflicting values | ![Not a notice](screenshots/6-not-a-denial-notice.png) Not a denial notice |
| ![Damaged](screenshots/7-damaged-file.png) Damaged file | ![Agent](screenshots/8-agent-view.png) Support agent's view |

Phone size: [9-phone.png](screenshots/9-phone.png).

## 10. Files

**Created**

- `backend/app/api/v1/routes/denials.py`
- `backend/app/documents/denial.py`
- `backend/app/models/denial.py`
- `backend/app/schemas/denial.py`
- `backend/app/services/denial_service.py`
- `backend/data/samples/denials/` (11 notices and expected.json)
- `backend/migrations/versions/0013_denial_notices.py`
- `backend/scripts/build_denial_samples.py`
- `backend/tests/api/test_denials.py`
- `backend/tests/unit/test_denial_extraction.py`
- `docs/denial-assistant/phase-1-audit-and-design.md`
- `docs/denial-assistant/phase-2-intake-and-extraction.md`
- `docs/denial-assistant/screenshots/` (9 images)
- `frontend/e2e/phase2-denials.spec.ts`
- `frontend/src/features/denials/DenialReview.tsx`
- `frontend/src/features/denials/denial-text.ts`
- `frontend/src/pages/DenialsPage.tsx`
- `frontend/src/pages/denials.test.tsx`

**Modified**

- `README.md`
- `backend/app/api/v1/router.py`
- `backend/app/documents/classifier.py`
- `backend/app/documents/fields.py`
- `backend/app/documents/pipeline.py`
- `backend/app/models/__init__.py`
- `backend/app/models/document.py`
- `backend/app/models/support.py`
- `backend/app/schemas/document.py`
- `backend/app/schemas/support_case.py`
- `backend/app/services/audit_service.py`
- `backend/app/services/document_service.py`
- `backend/app/services/retention_service.py`
- `backend/app/services/support_case_service.py`
- `backend/tests/api/test_app.py`
- `backend/tests/api/test_document_reviews.py`
- `backend/tests/api/test_ihsa2_phase13_classification.py`
- `backend/tests/api/test_ihsa2_phase14_value_shape.py`
- `backend/tests/integration/test_migrations.py`
- `backend/tests/unit/test_phase14_value_shape.py`
- `backend/tests/unit/test_phase15_document_type.py`
- `frontend/e2e/README.md`
- `frontend/src/app/App.test.tsx`
- `frontend/src/app/App.tsx`
- `frontend/src/app/navigation.ts`
- `frontend/src/features/cases/CasePanel.tsx`
- `frontend/src/features/chat/QuickActionIcon.tsx`
- `frontend/src/features/chat/chat-i18n.ts`
- `frontend/src/lib/api-client.ts`
- `frontend/src/lib/errors.ts`
- `frontend/src/lib/features.ts`
- `frontend/src/lib/validators.ts`
- `frontend/src/services/index.ts`
- `frontend/src/styles/app.css`
- `frontend/src/types/api.ts`
