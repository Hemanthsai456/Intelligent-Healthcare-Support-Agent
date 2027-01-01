# API reference

The IHSA backend is a REST API under `/api/v1`. This page has two parts: how the API behaves, with recorded examples, and a complete
list of operations that is **generated from the running code**, so it can't name an endpoint that doesn't exist.

- Interactive version (Swagger UI): `http://127.0.0.1:8000/docs` while the backend runs locally. It is switched off when `APP_ENV=production`.
- OpenAPI file: `http://127.0.0.1:8000/api/v1/openapi.json`, also off in production.
- Renew the generated part from `backend/`: `python -m scripts.build_reference_docs`. The test `tests/unit/test_reference_docs.py` fails when it is out of date.

Related: [architecture](architecture.md), [security](security-and-privacy.md), [database](database-design.md).

## 1. Conventions

| Topic | Rule |
|---|---|
| Sign-in | `POST /auth/login` gives a token. Send it as `Authorization: Bearer <token>`. It lasts 30 minutes by default; there is no refresh token |
| Who may do what | Each operation names a permission. The role comes from the database on every request, never from the token or the browser |
| Someone else's record | Answered with 404, exactly like a record that doesn't exist |
| Bodies | JSON, except uploads (`multipart/form-data`). Unknown fields are refused with `FIELD_NOT_ALLOWED` |
| Times | ISO 8601 in UTC, ending in `Z` |
| Repeats | Creating something twice returns the existing one with 200 instead of 201 (documents, notices, evidence, explanations, cases). Support cases use the header `Idempotency-Key`; chat messages and notice questions use `client_message_id` |
| Changing a case | `PATCH` needs the version number the page was loaded with. If someone else changed the case, the answer is 409 |
| Limits | Sign-in failures, uploads, readings, explanations, questions and cases are limited per account. The answer is 429 with `Retry-After` |
| Test data | Many answers carry `"data_environment": "SYNTHETIC_PROTOTYPE"` |

Every error has the same shape. It never contains a stack trace or the value that was sent:

```json
{"error": {"code": "FORBIDDEN", "message": "You don't have permission to do this.", "details": [], "request_id": "f127414b-0dcf-412d-9cf5-81d2027fdcaf"}}
```

## 2. Examples

Recorded on 2026-12-30 from a local backend with synthetic data. Tokens and passwords are replaced; `…` marks text or list items left out.

### Sign in

```http
POST /api/v1/auth/login
```

```json
{"email": "priya.member@example.test", "password": "<password>"}
```

Answer 200:

```json
{
  "access_token": "<token>",
  "token_type": "bearer",
  "expires_in": 7200,
  "user": {
    "id": "f083bf7c-f406-45f9-b451-c77a9bc4ef87",
    "display_name": "Priya Synthetic",
    "role": "MEMBER"
  }
}
```

### Upload a notice

```http
POST /api/v1/documents
```

Body: multipart: file, declared_purpose=DENIAL_NOTICE

Answer 200:

```json
{
  "document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
  "original_filename": "prior_authorization_denial.pdf",
  "mime_type": "application/pdf",
  "size_bytes": 5274,
  "page_count": 1,
  "declared_purpose": "DENIAL_NOTICE",
  "created_at": "2026-12-30T12:03:39.651013Z",
  "expires_at": "2027-01-29T12:03:39.665875Z",
  "latest_job": {
    "job_id": "1e63b308-d89d-4751-b91d-1c9cadcf2826",
    "status": "COMPLETED",
    "stage": "COMPLETED",
    "detected_document_type": "DENIAL_NOTICE",
    "classification_confidence": 0.95,
    "quality_status": "GOOD",
    "open_review_items": 0,
    "pages_text_layer": 1,
    "pages_ocr": 0,
    "ocr_mean_confidence": null,
    "warning_count": 0,
    "error_code": null,
    "error_detail": null,
    "created_at": "2026-12-30T12:03:39.695451Z",
    "started_at": "2026-12-30T12:03:39.765873Z",
    "completed_at": "2026-12-30T12:03:39.847385Z"
  },
  "scan_status": "NOT_SCANNED",
  "scan_engine": null,
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Start with the uploaded notice

```http
POST /api/v1/denials
```

```json
{"document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941", "denial_type": "PRIOR_AUTHORIZATION"}
```

Answer 200:

```json
{
  "denial_id": "f607de72-8846-4e66-8c8e-158927d4d7a9",
  "document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
  "original_filename": "prior_authorization_denial.pdf",
  "chosen_type": "PRIOR_AUTHORIZATION",
  "notice_type": "PRIOR_AUTHORIZATION_DENIAL",
  "status": "AWAITING_CONFIRMATION",
  "stage": "COMPLETED",
  "reference_number": "SYN-AUTH-2026-0042",
  "notice_date": "2026-12-10",
  "explanation_state": {
    "status": "READY",
    "language": "en",
    "languages": [
      "en",
      "…"
    ],
    "human_review": "NOT_NEEDED",
    "created_at": "2026-12-30T12:03:41.700646Z"
  },
  "created_at": "2026-12-30T12:03:39.685659Z",
  "updated_at": "2026-12-30T12:03:39.685659Z",
  "last_activity_at": "2026-12-30T12:03:41.700646Z",
  "data_environment": "SYNTHETIC_PROTOTYPE",
  "classification": {
    "status": "DETECTED",
    "notice_type": "PRIOR_AUTHORIZATION_DENIAL",
    "confidence": 0.95,
    "evidence": [
      "title: denial notice",
      "…"
    ],
    "confirmed_notice_type": null
  },
  "fields": "…",
  "statements": "…",
  "processing_history": "…",
  "can_edit": true
}
```

### Reasons for denial

```http
GET /api/v1/denials/f607de72-8846-4e66-8c8e-158927d4d7a9/classification
```

Answer 200:

```json
{
  "primary_category": "DOCUMENTATION",
  "secondary_categories": [
    "SUBMISSION"
  ],
  "classification_status": "CLASSIFIED",
  "reasons": [
    {
      "reason_id": "R1",
      "original_reason": "The request did not include a record of conservative therapy.",
      "code": null,
      "code_meaning": null,
      "entered_by_owner": false,
      "primary_category": "DOCUMENTATION",
      "secondary_categories": [],
      "classification_status": "CLASSIFIED",
      "category_evidence": [
        {
          "category": "DOCUMENTATION",
          "basis": "EXPLICIT",
          "words": "did not include a record",
          "confidence": 0.9
        }
      ],
      "notes": [],
      "source": {
        "document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
        "filename": "prior_authorization_denial.pdf",
        "page": 1,
        "span_start": 465,
        "span_end": 526,
        "method": "TEXT_LAYER"
      }
    },
    "…"
  ],
  "method": "RULES"
}
```

### Search plan documents

```http
GET /api/v1/knowledge/search?q=prior+authorization+MRI
```

Answer 200:

```json
{
  "query": "prior authorization MRI",
  "search_wording_changes": [],
  "as_of": "2026-12-30",
  "document_type": null,
  "hits": [
    {
      "document_id": "e157cc1a-2da2-4e3d-bd41-e8952f68fe32",
      "title": "Synthetic Imaging Prior Authorization Guide",
      "version": "2.0",
      "document_type": "PA_REQUIREMENTS",
      "effective_date": "2026-01-01",
      "in_effect": true,
      "superseded": false,
      "plan_name": null,
      "section_heading": "Lumbar spine MRI (SYN-PROC-MRI-LUMBAR)",
      "page": null,
      "excerpt": "A prior authorization request for a lumbar spine MRI must include: - The requested service date. - The ordering provider's 10-digit identifier. - Documentati…",
      "relevance": 0.802,
      "weak_match": false
    },
    "…"
  ],
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Explanation in Telugu

```http
POST /api/v1/denials/f607de72-8846-4e66-8c8e-158927d4d7a9/explanation
```

```json
{"language": "te"}
```

Answer 200:

```json
{
  "explanation_id": "0721f6cc-0681-4f7c-b547-b21b0e4fcc6d",
  "denial_id": "f607de72-8846-4e66-8c8e-158927d4d7a9",
  "denial_document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
  "package_id": "3f1852f8-fdaa-494d-9a3e-e61b1396077a",
  "language": "te",
  "status": "READY",
  "evidence_status": "SUFFICIENT_EVIDENCE",
  "generation_method": "FIXED_TEXT",
  "validation": {
    "status": "PASSED",
    "sentences_checked": 29,
    "problems": [],
    "sources": {
      "in_file": 15,
      "in_stored_text": 0,
      "from_records": 0,
      "not_found": 0
    }
  },
  "human_review": "NOT_NEEDED",
  "summary": [
    {
      "sentence_id": "F28",
      "text": "కొన్ని పత్రాలు లేవని ప్లాన్ చెబుతోంది.",
      "basis": "NOTICE",
      "source_ids": [
        "E1"
      ],
      "original_text": null,
      "wording": "FIXED"
    },
    "…"
  ],
  "sections": "…",
  "sources": [
    {
      "source_id": "E1",
      "kind": "DENIAL_NOTICE",
      "title": "prior_authorization_denial.pdf",
      "document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
      "document_type": "DENIAL_NOTICE",
      "page_number": 1,
      "section": null,
      "version": null,
      "policy_identifier": null,
      "applicability_status": null,
      "traceability": "PAGE",
      "supporting_text": "The request did not include a record of conservative therapy.",
      "opens_in": "UPLOADED_DOCUMENT"
    },
    "…"
  ],
  "escalation": {
    "recommended": false,
    "reasons": [],
    "denial_document_id": "245f74fc-8ca0-4eb8-96ff-1fa7d3578941",
    "evidence_status": "SUFFICIENT_EVIDENCE",
    "missing_information": [],
    "source_ids": [
      "E1",
      "…"
    ],
    "support_category": "CLAIM_INQUIRY",
    "support_case": null
  },
  "suggested_questions": [
    "నా క్లెయిమ్ ఎందుకు తిరస్కరించారు?",
    "…"
  ],
  "is_current": true,
  "records_withheld": false,
  "created_at": "2026-12-30T12:03:41.647647Z",
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Ask about the notice

```http
POST /api/v1/denials/f607de72-8846-4e66-8c8e-158927d4d7a9/explanation/questions
```

```json
{"message": "Which rule was used?", "client_message_id": "2a138735-5e45-4dab-88b8-625a7424eefc", "language": "en"}
```

Answer 200:

```json
{
  "message_id": "a2138330-ba8c-49c0-a58a-54e92d5c1499",
  "question": "Which rule was used?",
  "topic": "POLICY",
  "answer_type": "DOCUMENT_GROUNDED",
  "language": "en",
  "sentences": [
    {
      "sentence_id": "A1",
      "text": "A plan document that applied at the time has a rule about this.",
      "basis": "POLICY",
      "source_ids": [
        "E3"
      ],
      "original_text": "A prior authorization request for a lumbar spine MRI must include: … Documentation of the duration of conservative therapy. The synthetic guideline expects a…",
      "wording": "FIXED"
    },
    "…"
  ],
  "sources": [
    {
      "source_id": "E3",
      "kind": "AUTHORIZATION_REQUIREMENT",
      "title": "Synthetic Imaging Prior Authorization Guide",
      "document_id": "e157cc1a-2da2-4e3d-bd41-e8952f68fe32",
      "document_type": "PA_REQUIREMENTS",
      "page_number": null,
      "section": "Lumbar spine MRI (SYN-PROC-MRI-LUMBAR)",
      "version": "2.0",
      "policy_identifier": null,
      "applicability_status": "APPLICABLE",
      "traceability": "SECTION_ONLY",
      "supporting_text": "A prior authorization request for a lumbar spine MRI must include:\n- The requested service date.\n- The ordering provider's 10-digit identifier.\n- Documentati…",
      "opens_in": "PLAN_DOCUMENT"
    },
    "…"
  ],
  "generation_method": "FIXED_TEXT",
  "escalation_reason": null,
  "suggested_questions": [
    "Why was my claim denied?",
    "…"
  ],
  "created_at": "2026-12-30T12:03:54.988389Z",
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Ask the assistant

```http
POST /api/v1/chat
```

```json
{"message": "What is my specialist copay?", "client_message_id": "a5a024b4-0ca3-4ebe-a203-4b75a099e424"}
```

Answer 200:

```json
{
  "session_id": "5c42f074-95ad-4ac7-a3ce-4ece50d9db3e",
  "message_id": "84e59f60-ef6b-4794-ae0f-819709612b21",
  "intent": "BENEFITS_INFO",
  "answer_type": "TOOL_RESULT",
  "evidence_status": "VERIFIED_RECORD",
  "answer_text": "Here is what your Synthetic Gold Plan record shows:\n\nSpecialist office visit\n- You pay at in-network providers: $40 copay\n- You pay outside the network: 40% …",
  "citations": [],
  "tool_executions": [
    {
      "tool_name": "get_plan_benefits",
      "result_status": "SUCCEEDED",
      "summary": "1 benefit entr(ies) for SYN-PLAN-GOLD-01"
    }
  ],
  "records": "…",
  "proposed_actions": [],
  "escalation": {
    "offered": false,
    "reason": null
  },
  "disclaimers": "…",
  "latency_ms": 26,
  "created_at": "2026-12-30T12:03:55.009405Z",
  "language": "en",
  "workflow": "…",
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Ask for a person

```http
POST /api/v1/denials/f607de72-8846-4e66-8c8e-158927d4d7a9/support-case
```

```json
{"reason": "REASON_UNCLEAR"}
```

Answer 201:

```json
{
  "case": {
    "case_id": "63626500-9748-44a0-a1e8-8cbbc37dcbae",
    "case_number": "CASE-2026-000001",
    "status": "OPEN"
  },
  "already_open": false,
  "created_at": "2026-12-30T12:03:55.071880Z"
}
```

### Review queue of a support agent (text withheld until the case is taken)

```http
GET /api/v1/denial-reviews?scope=queue
```

Answer 200:

```json
{
  "items": [
    {
      "case_id": "63626500-9748-44a0-a1e8-8cbbc37dcbae",
      "case_number": "CASE-2026-000001",
      "case_status": "OPEN",
      "denial_id": "f607de72-8846-4e66-8c8e-158927d4d7a9",
      "member_reference": "•••••••••001",
      "notice_type": "PRIOR_AUTHORIZATION_DENIAL",
      "reason_category": "DOCUMENTATION",
      "original_reason": null,
      "appeal_deadline": null,
      "content_withheld": true,
      "extraction_status": "COMPLETE",
      "evidence_status": "SUFFICIENT_EVIDENCE",
      "explanation_status": "READY",
      "triggers": [
        "REASON_UNCLEAR"
      ],
      "assigned_to": null,
      "created_at": "2026-12-30T12:03:55.071880Z",
      "updated_at": "2026-12-30T12:03:55.071880Z"
    }
  ],
  "total": 1,
  "data_environment": "SYNTHETIC_PROTOTYPE"
}
```

### Audit log

```http
GET /api/v1/admin/audit-events?limit=1
```

Answer 200:

```json
{
  "items": [
    {
      "id": 26,
      "occurred_at": "2026-12-30T12:03:55Z",
      "request_id": "3032d58f-ecf9-4e1e-a3e1-29a7d0af4d10",
      "actor": {
        "id": "7a57cbb4-5eb4-4f49-b88b-8f81005d3a42",
        "display_name": "Alex Operator",
        "role": "ADMIN"
      },
      "action": "AUTH_LOGIN_SUCCEEDED",
      "resource_type": "user",
      "resource_ref": "7a57cbb4-5eb4-4f49-b88b-8f81005d3a42",
      "outcome": "SUCCESS",
      "reason_code": null,
      "metadata": {
        "email_hash": "34e4209b66805bdc898321365b114552"
      }
    }
  ],
  "next_cursor": "26"
}
```

### A claim that doesn't exist or belongs to someone else

```http
GET /api/v1/claims/SYN-CLM-2026-999999
```

Answer 404:

```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "The requested item was not found.",
    "details": [],
    "request_id": "4586c5ed-7842-4f36-b174-6cabc360308f"
  }
}
```

## 3. All operations

"Errors" lists what the OpenAPI description declares for an operation. Some groups share one list, so not every code can occur everywhere.

<!-- generated: start -->

143 operations on 130 paths.

### Authentication

#### `POST /api/v1/auth/login`

Exchange email and password for an access token (public).

- **Access:** none (public)
- **Request body:** [LoginRequest](#loginrequest)
- **Response:** 200: [LoginResponse](#loginresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input, 429 limit reached

#### `POST /api/v1/auth/logout`

Revoke the current access token.

- **Access:** bearer token; any role
- **Response:** 204: empty
- **Errors:** 401 not signed in

#### `GET /api/v1/auth/me`

Current user profile.

- **Access:** bearer token; any role
- **Response:** 200: [MeResponse](#meresponse)
- **Errors:** 401 not signed in

#### `POST /api/v1/auth/password`

Change my password; every other session of mine ends.

- **Access:** bearer token; any role
- **Request body:** [ChangePasswordRequest](#changepasswordrequest)
- **Response:** 200: [LoginResponse](#loginresponse)
- **Errors:** 401 not signed in, 409 conflict, 422 invalid input, 429 limit reached

#### `POST /api/v1/auth/password-help`

Ask the administrators for a new password (public; the answer never says if the account exists).

- **Access:** none (public)
- **Request body:** [PasswordHelpRequest](#passwordhelprequest)
- **Response:** 202: no JSON body
- **Errors:** 422 invalid input, 429 limit reached

#### `POST /api/v1/auth/two-step/setup`

Start two-step sign-in: the key for an authenticator app.

- **Access:** bearer token; any role
- **Request body:** [PasswordOnly](#passwordonly)
- **Response:** 200: [TwoStepSetup](#twostepsetup)
- **Errors:** 401 not signed in, 409 conflict, 422 invalid input, 429 limit reached

#### `POST /api/v1/auth/two-step/confirm`

Turn two-step sign-in on with a first code; returns the recovery codes once.

- **Access:** bearer token; any role
- **Request body:** [ConfirmTwoStepRequest](#confirmtwosteprequest)
- **Response:** 200: [TwoStepEnabled](#twostepenabled)
- **Errors:** 401 not signed in, 409 conflict, 422 invalid input, 429 limit reached

#### `POST /api/v1/auth/two-step/stop`

Turn two-step sign-in off, with the password and a code.

- **Access:** bearer token; any role
- **Request body:** [StopTwoStepRequest](#stoptwosteprequest)
- **Response:** 200: [LoginResponse](#loginresponse)
- **Errors:** 401 not signed in, 409 conflict, 422 invalid input, 429 limit reached

### Documents and extraction

#### `GET /api/v1/documents`

My uploaded documents.

- **Access:** bearer token; `documents:read:own` (Member, Provider)
- **Response:** 200: [DocumentPage](#documentpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/documents`

Upload a synthetic PDF/PNG/JPEG document (stored privately; not analyzed yet).

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Request body:** [Body_upload_document_api_v1_documents_post](#body_upload_document_api_v1_documents_post) (multipart/form-data)
- **Response:** 201 / 200: [DocumentSummary](#documentsummary)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/documents/upload-options`

Which files can be uploaded: the types and limits this server enforces.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Response:** 200: [UploadOptions](#uploadoptions)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/documents/{document_id}`

One of my documents, with its latest analysis job, page details and extracted fields.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `document_id`: string (uuid) in path
- **Response:** 200: [DocumentDetail](#documentdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/documents/{document_id}/text`

The text read from my document, so I can check it; read on request and never stored.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `document_id`: string (uuid) in path
- **Response:** 200: [DocumentText](#documenttext)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/documents/{document_id}/download-link`

A short-lived signed link to download my document (expires in minutes; each use is checked and logged).

- **Access:** bearer token; `documents:read:attached` or `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent, Claims processor)
- **Parameters:** `document_id`: string (uuid) in path
- **Response:** 200: [DownloadLink](#downloadlink)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/documents/download/{token}`

Download a document with a signed link from POST /documents/{id}/download-link.

- **Access:** the signed token in the address; access is checked again
- **Parameters:** `token`: string in path
- **Response:** 200: no JSON body
- **Errors:** 410 link expired, 422 invalid input

#### `POST /api/v1/documents/{document_id}/analyze`

Start text extraction/OCR and field extraction; poll GET /documents/{id} for the result.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `document_id`: string (uuid) in path
- **Response:** 202: [AnalyzeResponse](#analyzeresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 411 length missing, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 500 internal error

### Document review (staff)

#### `GET /api/v1/document-reviews`

Review items on documents linked to my assigned cases.

- **Access:** bearer token; `documents:review:case_linked` (Agent)
- **Parameters:** `status`: `OPEN` / `RESOLVED`
- **Response:** 200: [app__schemas__document__ReviewQueue](#app__schemas__document__reviewqueue)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/document-reviews/{item_id}/decision`

Confirm, correct or reject a value; stored next to the AI value.

- **Access:** bearer token; `documents:review:case_linked` (Agent)
- **Parameters:** `item_id`: string (uuid) in path
- **Request body:** [ReviewDecisionRequest](#reviewdecisionrequest)
- **Response:** 200: [app__schemas__document__ReviewQueueItem](#app__schemas__document__reviewqueueitem)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

### Denials: intake, classification, evidence, explanation, conversation

#### `POST /api/v1/denials`

Start with one of my uploaded documents; it is read in the background.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Request body:** [CreateDenialRequest](#createdenialrequest)
- **Response:** 201 / 200: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials`

My denial notices, newest first.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `limit`: integer; `cursor`: string or null
- **Response:** 200: [DenialPage](#denialpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}`

One notice: status, extracted details with their sources, conflicts, corrections and past runs.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 200: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `DELETE /api/v1/denials/{denial_id}`

Remove the notice and its document (refused while a support case uses it).

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 204: empty
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/details`

Correct details and/or confirm them; the extracted values are kept unchanged.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [DetailsRequest](#detailsrequest)
- **Response:** 200: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/reprocess`

Read the document again; earlier runs are kept in the history.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [ReprocessRequest](#reprocessrequest)
- **Response:** 202: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/evidence`

Sort the stated reasons and gather the applicable policy text; 200 when nothing changed.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 201 / 200: [EvidencePackage](#evidencepackage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/evidence`

The latest evidence package, with the ranking behind every passage.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path; `kind`: list of `DENIAL_NOTICE` / `POLICY` / `BENEFIT` / `AUTHORIZATION_REQUIREMENT` / `REASON_CODE_GUIDE` / `CLAIM_RECORD` / `COVERAGE_RECORD` or null
- **Response:** 200: [EvidencePackage](#evidencepackage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/classification`

The reason categories of the latest evidence package, with the words they rest on.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 200: [ClassificationOut](#classificationout)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/explanation`

Explain my notice in English, Telugu or Hindi; 200 when the stored explanation is still current.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [ExplanationRequest](#explanationrequest)
- **Response:** 201 / 200: [DenialExplanation](#denialexplanation)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/explanation`

The latest explanation, and whether anything it rests on has changed since.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path; `language`: `en` / `te` / `hi` or null
- **Response:** 200: [DenialExplanation](#denialexplanation)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/explanation/questions`

Ask about this notice; answered from the notice and its evidence only.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [QuestionRequest](#questionrequest)
- **Response:** 200: [NoticeAnswer](#noticeanswer)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/explanation/questions`

My earlier questions about this notice with their answers.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 200: [NoticeConversation](#noticeconversation)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/explanation/escalate`

Send the notice, what is unclear and (if I agree) my questions to a support person.

- **Access:** bearer token; `cases:create` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [EscalationRequest](#escalationrequest)
- **Response:** 201 / 200: [EscalationResult](#escalationresult)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/cited-documents/{document_id}`

A plan document that this notice's explanation or answers cite, to open a citation in context.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path; `document_id`: string (uuid) in path
- **Response:** 200: [CitedDocument](#citeddocument)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/related-documents`

Compare another of my documents with the notice; differences are shown, never resolved.

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [RelatedDocumentRequest](#relateddocumentrequest)
- **Response:** 200: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `DELETE /api/v1/denials/{denial_id}/related-documents/{document_id}`

Stop comparing a document with the notice (the document itself stays).

- **Access:** bearer token; `documents:upload` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path; `document_id`: string (uuid) in path
- **Response:** 200: [DenialDetail](#denialdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/support-case`

Ask a person for help; returns the open case if there already is one.

- **Access:** bearer token; `cases:create` (Member, Provider)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [SupportRequest](#supportrequest)
- **Response:** 201 / 200: [CaseLink](#caselink)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

### Denials: human review

#### `GET /api/v1/denial-reviews`

Denial notices waiting for a person, oldest first.

- **Access:** bearer token; `cases:read:assigned` or `cases:read:metadata_all` or `cases:read:queue` (Agent, Admin)
- **Parameters:** `scope` (required): `queue` / `assigned` / `all`; `limit`: integer; `offset`: integer
- **Response:** 200: [app__schemas__denial_review__ReviewQueue](#app__schemas__denial_review__reviewqueue)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `GET /api/v1/denials/{denial_id}/review`

What people found about this notice: findings, requests and human-written explanations.

- **Access:** bearer token; `documents:read:case_linked` or `documents:read:own` (Member, Provider, Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Response:** 200: [DenialReview](#denialreview)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/review/fields`

Confirm, correct or mark as absent one detail; stored beside the extracted value.

- **Access:** bearer token; `documents:review:case_linked` (Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [FieldReviewRequest](#fieldreviewrequest)
- **Response:** 201: [DenialReview](#denialreview)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/review/information-request`

Ask the customer for missing documents or information.

- **Access:** bearer token; `documents:review:case_linked` (Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [InformationRequestBody](#informationrequestbody)
- **Response:** 201: [DenialReview](#denialreview)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

#### `POST /api/v1/denials/{denial_id}/review/explanation`

Add an explanation written by a person, shown to the customer as such.

- **Access:** bearer token; `documents:review:case_linked` (Agent)
- **Parameters:** `denial_id`: string (uuid) in path
- **Request body:** [HumanExplanationRequest](#humanexplanationrequest)
- **Response:** 201: [DenialReview](#denialreview)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 429 limit reached, 500 internal error

### Assistant conversation

#### `POST /api/v1/chat`

Ask the assistant (document-grounded answers).

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Request body:** [ChatRequest](#chatrequest)
- **Response:** 200: [ChatResponse](#chatresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `GET /api/v1/chat/speech`

Whether voice input is available, and its limits.

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Response:** 200: [SpeechStatus](#speechstatus)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `POST /api/v1/chat/transcriptions`

Turn a short voice recording into text on this server (the audio is not stored or sent elsewhere).

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Request body:** [Body_transcribe_audio_api_v1_chat_transcriptions_post](#body_transcribe_audio_api_v1_chat_transcriptions_post) (multipart/form-data)
- **Response:** 200: [TranscriptionResponse](#transcriptionresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 413 too large, 415 wrong type, 422 invalid input, 429 limit reached, 503 unavailable

#### `POST /api/v1/chat/messages/{message_id}/translate`

Show one of my answers in another language.

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Parameters:** `message_id`: string (uuid) in path
- **Request body:** [TranslateRequest](#translaterequest)
- **Response:** 200: [TranslateResponse](#translateresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `GET /api/v1/chat/messages/{message_id}/explanation`

Why one of my answers says what it says: the steps, searches and evidence it used.

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Parameters:** `message_id`: string (uuid) in path
- **Response:** 200: [AnswerExplanation](#answerexplanation)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `GET /api/v1/chat/sessions`

My recent conversations.

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Parameters:** `limit`: integer
- **Response:** 200: [SessionPage](#sessionpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `GET /api/v1/chat/sessions/{session_id}`

One of my conversations.

- **Access:** bearer token; `chat:use` (Member, Provider, Agent, Admin)
- **Parameters:** `session_id`: string (uuid) in path
- **Response:** 200: [SessionDetail](#sessiondetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

#### `POST /api/v1/chat/messages/{message_id}/feedback`

Rate one of my assistant answers (helpful / not helpful).

- **Access:** bearer token; `feedback:create` (Member, Provider, Agent, Admin)
- **Parameters:** `message_id`: string (uuid) in path
- **Request body:** [FeedbackRequest](#feedbackrequest)
- **Response:** 200: [FeedbackResponse](#feedbackresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input, 429 limit reached, 503 unavailable

### Plan documents and search

#### `GET /api/v1/knowledge/documents`

Plan documents I may read (members: general documents and my own plan).

- **Access:** bearer token; `knowledge:read` (Member, Provider, Agent, Admin)
- **Response:** 200: list of [PlanDocumentSummary](#plandocumentsummary)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours

#### `GET /api/v1/knowledge/documents/{document_id}`

Read one plan document, by section.

- **Access:** bearer token; `knowledge:read` (Member, Provider, Agent, Admin)
- **Parameters:** `document_id`: string (uuid) in path
- **Response:** 200: [PlanDocumentDetail](#plandocumentdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

#### `GET /api/v1/knowledge/search`

Search plan documents, with document-type and effective-date filters.

- **Access:** bearer token; `knowledge:read` (Member, Provider, Agent, Admin)
- **Parameters:** `q` (required): string; `document_type`: `BENEFIT_GUIDE` / `FAQ` / `PROCESS_MANUAL` / `PA_REQUIREMENTS` / `CLAIMS_GUIDE` / `SUPPORT_PROCEDURE` or null; `as_of`: string (date) or null; `include_superseded`: boolean
- **Response:** 200: [KnowledgeSearchResponse](#knowledgesearchresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

#### `GET /api/v1/knowledge/versions`

Documents that have more than one version.

- **Access:** bearer token; `policy_changes:read` (Provider, Agent, Admin)
- **Response:** 200: list of [VersionedDocument](#versioneddocument)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours

#### `GET /api/v1/knowledge/versions/{document_key}/compare`

What changed between two versions, and which documentation requirements are affected.

- **Access:** bearer token; `policy_changes:read` (Provider, Agent, Admin)
- **Parameters:** `document_key`: string in path; `from_version`: string or null; `to_version`: string or null
- **Response:** 200: [VersionComparison](#versioncomparison)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

### Claims

#### `GET /api/v1/claims`

List my claims (members).

- **Access:** bearer token; `claims:read:own` (Member)
- **Parameters:** `status`: list of [ClaimStatus](#claimstatus) or null; `limit`: integer; `cursor`: string or null
- **Response:** 200: [ClaimPage](#claimpage)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/claims/records.pdf`

All my records as a PDF to read or print (members).

- **Access:** bearer token; `claims:read:own` (Member)
- **Parameters:** `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/claims/{claim_number}`

Get one claim the caller is permitted to see.

- **Access:** bearer token; `claims:read:case_linked` or `claims:read:own` (Member, Agent)
- **Parameters:** `claim_number`: string in path
- **Response:** 200: [ClaimDetail](#claimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

#### `GET /api/v1/claims/{claim_number}/history`

What happened to one of my claims, and the amounts once it is paid (members).

- **Access:** bearer token; `claims:read:own` (Member)
- **Parameters:** `claim_number`: string in path
- **Response:** 200: [ClaimHistory](#claimhistory)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

#### `GET /api/v1/claims/{claim_number}/record.pdf`

One of my claims with its appeals, as a PDF to read or print (members).

- **Access:** bearer token; `claims:read:own` (Member)
- **Parameters:** `claim_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

### Claim submission and processing

#### `POST /api/v1/provider/eligibility`

Check a member's coverage on a service date.

- **Access:** bearer token; `claims:submit` (Provider)
- **Request body:** [EligibilityRequest](#eligibilityrequest)
- **Response:** 200: [EligibilityResult](#eligibilityresult)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/bill-reading`

Read a bill I uploaded, to fill in the claim form; nothing is saved or sent.

- **Access:** bearer token; `claims:submit` (Provider)
- **Request body:** [BillReadingRequest](#billreadingrequest)
- **Response:** 200: [BillReading](#billreading)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/claims`

Submit a claim to the insurer.

- **Access:** bearer token; `claims:submit` (Provider)
- **Request body:** [SubmitClaimRequest](#submitclaimrequest)
- **Response:** 201: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/claims`

Claims my organization submitted, newest first.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `status`: list of [ClaimStatus](#claimstatus) or null
- **Response:** 200: [StaffClaimPage](#staffclaimpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/claims/{claim_number}`

One claim my organization submitted.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `claim_number`: string in path
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/claims/{claim_number}/record.pdf`

One claim my organization submitted, as a PDF to read or print.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `claim_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/claims/{claim_number}/information`

Send the information the insurer asked for.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `claim_number`: string in path
- **Request body:** [ProvideInformationRequest](#provideinformationrequest)
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/claims/{claim_number}/correction`

Correct a claim that isn't decided yet.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `claim_number`: string in path
- **Request body:** [CorrectClaimRequest](#correctclaimrequest)
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/claims/{claim_number}/cancellation`

Cancel a claim that isn't decided yet.

- **Access:** bearer token; `claims:submit` (Provider)
- **Parameters:** `claim_number`: string in path
- **Request body:** [CancelClaimRequest](#cancelclaimrequest)
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/member/eligibility`

My coverage, services and approvals on a date.

- **Access:** bearer token; `claims:submit:own` (Member)
- **Parameters:** `service_date` (required): string (date)
- **Response:** 200: [EligibilityResult](#eligibilityresult)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/member/claims`

Send the insurer a bill I paid.

- **Access:** bearer token; `claims:submit:own` (Member)
- **Request body:** [MemberClaimRequest](#memberclaimrequest)
- **Response:** 201: [ClaimHistory](#claimhistory)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/member/claims/{claim_number}/information`

Send the information the insurer asked me for.

- **Access:** bearer token; `claims:submit:own` (Member)
- **Parameters:** `claim_number`: string in path
- **Request body:** [ProvideInformationRequest](#provideinformationrequest)
- **Response:** 200: [ClaimHistory](#claimhistory)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/member/claims/{claim_number}/correction`

Correct a claim I sent that isn't decided yet.

- **Access:** bearer token; `claims:submit:own` (Member)
- **Parameters:** `claim_number`: string in path
- **Request body:** [CorrectClaimRequest](#correctclaimrequest)
- **Response:** 200: [ClaimHistory](#claimhistory)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/member/claims/{claim_number}/cancellation`

Cancel a claim I sent that isn't decided yet.

- **Access:** bearer token; `claims:submit:own` (Member)
- **Parameters:** `claim_number`: string in path
- **Request body:** [CancelClaimRequest](#cancelclaimrequest)
- **Response:** 200: [ClaimHistory](#claimhistory)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/claim-processing`

The insurer's claim queue, oldest first.

- **Access:** bearer token; `claims:process` (Claims processor)
- **Parameters:** `status`: list of [ClaimStatus](#claimstatus) or null
- **Response:** 200: [StaffClaimPage](#staffclaimpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/claim-processing/{claim_number}`

One claim with the facts a processor needs.

- **Access:** bearer token; `claims:process` (Claims processor)
- **Parameters:** `claim_number`: string in path
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/claim-processing/{claim_number}/record.pdf`

One claim as a PDF to read or print (the insurer's staff).

- **Access:** bearer token; `claims:process` (Claims processor)
- **Parameters:** `claim_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/claim-processing/{claim_number}/decision`

Start, ask for information, pay or deny (always a person's decision).

- **Access:** bearer token; `claims:process` (Claims processor)
- **Parameters:** `claim_number`: string in path
- **Request body:** [ClaimDecisionRequest](#claimdecisionrequest)
- **Response:** 200: [StaffClaimDetail](#staffclaimdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

### Prior authorization requests and decisions

#### `POST /api/v1/provider/authorizations`

Request prior authorization, with documents.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Request body:** [SubmitAuthorizationRequest](#submitauthorizationrequest)
- **Response:** 201: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/authorizations`

Requests of my organization, newest first.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Parameters:** `status`: list of [AuthorizationStatus](#authorizationstatus) or null
- **Response:** 200: [AuthorizationPage](#authorizationpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/authorizations/{auth_number}`

One request of my organization.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Parameters:** `auth_number`: string in path
- **Response:** 200: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/provider/authorizations/{auth_number}/record.pdf`

One request my organization sent, as a PDF to read or print.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Parameters:** `auth_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/authorizations/{auth_number}/information`

Send the information or documents the insurer asked for.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Parameters:** `auth_number`: string in path
- **Request body:** [AuthorizationReplyRequest](#authorizationreplyrequest)
- **Response:** 200: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/provider/authorizations/{auth_number}/cancel`

Cancel a request that has no decision yet.

- **Access:** bearer token; `authorizations:request` (Provider)
- **Parameters:** `auth_number`: string in path
- **Request body:** [CancelAuthorizationRequest](#cancelauthorizationrequest)
- **Response:** 200: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization-reviews`

The insurer's review queue: urgent first, then oldest first.

- **Access:** bearer token; `authorizations:decide` (Claims processor)
- **Parameters:** `status`: list of [AuthorizationStatus](#authorizationstatus) or null
- **Response:** 200: [AuthorizationPage](#authorizationpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization-reviews/{auth_number}`

One request with its documents and the facts a reviewer needs.

- **Access:** bearer token; `authorizations:decide` (Claims processor)
- **Parameters:** `auth_number`: string in path
- **Response:** 200: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization-reviews/{auth_number}/record.pdf`

One request as a PDF to read or print (the insurer's staff).

- **Access:** bearer token; `authorizations:decide` (Claims processor)
- **Parameters:** `auth_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/authorization-reviews/{auth_number}/decision`

Start, ask for information, approve or deny (always a person's decision).

- **Access:** bearer token; `authorizations:decide` (Claims processor)
- **Parameters:** `auth_number`: string in path
- **Request body:** [AuthorizationDecisionRequest](#authorizationdecisionrequest)
- **Response:** 200: [AuthorizationDetail](#authorizationdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/my-authorizations`

Prior authorization requests about me, newest first (members).

- **Access:** bearer token; `authorizations:read:own` (Member)
- **Response:** 200: [MemberAuthorizations](#memberauthorizations)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/my-authorizations/{auth_number}/record.pdf`

One prior authorization about me, as a PDF to read or print (members).

- **Access:** bearer token; `authorizations:read:own` (Member)
- **Parameters:** `auth_number`: string in path; `utc_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

### Appeals against a denied claim

#### `POST /api/v1/appeals`

Appeal a denied claim of mine, or of my organization, with documents.

- **Access:** bearer token; `appeals:file` (Member, Provider)
- **Request body:** [FileAppealRequest](#fileappealrequest)
- **Response:** 201: [AppealDetail](#appealdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/appeals`

Appeals on my claims, or my organization's claims, newest first.

- **Access:** bearer token; `appeals:file` (Member, Provider)
- **Parameters:** `claim_number`: string or null
- **Response:** 200: [MyAppeals](#myappeals)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/appeals/{appeal_number}/information`

Send the information or documents the insurer asked for.

- **Access:** bearer token; `appeals:file` (Member, Provider)
- **Parameters:** `appeal_number`: string in path
- **Request body:** [AppealReplyRequest](#appealreplyrequest)
- **Response:** 200: [AppealDetail](#appealdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/appeals/{appeal_number}/withdraw`

Withdraw an appeal that has no decision yet.

- **Access:** bearer token; `appeals:file` (Member, Provider)
- **Parameters:** `appeal_number`: string in path
- **Request body:** [WithdrawAppealRequest](#withdrawappealrequest)
- **Response:** 200: [AppealDetail](#appealdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/appeal-reviews`

The insurer's appeal queue, oldest first.

- **Access:** bearer token; `appeals:decide` (Claims processor)
- **Parameters:** `status`: list of [AppealStatus](#appealstatus) or null
- **Response:** 200: [AppealPage](#appealpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/appeal-reviews/{appeal_number}`

One appeal with its documents and the denied claim.

- **Access:** bearer token; `appeals:decide` (Claims processor)
- **Parameters:** `appeal_number`: string in path
- **Response:** 200: [AppealDetail](#appealdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/appeal-reviews/{appeal_number}/decision`

Start, ask, overturn (pays the claim) or uphold; never by the person who denied the claim.

- **Access:** bearer token; `appeals:decide` (Claims processor)
- **Parameters:** `appeal_number`: string in path
- **Request body:** [AppealDecisionRequest](#appealdecisionrequest)
- **Response:** 200: [AppealDetail](#appealdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

### Notifications of the signed-in user

#### `GET /api/v1/notifications`

My latest notifications and how many are unread.

- **Access:** bearer token; any role
- **Response:** 200: [NotificationList](#notificationlist)
- **Errors:** 401 not signed in

#### `POST /api/v1/notifications/read`

Mark some or all of my notifications as read.

- **Access:** bearer token; any role
- **Request body:** [MarkReadRequest](#markreadrequest)
- **Response:** 200: [NotificationList](#notificationlist)
- **Errors:** 401 not signed in, 422 invalid input

### Health standard format (HL7 FHIR R4)

#### `GET /api/v1/fhir/metadata`

What this FHIR server can do.

- **Access:** none (public)
- **Response:** 200: no JSON body
- **Errors:** none declared

#### `GET /api/v1/fhir/Patient/{key}`

A member, without personal details.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/Patient/{key}/$everything`

All my own records in one Bundle.

- **Access:** bearer token; `claims:read:own` (Member)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/Coverage/{key}`

A member's coverage.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/Organization/{key}`

A clinic or the insurer.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string (uuid) in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/Claim`

Claims and prior authorization requests.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `_id`: string or null; `patient`: string or null; `use`: `claim` / `preauthorization` or null; `_revinclude`: `ClaimResponse:request` or null; `_count`: integer; `_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `POST /api/v1/fhir/Claim`

Send the insurer a claim from the clinic's own system.

- **Access:** bearer token; `claims:submit` (Provider)
- **Request body:** object
- **Response:** 201: no JSON body
- **Errors:** 422 invalid input

#### `POST /api/v1/fhir/Claim/$validate`

Check a claim file without sending it.

- **Access:** bearer token; `claims:submit` (Provider)
- **Request body:** object
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/Claim/{key}`

One claim or prior authorization request.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/ClaimResponse`

Where claims and requests stand.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `_id`: string or null; `patient`: string or null; `_count`: integer; `_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/ClaimResponse/{key}`

Where one claim or request stands.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/ExplanationOfBenefit`

Decided claims with their amounts.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `_id`: string or null; `patient`: string or null; `_count`: integer; `_offset`: integer
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

#### `GET /api/v1/fhir/ExplanationOfBenefit/{key}`

One decided claim with its amounts.

- **Access:** bearer token; `claims:process` or `claims:read:own` or `claims:submit` (Member, Provider, Claims processor)
- **Parameters:** `key`: string in path
- **Response:** 200: no JSON body
- **Errors:** 422 invalid input

### Benefits

#### `GET /api/v1/benefits/{plan_code}`

Get plan-level benefits (members: own plan only).

- **Access:** bearer token; `benefits:read:any` or `benefits:read:own` (Member, Provider, Agent, Claims processor, Admin)
- **Parameters:** `plan_code`: string in path; `benefit_category`: string or null
- **Response:** 200: [BenefitsResponse](#benefitsresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

### Authorization requirements and readiness

#### `GET /api/v1/authorization/requirements/{procedure_code}`

Configured documentation requirements for a fictional procedure, with verified sources.

- **Access:** bearer token; `requirements:read` (Member, Provider, Agent, Admin)
- **Parameters:** `procedure_code`: string in path
- **Response:** 200: [RequirementSetResponse](#requirementsetresponse)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 422 invalid input

#### `GET /api/v1/authorization/requirement-sets`

Active fictional requirement sets (for choosing a procedure; added in Phase 6, D6-07).

- **Access:** bearer token; `requirements:read` (Member, Provider, Agent, Admin)
- **Response:** 200: list of [RequirementSetSummary](#requirementsetsummary)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/authorization/readiness`

Create a documentation-readiness checklist (NOT an approval or denial).

- **Access:** bearer token; `readiness:create` (Provider)
- **Request body:** [ReadinessRequest](#readinessrequest)
- **Response:** 201: [ChecklistDetail](#checklistdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization/checklists`

My readiness checklists.

- **Access:** bearer token; `readiness:read:own` (Provider)
- **Response:** 200: [ChecklistPage](#checklistpage)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization/checklists/{checklist_id}`

One of my readiness checklists.

- **Access:** bearer token; `readiness:read:case_linked` or `readiness:read:own` (Provider, Agent)
- **Parameters:** `checklist_id`: string (uuid) in path
- **Response:** 200: [ChecklistDetail](#checklistdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization/checklists/{checklist_id}/items/{requirement_code}/explanation`

Why this checklist item has its status: the rule, what it found, the evidence.

- **Access:** bearer token; `readiness:read:case_linked` or `readiness:read:own` (Provider, Agent)
- **Parameters:** `checklist_id`: string (uuid) in path; `requirement_code`: string in path
- **Response:** 200: [ItemExplanation](#itemexplanation)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/authorization/review-queue`

Checklist items on my assigned cases that a person still has to check.

- **Access:** bearer token; `readiness:review:case_linked` (Agent)
- **Response:** 200: [ReadinessReviewQueue](#readinessreviewqueue)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/authorization/checklists/{checklist_id}/items/{requirement_code}/review`

Record my check of one checklist item; the computed status is unchanged.

- **Access:** bearer token; `readiness:review:case_linked` (Agent)
- **Parameters:** `checklist_id`: string (uuid) in path; `requirement_code`: string in path
- **Request body:** [ItemReviewRequest](#itemreviewrequest)
- **Response:** 200: [ChecklistDetail](#checklistdetail)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

### Support cases

#### `POST /api/v1/support-cases`

Create a support case (user-confirmed; idempotent per Idempotency-Key).

- **Access:** bearer token; `cases:create` (Member, Provider)
- **Parameters:** `Idempotency-Key`: string or null in header
- **Request body:** [CreateCaseRequest](#createcaserequest)
- **Response:** 201 / 200: [CaseDetail](#casedetail)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

#### `GET /api/v1/support-cases`

Cases in a permitted scope: mine | queue (unassigned OPEN) | assigned | all (admin).

- **Access:** bearer token; `cases:read:assigned` or `cases:read:metadata_all` or `cases:read:own` or `cases:read:queue` (Member, Provider, Agent, Admin)
- **Parameters:** `scope`: `mine` / `queue` / `assigned` / `all` or null; `status`: list of `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED` or null; `category`: `BENEFITS_QUESTION` / `CLAIM_INQUIRY` / `DOCUMENT_ISSUE` / `PA_READINESS_REVIEW` / `KNOWLEDGE_GAP` / `TECHNICAL_ISSUE` / `OTHER` or null; `case_number`: string or null; `created_from`: string (date-time) or null; `created_to`: string (date-time) or null; `limit`: integer; `cursor`: string or null
- **Response:** 200: [CasePage](#casepage)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

#### `GET /api/v1/support-cases/{case_id}`

A case visible to me (creator, assigned agent, queue agent or admin).

- **Access:** bearer token; `cases:read:assigned` or `cases:read:metadata_all` or `cases:read:own` or `cases:read:queue` (Member, Provider, Agent, Admin)
- **Parameters:** `case_id`: string (uuid) in path
- **Response:** 200: [CaseDetail](#casedetail)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

#### `PATCH /api/v1/support-cases/{case_id}`

Validated status/assignment change or note (optimistic version check).

- **Access:** bearer token; `cases:assign:any` or `cases:update:assigned` or `cases:update:own` (Member, Provider, Agent, Admin)
- **Parameters:** `case_id`: string (uuid) in path
- **Request body:** [UpdateCaseRequest](#updatecaserequest)
- **Response:** 200: [CaseDetail](#casedetail)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

#### `GET /api/v1/support-cases/{case_id}/handoff`

Source-linked handoff summary (assigned agent only).

- **Access:** bearer token; `cases:read:assigned` or `cases:read:metadata_all` or `cases:read:own` or `cases:read:queue` (Member, Provider, Agent, Admin)
- **Parameters:** `case_id`: string (uuid) in path
- **Response:** 200: [CaseHandoff](#casehandoff)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

#### `GET /api/v1/support-cases/{case_id}/similar`

Possibly related cases I can already see (staff only, for review).

- **Access:** bearer token; `cases:read:assigned` or `cases:read:metadata_all` or `cases:read:own` or `cases:read:queue` (Member, Provider, Agent, Admin)
- **Parameters:** `case_id`: string (uuid) in path
- **Response:** 200: [SimilarCases](#similarcases)
- **Errors:** 400 bad request, 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input, 500 internal error

### Administration

#### `GET /api/v1/admin/metrics`

Aggregate operational counts for a UTC date range (≤366 days).

- **Access:** bearer token; `metrics:read` (Admin)
- **Parameters:** `from`: string (date) or null; `to`: string (date) or null
- **Response:** 200: object
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/support-operations`

Backlog ageing, agent workload, timing, document processing and rework indicators.

- **Access:** bearer token; `metrics:read` (Admin)
- **Parameters:** `from`: string (date) or null; `to`: string (date) or null
- **Response:** 200: object
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/knowledge-gaps`

Unanswered/conflicting question topics (aggregated).

- **Access:** bearer token; `knowledge_gaps:read` (Admin)
- **Parameters:** `from`: string (date) or null; `to`: string (date) or null
- **Response:** 200: object
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/audit-events`

Audit events, newest first (read-only).

- **Access:** bearer token; `audit:read` (Admin)
- **Parameters:** `from`: string (date-time) or null; `to`: string (date-time) or null; `action`: string or null; `outcome`: `SUCCESS` / `DENIED` / `FAILURE` or null; `actor_user_id`: string (uuid) or null; `resource_type`: string or null; `resource_ref`: string or null; `limit`: integer; `cursor`: integer or null
- **Response:** 200: object
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/support-agents`

Active support agents (assignment targets).

- **Access:** bearer token; `cases:assign:any` (Admin)
- **Response:** 200: list of [AgentSummary](#agentsummary)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/users/options`

Plans and organizations a new user can join.

- **Access:** bearer token; `users:manage` (Admin)
- **Response:** 200: [UserFormOptions](#userformoptions)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `GET /api/v1/admin/users`

All user accounts.

- **Access:** bearer token; `users:manage` (Admin)
- **Parameters:** `role`: `MEMBER` / `PROVIDER` / `SUPPORT_AGENT` / `CLAIMS_PROCESSOR` / `ADMIN` or null
- **Response:** 200: list of [ManagedUser](#manageduser)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `POST /api/v1/admin/users`

Create a member, provider, support agent or claims processor.

- **Access:** bearer token; `users:manage` (Admin)
- **Request body:** [CreateUserRequest](#createuserrequest)
- **Response:** 201: [ManagedUser](#manageduser)
- **Errors:** 401 not signed in, 403 role not allowed, 409 conflict, 422 invalid input

#### `POST /api/v1/admin/users/{user_id}/access`

Block or unblock a user, or turn off their two-step sign-in; their sessions end at once.

- **Access:** bearer token; `users:manage` (Admin)
- **Parameters:** `user_id`: string (uuid) in path
- **Request body:** [UserAccessRequest](#useraccessrequest)
- **Response:** 200: [ManagedUser](#manageduser)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `POST /api/v1/admin/users/{user_id}/password-reset`

Give a user a temporary password, shown once and valid for 24 hours.

- **Access:** bearer token; `users:manage` (Admin)
- **Parameters:** `user_id`: string (uuid) in path
- **Response:** 200: [TemporaryPassword](#temporarypassword)
- **Errors:** 401 not signed in, 403 role not allowed, 404 not found or not yours, 409 conflict, 422 invalid input

#### `GET /api/v1/admin/policies`

Policies indexed as evidence for denial notices, with versions, dates and index state.

- **Access:** bearer token; `config:manage` (Admin)
- **Response:** 200: list of [PolicyDocument](#policydocument)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

#### `POST /api/v1/admin/policies/reindex`

Index the policy folder again: what changed, or one named document in any case.

- **Access:** bearer token; `config:manage` (Admin)
- **Request body:** [ReindexRequest](#reindexrequest)
- **Response:** 200: [ReindexResult](#reindexresult)
- **Errors:** 401 not signed in, 403 role not allowed, 422 invalid input

### Monitoring

#### `GET /api/v1/metrics`

Prometheus text format: this API process's counters and timings, plus database-wide gauges.

- **Access:** bearer token; `metrics:read` (Admin)
- **Response:** 200: no JSON body
- **Errors:** 401 not signed in, 403 role not allowed

#### `GET /api/v1/admin/operations`

Operations report: queue, workers, uploads, assistant, timings, audit chain and alerts.

- **Access:** bearer token; `metrics:read` (Admin)
- **Response:** 200: object
- **Errors:** 401 not signed in, 403 role not allowed

### Health

#### `GET /api/v1/health`

Liveness and database readiness (public).

- **Access:** none (public)
- **Response:** 200: [HealthResponse](#healthresponse)
- **Errors:** 503 unavailable

#### `GET /api/v1/health/live`

Liveness: the process is up (no dependencies checked).

- **Access:** none (public)
- **Response:** 200: object
- **Errors:** none declared

#### `GET /api/v1/health/ready`

Readiness: database reachable, schema at the expected migration, document storage writable.

- **Access:** none (public)
- **Response:** 200: [ReadinessResponse](#readinessresponse)
- **Errors:** 503 unavailable

### Schemas

Fields marked * are required.

#### AcceptedType

`mime_type`*: string; `extensions`*: list of string.

#### AgentSummary

`id`*: string (uuid); `display_name`*: string; `open_assigned_count`*: integer.

#### AnalyzeResponse

`job_id`*: string (uuid); `status`*: `QUEUED` / `RUNNING` / `COMPLETED` / `COMPLETED_WITH_WARNINGS` / `FAILED`; `created_at`*: string.

#### AnswerExplanation

`message_id`*: string (uuid); `question`*: string or null; `answered_at`*: string; `answer_type`*: string or null; `evidence_status`*: string or null; `citation_check`*: string or null; `interpretation`*: [Interpretation](#interpretation) or null; `steps`*: list of [app__schemas__chat__WorkflowStep](#app__schemas__chat__workflowstep); `searches`*: list of [SearchExplanation](#searchexplanation); `search_recorded`*: boolean; `records_used`*: list of [RecordUsed](#recordused); `citations`*: list of [CitedSource](#citedsource); `missing_information`*: list of string; `limits`*: list of string.

#### AppealDecisionRequest

`version`*: integer; `action`*: `START` / `REQUEST_INFORMATION` / `OVERTURN` / `UPHOLD`; `message`: string or null; `allowed_amount`: number or string or null; `member_responsibility`: number or string or null.

#### AppealDetail

`appeal_number`*: string; `claim_number`*: string; `filed_by`*: `MEMBER` / `PROVIDER`; `member_number`*: string; `provider_name`*: string or null; `service_name`*: string or null; `service_date`*: string (date); `denial_description`*: string or null; `status`*: [AppealStatus](#appealstatus); `status_description`*: string; `created_at`*: string; `last_status_change_at`*: string; `version`*: integer; `reason`*: string or null; `documents`*: list of [AttachedDocument](#attacheddocument); `events`*: list of [AppealEventOut](#appealeventout); `claim`*: [StaffClaimDetail](#staffclaimdetail) or null; `notice`*: string or null; `allowed_actions`*: list of `START` / `REQUEST_INFORMATION` / `OVERTURN` / `UPHOLD` or `PROVIDE_INFORMATION` / `WITHDRAW`.

#### AppealEventOut

`event_type`*: string; `to_status`*: [AppealStatus](#appealstatus); `actor`*: `MEMBER` / `PROVIDER` / `INSURER`; `note`*: string or null; `created_at`*: string.

#### AppealPage

`items`*: list of [AppealSummary](#appealsummary); `has_more`*: boolean; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### AppealReplyRequest

`version`*: integer; `message`*: string; `document_ids`: list of string (uuid).

#### AppealStatus

`SUBMITTED` / `IN_REVIEW` / `PENDING_INFORMATION` / `OVERTURNED` / `UPHELD` / `WITHDRAWN`.

#### AppealSummary

`appeal_number`*: string; `claim_number`*: string; `filed_by`*: `MEMBER` / `PROVIDER`; `member_number`*: string; `provider_name`*: string or null; `service_name`*: string or null; `service_date`*: string (date); `denial_description`*: string or null; `status`*: [AppealStatus](#appealstatus); `status_description`*: string; `created_at`*: string; `last_status_change_at`*: string; `version`*: integer.

#### ApplicabilityOut

`plan_code`*: string or null; `plan_status`*: `CONFIRMED` / `FROM_ACCOUNT` / `UNKNOWN` / `NOT_RECOGNISED` / `DIFFERS_FROM_ACCOUNT`; `relevant_date`*: string (date) or null; `date_basis`*: `DATE_OF_SERVICE` / `NOTICE_DATE` / `UNKNOWN` / `CONFLICTING`; `date_entered_by_owner`: boolean; `named_policy`*: string or null; `named_policy_status`*: `FOUND` / `NOT_FOUND` / `NOT_NAMED`; `status`*: `CONFIRMED` / `UNCERTAIN`.

#### AssessmentOut

`status`*: `SUFFICIENT_EVIDENCE` / `PARTIAL_EVIDENCE` / `INSUFFICIENT_EVIDENCE` / `CONFLICTING_EVIDENCE` / `OUTDATED_EVIDENCE` / `POLICY_NOT_FOUND` / `NEEDS_MANUAL_REVIEW`; `reasons`*: list of [ReasonAssessmentOut](#reasonassessmentout); `conflicts`*: list of [Conflict](#conflict); `missing_information`*: list of string.

#### AttachedDocument

`document_id`*: string (uuid); `original_filename`*: string; `mime_type`*: string; `size_bytes`*: integer; `attached_at`*: string; `available`*: boolean.

#### AuthorizationDecisionRequest

`version`*: integer; `action`*: `START` / `REQUEST_INFORMATION` / `APPROVE` / `DENY`; `reason_code`: `AD-01` / `AD-02` / `AD-03` / `AD-04` or null; `message`: string or null; `valid_from`: string (date) or null; `valid_to`: string (date) or null.

#### AuthorizationDetail

`auth_number`*: string; `member_number`*: string; `plan_code`*: string; `provider_name`*: string; `service_name`*: string; `service_date`*: string (date); `urgency`*: `STANDARD` / `URGENT`; `status`*: [AuthorizationStatus](#authorizationstatus); `status_description`*: string; `valid_from`*: string (date) or null; `valid_to`*: string (date) or null; `created_at`*: string; `last_status_change_at`*: string; `version`*: integer; `justification`*: string; `documents`*: list of [AttachedDocument](#attacheddocument); `events`*: list of [AuthorizationEventOut](#authorizationeventout); `checks`*: list of [ClaimCheck](#claimcheck); `allowed_actions`*: list of `START` / `REQUEST_INFORMATION` / `APPROVE` / `DENY` or `PROVIDE_INFORMATION` / `CANCEL`; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### AuthorizationEventOut

`event_type`*: string; `to_status`*: [AuthorizationStatus](#authorizationstatus); `actor`*: `PROVIDER` / `INSURER`; `note`*: string or null; `created_at`*: string.

#### AuthorizationPage

`items`*: list of [AuthorizationSummary](#authorizationsummary); `has_more`*: boolean; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### AuthorizationReplyRequest

`version`*: integer; `message`*: string; `document_ids`: list of string (uuid).

#### AuthorizationStatus

`SUBMITTED` / `IN_REVIEW` / `PENDING_INFORMATION` / `APPROVED` / `DENIED` / `CANCELLED`.

#### AuthorizationSummary

`auth_number`*: string; `member_number`*: string; `plan_code`*: string; `provider_name`*: string; `service_name`*: string; `service_date`*: string (date); `urgency`*: `STANDARD` / `URGENT`; `status`*: [AuthorizationStatus](#authorizationstatus); `status_description`*: string; `valid_from`*: string (date) or null; `valid_to`*: string (date) or null; `created_at`*: string; `last_status_change_at`*: string; `version`*: integer.

#### BenefitItem

`benefit_category`*: string; `service_name`*: string; `in_network_cost_share`*: string or null; `out_of_network_cost_share`*: string or null; `prior_auth_required`*: boolean; `visit_limit`*: string or null; `limitations`*: string or null; `source`: [BenefitSource](#benefitsource) or null.

#### BenefitSource

`document_title`*: string; `document_version`*: string; `effective_date`*: string (date) or null; `page_start`*: integer or null; `chunk_id`*: string (uuid).

#### BenefitsResponse

`plan_code`*: string; `plan_name`*: string; `plan_year`*: integer; `effective_start`*: string (date); `effective_end`*: string (date) or null; `benefits`*: list of [BenefitItem](#benefititem); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### BillReading

`member_number`*: string or null; `service_date`*: string (date) or null; `service_name`*: string or null; `billed_amount`*: string or null; `prior_auth_number`*: string or null; `readable`*: boolean; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### BillReadingRequest

`document_id`*: string (uuid).

#### Body_transcribe_audio_api_v1_chat_transcriptions_post

`file`*: string; `language`: string or null.

#### Body_upload_document_api_v1_documents_post

`file`*: string; `declared_purpose`: `PA_REQUEST` / `SUPPORTING_DOCUMENT` / `OTHER` / `DENIAL_NOTICE` or null.

#### CancelAuthorizationRequest

`version`*: integer.

#### CancelClaimRequest

`version`*: integer.

#### CaseDetail

`case_id`*: string (uuid); `case_number`*: string; `category`*: `BENEFITS_QUESTION` / `CLAIM_INQUIRY` / `DOCUMENT_ISSUE` / `PA_READINESS_REVIEW` / `KNOWLEDGE_GAP` / `TECHNICAL_ISSUE` / `OTHER`; `status`*: `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED`; `escalation_reason`*: `NO_ADEQUATE_ANSWER` / `CONFLICTING_INFORMATION` / `USER_REQUESTED_HUMAN` / `DOCUMENT_REQUIRES_REVIEW` / `TOOL_FAILURE` / `APPROVAL_REQUIRED` / `OUT_OF_SCOPE` / `USER_INITIATED`; `summary`*: string; `related_session_id`*: string (uuid) or null; `related_claim_number`*: string or null; `resolution_note`*: string or null; `version`*: integer; `events`*: list of [CaseEvent](#caseevent); `created_at`*: string; `updated_at`*: string; `view`: `full` / `summary`; `created_by`: [Person](#person) or null; `assigned_to`: [Person](#person) or null; `related_checklist_id`: string (uuid) or null; `related_denial_id`: string (uuid) or null; `related_claim_status`: string or null; `documents`: list of [CaseDocument](#casedocument); `conversation_excerpt`: list of [ExcerptMessage](#excerptmessage); `allowed_actions`: list of string; `resolved_at`: string or null; `closed_at`: string or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### CaseDocument

`document_id`*: string (uuid); `original_filename`*: string.

#### CaseEvent

`event_type`*: string; `from_status`*: string or null; `to_status`*: string or null; `note`*: string or null; `is_internal`: boolean; `actor_display_name`*: string; `created_at`*: string.

#### CaseHandoff

`case_id`*: string (uuid); `case_number`*: string; `generated_at`*: string; `method`: `TEMPLATE_FROM_RECORDS`; `sections`*: list of [HandoffSection](#handoffsection); `disclaimer`: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### CaseLink

`case`*: [DenialCase](#denialcase); `already_open`*: boolean; `created_at`: string or null.

#### CasePage

`items`*: list of [CaseSummary](#casesummary); `next_cursor`: string or null.

#### CaseSummary

`case_id`*: string (uuid); `case_number`*: string; `category`*: `BENEFITS_QUESTION` / `CLAIM_INQUIRY` / `DOCUMENT_ISSUE` / `PA_READINESS_REVIEW` / `KNOWLEDGE_GAP` / `TECHNICAL_ISSUE` / `OTHER`; `status`*: `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED`; `escalation_reason`*: `NO_ADEQUATE_ANSWER` / `CONFLICTING_INFORMATION` / `USER_REQUESTED_HUMAN` / `DOCUMENT_REQUIRES_REVIEW` / `TOOL_FAILURE` / `APPROVAL_REQUIRED` / `OUT_OF_SCOPE` / `USER_INITIATED`; `summary_preview`*: string; `assigned_to`: [Person](#person) or null; `created_at`*: string; `updated_at`*: string.

#### CategoryEvidence

`category`*: `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `basis`*: `EXPLICIT` / `INFERRED`; `words`*: string; `confidence`*: number.

#### ChangePasswordRequest

`current_password`*: string; `new_password`*: string.

#### ChatRequest

`session_id`: string (uuid) or null; `client_message_id`*: string (uuid); `message`*: string; `language`: `en` / `te` / `hi` or null.

#### ChatResponse

`session_id`*: string (uuid); `message_id`*: string (uuid); `intent`*: string; `answer_type`*: `DOCUMENT_GROUNDED` / `TOOL_RESULT` / `CLARIFICATION` / `INSUFFICIENT_EVIDENCE` / `UNSUPPORTED_REQUEST` / `ERROR`; `evidence_status`*: `SUPPORTED` / `INSUFFICIENT` / `CONFLICTING` / `VERIFIED_RECORD` / `NOT_APPLICABLE`; `answer_text`*: string; `citations`*: list of [Citation](#citation); `tool_executions`: list of [ToolExecution](#toolexecution); `records`: list of [Record](#record); `proposed_actions`*: list of [ProposedAction](#proposedaction); `escalation`*: [Escalation](#escalation); `disclaimers`*: list of string; `latency_ms`*: integer; `created_at`*: string; `language`: `en` / `te` / `hi`; `workflow`: [Workflow](#workflow) or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ChecklistDetail

`checklist_id`*: string (uuid); `procedure_code`*: string; `readiness_status`*: `DOCUMENTATION_APPEARS_COMPLETE` / `DOCUMENTATION_INCOMPLETE` / `MANUAL_REVIEW_REQUIRED`; `review_state`*: `NOT_SUBMITTED` / `AWAITING_REVIEW` / `UNDER_REVIEW` / `REVIEW_COMPLETED`; `counts`*: [Counts](#counts); `created_at`*: string; `display_name`*: string; `requirement_set_version`*: string; `requirement_source_document`*: string or null; `rules_version`*: string; `documents`*: list of [ChecklistDocumentRef](#checklistdocumentref); `items`*: list of [ChecklistItem](#checklistitem); `warnings`*: list of string; `provider_note`*: string or null; `reviewer_summary`*: string; `escalation_offer`: [EscalationOffer](#escalationoffer) or null; `consistency_findings`: list of [ConsistencyFinding](#consistencyfinding); `disclaimer`: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ChecklistDocumentRef

`document_id`*: string (uuid); `original_filename`*: string; `job_id`*: string (uuid); `detected_document_type`*: string or null.

#### ChecklistItem

`requirement_code`*: string; `description`*: string; `rule_type`*: string; `is_mandatory`*: boolean; `item_status`*: `SATISFIED` / `MISSING` / `UNREADABLE` / `NEEDS_MANUAL_REVIEW`; `explanation`*: string; `evidence`*: list of [ItemEvidence](#itemevidence); `requirement_source`*: [RequirementSource](#requirementsource) or null; `next_step`: string or null; `links`: list of [EvidenceLink](#evidencelink); `review`: [ItemReview](#itemreview) or null.

#### ChecklistPage

`items`*: list of [ChecklistSummary](#checklistsummary); `next_cursor`: string or null.

#### ChecklistSummary

`checklist_id`*: string (uuid); `procedure_code`*: string; `readiness_status`*: `DOCUMENTATION_APPEARS_COMPLETE` / `DOCUMENTATION_INCOMPLETE` / `MANUAL_REVIEW_REQUIRED`; `review_state`*: `NOT_SUBMITTED` / `AWAITING_REVIEW` / `UNDER_REVIEW` / `REVIEW_COMPLETED`; `counts`*: [Counts](#counts); `created_at`*: string.

#### Citation

`marker`*: string; `chunk_id`*: string (uuid) or null; `document_id`*: string (uuid); `document_title`*: string; `document_type`*: string; `document_version`*: string; `effective_date`*: string (date) or null; `section_heading`*: string or null; `page_start`*: integer or null; `page_end`*: integer or null; `excerpt`*: string.

#### CitedDocument

`document_id`*: string (uuid); `title`*: string; `version`*: string; `document_type`*: string; `effective_date`*: string (date) or null; `expiration_date`*: string (date) or null; `policy_identifier`*: string or null; `is_latest_version`*: boolean; `sections`*: list of [PlanDocumentSection](#plandocumentsection); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### CitedSource

`marker`*: string; `title`*: string; `version`*: string; `section_heading`*: string or null; `page`*: integer or null; `excerpt`*: string.

#### ClaimAmounts

`billed`*: string or null; `allowed`*: string or null; `plan_paid`*: string or null; `member_responsibility`*: string or null.

#### ClaimChange

`field`*: `service_date` / `service_name` / `care_provider_name` / `billed_amount` / `prior_auth_number`; `before`*: string or null; `after`*: string or null.

#### ClaimCheck

`label`*: string; `passed`*: boolean; `detail`*: string.

#### ClaimDecisionRequest

`version`*: integer; `action`*: `START` / `REQUEST_INFORMATION` / `PAY` / `DENY`; `reason_code`: `PI-01` / `PI-02` / `PI-03` or `DN-01` / `DN-02` / `DN-03` / `DN-04` / `DN-05` or null; `message`: string or null; `allowed_amount`: number or string or null; `member_responsibility`: number or string or null.

#### ClaimDetail

`claim_number`*: string; `plan_code`*: string; `provider_name`*: string or null; `filed_by`*: `PROVIDER` / `MEMBER`; `service_date`*: string (date); `submission_date`*: string (date); `status`*: [ClaimStatus](#claimstatus); `status_reason_code`*: string or null; `last_status_change_at`*: string; `member_number`*: string; `status_description`*: string or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ClaimEventOut

`event_type`*: string; `to_status`*: [ClaimStatus](#claimstatus); `actor`*: `PROVIDER` / `MEMBER` / `INSURER`; `note`*: string or null; `changes`*: list of [ClaimChange](#claimchange); `created_at`*: string.

#### ClaimHistory

`claim_number`*: string; `status`*: [ClaimStatus](#claimstatus); `filed_by`*: `PROVIDER` / `MEMBER`; `version`*: integer; `service_name`*: string or null; `prior_auth_number`*: string or null; `documents`*: list of [AttachedDocument](#attacheddocument); `allowed_actions`*: list of `PROVIDE_INFORMATION` / `CORRECT` / `CANCEL`; `amounts`*: [ClaimAmounts](#claimamounts); `events`*: list of [ClaimEventOut](#claimeventout); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ClaimPage

`items`*: list of [ClaimSummary](#claimsummary); `next_cursor`*: string or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ClaimStatus

`RECEIVED` / `UNDER_PROCESSING` / `PENDING_INFORMATION` / `PROCESSED_PAID` / `PROCESSED_DENIED` / `CANCELLED`.

#### ClaimSummary

`claim_number`*: string; `plan_code`*: string; `provider_name`*: string or null; `filed_by`*: `PROVIDER` / `MEMBER`; `service_date`*: string (date); `submission_date`*: string (date); `status`*: [ClaimStatus](#claimstatus); `status_reason_code`*: string or null; `last_status_change_at`*: string.

#### ClassificationOut

`primary_category`*: `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `secondary_categories`*: list of `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `classification_status`*: `CLASSIFIED` / `NEEDS_MANUAL_REVIEW`; `reasons`*: list of [ReasonOut](#reasonout); `method`: `RULES`.

#### ConfirmTwoStepRequest

`code`*: string.

#### Conflict

`type`*: `DOCUMENT_STATES_THE_OPPOSITE` / `POLICY_VERSIONS_OVERLAP` / `REASON_CODE_MEANING_DIFFERS` / `NAMED_POLICY_VERSION_DIFFERS` / `CLAIM_STATUS_DIFFERS` / `SERVICE_DATE_DIFFERS` / `REASON_CODE_DIFFERS` / `COVERAGE_RECORD_DIFFERS` / `NOTICE_VALUES_CONFLICT`; `reason_id`: string or null; `detail`*: string; `evidence_ids`: list of string.

#### ConsideredPassage

`title`*: string; `version`*: string; `document_type`*: string; `lifecycle_status`*: string; `effective_date`*: string or null; `section_heading`*: string or null; `page`*: integer or null; `similarity`*: number; `keyword_rank`*: number; `outcome`*: `CITED` / `USED` / `SUPERSEDED_VERSION` / `BELOW_THRESHOLD` / `NOT_NEEDED` / `OVER_CONTEXT_LIMIT`; `cited_as`*: string or null; `outcome_text`*: string.

#### ConsistencyFinding

`kind`*: `VALUES_DIFFER` / `DATE_ORDER` / `PROCEDURE_MISMATCH`; `field_name`*: string; `statements`*: list of [ConsistencyStatement](#consistencystatement); `detail`*: string.

#### ConsistencyStatement

`value`*: string; `document_id`*: string (uuid); `filename`*: string; `page`*: integer or null.

#### CorrectClaimRequest

`version`*: integer; `service_date`*: string (date); `service_name`*: string; `care_provider_name`: string or null; `billed_amount`*: number or string; `prior_auth_number`: string or null; `reason`*: string; `document_ids`: list of string (uuid).

#### Correction

`value`*: string; `corrected_at`*: string; `corrected_by`*: string.

#### Counts

`SATISFIED`*: integer; `MISSING`*: integer; `UNREADABLE`*: integer; `NEEDS_MANUAL_REVIEW`*: integer.

#### CreateCaseRequest

`category`*: `BENEFITS_QUESTION` / `CLAIM_INQUIRY` / `DOCUMENT_ISSUE` / `PA_READINESS_REVIEW` / `KNOWLEDGE_GAP` / `TECHNICAL_ISSUE` / `OTHER`; `summary`*: string; `escalation_reason`: `NO_ADEQUATE_ANSWER` / `CONFLICTING_INFORMATION` / `USER_REQUESTED_HUMAN` / `DOCUMENT_REQUIRES_REVIEW` / `TOOL_FAILURE` / `APPROVAL_REQUIRED` / `OUT_OF_SCOPE` / `USER_INITIATED`; `related_session_id`: string (uuid) or null; `related_claim_number`: string or null; `related_checklist_id`: string (uuid) or null; `document_ids`: list of string (uuid).

#### CreateDenialRequest

`document_id`*: string (uuid); `denial_type`: `MEDICAL_CLAIM` / `PRIOR_AUTHORIZATION` / `MEDICATION` / `TREATMENT_PROCEDURE` / `SERVICE_BENEFIT` / `NOT_SURE`.

#### CreateUserRequest

`email`*: string; `display_name`*: string; `role`*: `MEMBER` / `PROVIDER` / `SUPPORT_AGENT` / `CLAIMS_PROCESSOR`; `password`*: string; `plan_code`: string or null; `organization_id`: string (uuid) or null.

#### DenialCase

`case_id`*: string (uuid); `case_number`*: string; `status`*: string.

#### DenialClassification

`status`*: `DETECTED` / `NEEDS_CONFIRMATION` / `NOT_DENIAL`; `notice_type`*: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` / `OTHER_INSURANCE_DOCUMENT` / `UNKNOWN_DOCUMENT_TYPE`; `confidence`*: number; `evidence`*: list of string; `confirmed_notice_type`: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` / `OTHER_INSURANCE_DOCUMENT` / `UNKNOWN_DOCUMENT_TYPE` or null.

#### DenialDetail

`denial_id`*: string (uuid); `document_id`*: string (uuid); `original_filename`*: string; `chosen_type`*: `MEDICAL_CLAIM` / `PRIOR_AUTHORIZATION` / `MEDICATION` / `TREATMENT_PROCEDURE` / `SERVICE_BENEFIT` / `NOT_SURE`; `notice_type`*: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` / `OTHER_INSURANCE_DOCUMENT` / `UNKNOWN_DOCUMENT_TYPE` or null; `status`*: `UPLOADED` / `PROCESSING` / `FAILED` / `UNREADABLE` / `NOT_A_DENIAL_NOTICE` / `AWAITING_CONFIRMATION` / `MORE_INFORMATION_REQUIRED` / `NEEDS_MANUAL_REVIEW` / `DETAILS_CONFIRMED` / `SUPPORT_REQUESTED`; `stage`*: `EXTRACTING_TEXT` / `OCR` / `CLASSIFYING` / `EXTRACTING_FIELDS` / `VALIDATING_FIELDS` / `COMPLETED` or null; `reference_number`*: string or null; `notice_date`*: string or null; `support_case`*: [DenialCase](#denialcase) or null; `explanation_state`: [ExplanationState](#explanationstate) or null; `created_at`*: string; `updated_at`*: string; `last_activity_at`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`; `error_detail`: string or null; `classification`: [DenialClassification](#denialclassification) or null; `confirmed_at`: string or null; `fields`: list of [DenialField](#denialfield); `statements`: [Statements](#statements); `warnings`: list of `MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT` / `PAGES_NOT_FULLY_READ` / `TYPE_DIFFERS_FROM_SELECTION`; `unreadable_pages`: list of integer; `related_documents`: list of [RelatedDocument](#relateddocument); `processing_history`: list of [ProcessingRun](#processingrun); `can_edit`: boolean.

#### DenialExplanation

`explanation_id`*: string (uuid); `denial_id`*: string (uuid); `denial_document_id`*: string (uuid); `package_id`*: string (uuid); `language`*: `en` / `te` / `hi`; `status`*: `READY` / `LIMITED` / `NEEDS_REVIEW`; `evidence_status`*: `SUFFICIENT_EVIDENCE` / `PARTIAL_EVIDENCE` / `INSUFFICIENT_EVIDENCE` / `CONFLICTING_EVIDENCE` / `OUTDATED_EVIDENCE` / `POLICY_NOT_FOUND` / `NEEDS_MANUAL_REVIEW`; `generation_method`*: `FIXED_TEXT` / `LANGUAGE_MODEL_REWORDED` / `FIXED_TEXT_MODEL_UNAVAILABLE`; `validation`*: [ValidationOut](#validationout); `human_review`*: `NOT_NEEDED` / `RECOMMENDED` / `REQUESTED`; `summary`*: list of [ExplanationSentence](#explanationsentence); `sections`*: list of [ExplanationSection](#explanationsection); `sources`*: list of [ExplanationSource](#explanationsource); `escalation`*: [EscalationInfo](#escalationinfo); `suggested_questions`*: list of string; `is_current`*: boolean; `records_withheld`: boolean; `created_at`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DenialField

`field_name`*: string; `group`*: `MEMBER_AND_CLAIM` / `DENIAL` / `POLICY` / `REVIEW`; `required`*: boolean; `status`*: `SATISFIED` / `MISSING` / `UNREADABLE` / `NEEDS_MANUAL_REVIEW`; `issue`: `ABSENT` / `UNREADABLE` / `CONFLICTING_VALUES` / `INVALID_FORMAT` / `LOW_CONFIDENCE` or null; `message`: string or null; `extracted_value`: string or null; `normalized_value`: string or null; `confidence`: number or null; `source`: [Source](#source) or null; `conflicting_values`: list of [SourcedValue](#sourcedvalue); `correction`: [Correction](#correction) or null.

#### DenialPage

`items`*: list of [DenialSummary](#denialsummary); `next_cursor`: string or null.

#### DenialQuote

`quote`*: string; `code`: string or null; `status`*: `SATISFIED` / `MISSING` / `UNREADABLE` / `NEEDS_MANUAL_REVIEW`; `issue`: `ABSENT` / `UNREADABLE` / `CONFLICTING_VALUES` / `INVALID_FORMAT` / `LOW_CONFIDENCE` or null; `confidence`: number or null; `source`*: [Source](#source).

#### DenialReview

`denial_id`*: string (uuid); `case`*: [DenialCase](#denialcase) or null; `case_version`: integer or null; `can_review`: boolean; `triggers`: list of `REASON_UNCLEAR` / `EXTRACTION_UNRELIABLE` / `FIELDS_CONFLICT` / `POLICY_NOT_FOUND` / `POLICY_CONFLICT` / `EVIDENCE_OUTDATED` / `CUSTOMER_DISPUTES` / `VALIDATION_FAILED` / `TRANSLATION_UNCERTAIN` / `PERSON_REQUESTED` / `DECISION_REQUESTED`; `open_points`: list of [OpenPoint](#openpoint); `findings`: list of [Finding](#finding); `information_requests`: list of [InformationRequest](#informationrequest); `explanations`: list of [HumanExplanation](#humanexplanation); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DenialSummary

`denial_id`*: string (uuid); `document_id`*: string (uuid); `original_filename`*: string; `chosen_type`*: `MEDICAL_CLAIM` / `PRIOR_AUTHORIZATION` / `MEDICATION` / `TREATMENT_PROCEDURE` / `SERVICE_BENEFIT` / `NOT_SURE`; `notice_type`*: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` / `OTHER_INSURANCE_DOCUMENT` / `UNKNOWN_DOCUMENT_TYPE` or null; `status`*: `UPLOADED` / `PROCESSING` / `FAILED` / `UNREADABLE` / `NOT_A_DENIAL_NOTICE` / `AWAITING_CONFIRMATION` / `MORE_INFORMATION_REQUIRED` / `NEEDS_MANUAL_REVIEW` / `DETAILS_CONFIRMED` / `SUPPORT_REQUESTED`; `stage`*: `EXTRACTING_TEXT` / `OCR` / `CLASSIFYING` / `EXTRACTING_FIELDS` / `VALIDATING_FIELDS` / `COMPLETED` or null; `reference_number`*: string or null; `notice_date`*: string or null; `support_case`*: [DenialCase](#denialcase) or null; `explanation_state`: [ExplanationState](#explanationstate) or null; `created_at`*: string; `updated_at`*: string; `last_activity_at`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DetailsRequest

`job_id`*: string (uuid); `corrections`: list of [FieldCorrection](#fieldcorrection); `confirm`: boolean; `notice_type`: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` or null.

#### DocumentDetail

`document_id`*: string (uuid); `original_filename`*: string; `mime_type`*: string; `size_bytes`*: integer; `page_count`*: integer; `declared_purpose`*: `PA_REQUEST` / `SUPPORTING_DOCUMENT` / `OTHER` / `DENIAL_NOTICE` or null; `created_at`*: string; `expires_at`*: string; `latest_job`*: [JobDetail](#jobdetail) or null; `scan_status`: `CLEAN` / `NOT_SCANNED` / `QUARANTINED`; `scan_engine`: string or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DocumentField

`field_id`*: string (uuid); `field_name`*: string; `raw_value`*: string or null; `normalized_value`*: string or null; `validation_status`*: `VALID` / `ABSENT` / `ILLEGIBLE` / `INVALID_FORMAT` / `INCONSISTENT` / `LOW_CONFIDENCE`; `validation_message`*: string or null; `source_page`*: integer or null; `extraction_method`*: `TEXT_LAYER` / `OCR` or null; `confidence`*: number or null; `engine`: `LABEL_RULE` / `PATTERN_RULE` / `LLM_GROUNDED` / `LABEL_MEANING` / `VALUE_SHAPE` or null; `span_start`: integer or null; `span_end`: integer or null; `field_confidence`: number or null.

#### DocumentFinding

`document_id`*: string (uuid); `original_filename`*: string; `detected_document_type`*: string or null; `field_name`*: string or null; `found`*: boolean; `validation_status`*: string or null; `value`*: string or null; `page`*: integer or null; `note`*: string.

#### DocumentPage

`items`*: list of [DocumentSummary](#documentsummary); `next_cursor`: string or null.

#### DocumentSummary

`document_id`*: string (uuid); `original_filename`*: string; `mime_type`*: string; `size_bytes`*: integer; `page_count`*: integer; `declared_purpose`*: `PA_REQUEST` / `SUPPORTING_DOCUMENT` / `OTHER` / `DENIAL_NOTICE` or null; `created_at`*: string; `expires_at`*: string; `latest_job`*: [JobSummary](#jobsummary) or null; `scan_status`: `CLEAN` / `NOT_SCANNED` / `QUARANTINED`; `scan_engine`: string or null; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DocumentText

`document_id`*: string (uuid); `pages`*: list of [DocumentTextPage](#documenttextpage); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### DocumentTextPage

`page_number`*: integer; `text`*: string; `readable`*: boolean; `handwritten`*: boolean; `unclear_words`*: list of string.

#### DocumentVersionInfo

`document_id`*: string (uuid); `version`*: string; `effective_date`*: string (date) or null; `lifecycle_status`*: string.

#### DownloadLink

`document_id`*: string (uuid); `url`*: string; `expires_at`*: string; `expires_in_seconds`*: integer.

#### EligibilityRequest

`member_number`*: string; `service_date`*: string (date).

#### EligibilityResult

`member_number`*: string; `service_date`*: string (date); `covered`*: boolean; `reason`*: string or null; `plan_code`*: string; `plan_name`*: string; `services`*: list of [EligibleService](#eligibleservice); `authorizations`*: list of [ValidAuthorization](#validauthorization); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### EligibleService

`service_name`*: string; `benefit_category`*: string; `prior_auth_required`*: boolean; `in_network_cost_share`*: string or null.

#### ErrorDetail

`field`: string or null; `issue`*: string; `allowed`: list of any or null.

#### ErrorInfo

`code`*: string; `message`*: string; `details`: list of [ErrorDetail](#errordetail); `request_id`*: string or null.

#### ErrorResponse

`error`*: [ErrorInfo](#errorinfo).

#### Escalation

`offered`*: boolean; `reason`*: string or null.

#### EscalationInfo

`recommended`*: boolean; `reasons`*: list of `REASON_MISSING` / `REASON_UNCLEAR` / `EVIDENCE_CONFLICTS` / `DOCUMENT_UNREADABLE` / `POLICY_NOT_IDENTIFIED` / `POLICY_OUT_OF_DATE` / `POLICY_VERSION_UNCERTAIN` / `MEMBER_OR_PLAN_DIFFERS` / `DEADLINE_UNCERTAIN` / `SEARCH_INCOMPLETE` / `EVIDENCE_NEEDS_REVIEW` / `VALIDATION_FAILED` / `CUSTOMER_DISPUTES_REASON` / `DECISION_REQUESTED` / `PROFESSIONAL_ADVICE` / `PERSON_REQUESTED`; `denial_document_id`*: string (uuid); `evidence_status`*: `SUFFICIENT_EVIDENCE` / `PARTIAL_EVIDENCE` / `INSUFFICIENT_EVIDENCE` / `CONFLICTING_EVIDENCE` / `OUTDATED_EVIDENCE` / `POLICY_NOT_FOUND` / `NEEDS_MANUAL_REVIEW`; `missing_information`*: list of string; `source_ids`*: list of string; `support_category`*: string; `support_case`: [DenialCase](#denialcase) or null.

#### EscalationOffer

`category`*: string; `escalation_reason`*: string; `summary`*: string; `related_checklist_id`*: string (uuid); `document_ids`*: list of string (uuid).

#### EscalationRequest

`note`: string or null; `reason`: `REASON_UNCLEAR` / `POLICY_NOT_IDENTIFIED` / `EVIDENCE_CONFLICTS` / `DOCUMENT_UNREADABLE` / `CUSTOMER_DISPUTES_REASON` / `DECISION_REQUESTED` / `PROFESSIONAL_ADVICE` / `PERSON_REQUESTED`; `include_conversation`: boolean.

#### EscalationResult

`case`*: [DenialCase](#denialcase); `already_open`*: boolean; `conversation_shared`*: boolean; `escalation`*: [EscalationInfo](#escalationinfo).

#### EvidenceItem

`evidence_id`*: string; `kind`*: `DENIAL_NOTICE` / `POLICY` / `BENEFIT` / `AUTHORIZATION_REQUIREMENT` / `REASON_CODE_GUIDE` / `CLAIM_RECORD` / `COVERAGE_RECORD`; `relation`*: `STATED_IN_NOTICE` / `STATES_MATCHING_RULE` / `CONTRADICTS` / `RELATED` / `RECORD`; `reason_ids`*: list of string; `text`*: string; `matching_statement`: string or null; `source_document_id`*: string (uuid) or null; `source_title`*: string; `document_type`: string or null; `policy_identifier`: string or null; `plan_code`: string or null; `version`: string or null; `effective_date`: string (date) or null; `expiration_date`: string (date) or null; `section`: string or null; `page_number`: integer or null; `traceability`*: `PAGE` / `SECTION_ONLY` / `RECORD`; `applicability_status`: `APPLICABLE` / `EXPIRED` / `REPLACED` / `NOT_YET_EFFECTIVE` / `OVERLAPPING_VERSIONS` / `EFFECTIVE_DATE_MISSING` / `RELEVANT_DATE_UNKNOWN` or null; `retrieval`: [RetrievalInfo](#retrievalinfo) or null.

#### EvidenceLink

`document_id`*: string (uuid); `original_filename`*: string; `role`*: `SUPPORTS` / `CONFLICTS` / `UNREADABLE` / `NOT_MATCHING` / `DOCUMENT` / `UNCLASSIFIED`; `page`*: integer or null; `field_name`*: string or null; `quote`*: string or null; `span_start`*: integer or null; `span_end`*: integer or null; `basis`*: string or null; `field_review`: [FieldReviewNote](#fieldreviewnote) or null.

#### EvidencePackage

`package_id`*: string (uuid); `denial_id`*: string (uuid); `denial_document_id`*: string (uuid); `analysis_job_id`*: string (uuid); `created_at`*: string; `is_current`*: boolean; `details_confirmed`*: boolean; `classification`*: [ClassificationOut](#classificationout); `applicability`*: [ApplicabilityOut](#applicabilityout); `evidence_assessment`*: [AssessmentOut](#assessmentout); `evidence`*: list of [EvidenceItem](#evidenceitem); `requires_human_review`*: boolean; `review_reasons`*: list of string; `limitations`*: list of string; `retrieval_mode`*: `HYBRID` / `KEYWORD_ONLY`; `records_withheld`: boolean; `workflow`*: list of [app__schemas__denial_evidence__WorkflowStep](#app__schemas__denial_evidence__workflowstep); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### ExcerptMessage

`sender`*: string; `content`*: string; `created_at`*: string.

#### ExplanationRequest

`language`: `en` / `te` / `hi`; `regenerate`: boolean.

#### ExplanationSection

`key`*: `happened` / `why` / `means` / `missing` / `next` / `important`; `title`*: string; `sentences`*: list of [ExplanationSentence](#explanationsentence).

#### ExplanationSentence

`sentence_id`*: string; `text`*: string; `basis`*: `NOTICE` / `POLICY` / `RECORD` / `INFERRED` / `UNAVAILABLE` / `NEEDS_VERIFICATION` / `GUIDANCE`; `source_ids`*: list of string; `original_text`: string or null; `wording`: `FIXED` / `LANGUAGE_MODEL`.

#### ExplanationSource

`source_id`*: string; `kind`*: string; `title`*: string; `document_id`*: string (uuid) or null; `document_type`*: string or null; `page_number`*: integer or null; `section`*: string or null; `version`*: string or null; `policy_identifier`*: string or null; `applicability_status`*: string or null; `traceability`*: `PAGE` / `SECTION_ONLY` / `RECORD`; `supporting_text`*: string; `opens_in`*: `UPLOADED_DOCUMENT` / `PLAN_DOCUMENT` or null.

#### ExplanationState

`status`*: `READY` / `LIMITED` / `NEEDS_REVIEW`; `language`*: `en` / `te` / `hi`; `languages`*: list of `en` / `te` / `hi`; `human_review`*: `NOT_NEEDED` / `RECOMMENDED`; `created_at`*: string.

#### FeedbackRequest

`rating`*: `HELPFUL` / `NOT_HELPFUL`; `comment`: string or null.

#### FeedbackResponse

`message_id`*: string (uuid); `rating`*: `HELPFUL` / `NOT_HELPFUL`; `updated_at`*: string.

#### FieldCorrection

`field_name`*: string; `value`*: string.

#### FieldReviewNote

`decision`*: `CONFIRMED` / `CORRECTED` / `REJECTED`; `reviewer_value`*: string or null.

#### FieldReviewRequest

`case_version`*: integer; `job_id`*: string (uuid); `field_name`*: string; `kind`*: `FIELD_CONFIRMED` / `FIELD_CORRECTED` / `FIELD_NOT_IN_NOTICE`; `value`: string or null; `reason`: string or null; `source_page`: integer or null; `source_quote`: string or null.

#### FileAppealRequest

`claim_number`*: string; `reason`*: string; `document_ids`: list of string (uuid).

#### Finding

`entry_id`*: string (uuid); `field_name`*: string; `kind`*: `FIELD_CONFIRMED` / `FIELD_CORRECTED` / `FIELD_NOT_IN_NOTICE`; `original_value`*: string or null; `reviewed_value`*: string or null; `reason`*: string or null; `source_page`*: integer or null; `source_quote`*: string or null; `evidence_check`*: `FOUND_ON_PAGE` / `NOT_MACHINE_READABLE` or null; `reviewed_by`*: string; `reviewed_at`*: string; `is_current`*: boolean.

#### HTTPValidationError

`detail`: list of [ValidationError](#validationerror).

#### HandoffSection

`key`*: `request` / `assistant` / `claims` / `readiness` / `documents` / `history` / `check`; `heading`*: string; `statements`*: list of [HandoffStatement](#handoffstatement).

#### HandoffSource

`kind`*: `CASE` / `CASE_EVENT` / `MESSAGE` / `CITATION` / `TOOL` / `CLAIM` / `CHECKLIST` / `CHECKLIST_ITEM` / `DOCUMENT`; `ref`*: string; `label`*: string; `at`: string or null; `page`: integer or null; `quote`: string or null.

#### HandoffStatement

`text`*: string; `sources`*: list of [HandoffSource](#handoffsource).

#### HealthChecks

`api`*: `ok`; `database`*: `ok` / `unavailable`.

#### HealthResponse

`status`*: `ok` / `degraded`; `checks`*: [HealthChecks](#healthchecks); `time`*: string.

#### HistoryMessage

`message_id`*: string (uuid); `sender`*: `USER` / `ASSISTANT`; `content`*: string; `intent`*: string or null; `answer_type`*: `DOCUMENT_GROUNDED` / `TOOL_RESULT` / `CLARIFICATION` / `INSUFFICIENT_EVIDENCE` / `UNSUPPORTED_REQUEST` / `ERROR` or null; `evidence_status`*: `SUPPORTED` / `INSUFFICIENT` / `CONFLICTING` / `VERIFIED_RECORD` / `NOT_APPLICABLE` or null; `citations`*: list of [Citation](#citation); `tool_executions`: list of [ToolExecution](#toolexecution); `records`: list of [Record](#record); `proposed_actions`*: list of [ProposedAction](#proposedaction); `disclaimers`*: list of string; `workflow`: [Workflow](#workflow) or null; `created_at`*: string.

#### HumanExplanation

`entry_id`*: string (uuid); `language`*: `en` / `te` / `hi`; `text`*: string; `value_check`*: `VALUES_IN_SOURCES` / `VALUES_CONFIRMED_BY_REVIEWER`; `written_by`*: string; `written_at`*: string; `is_current`*: boolean.

#### HumanExplanationRequest

`case_version`*: integer; `job_id`*: string (uuid); `language`: `en` / `te` / `hi`; `text`*: string; `values_confirmed`: boolean.

#### InformationRequest

`entry_id`*: string (uuid); `items`*: list of [RequestedItem](#requesteditem); `note`*: string or null; `requested_by`*: string; `requested_at`*: string.

#### InformationRequestBody

`case_version`*: integer; `items`*: list of [RequestedItem](#requesteditem); `note`: string or null.

#### Interpretation

`intent`*: string; `route`*: string; `handled_by`*: list of string; `confidence`*: number; `confidence_level`*: `HIGH` / `MEDIUM` / `LOW`; `signals`*: list of string; `topics`*: list of string.

#### ItemEvidence

`field_id`*: string (uuid); `document_id`*: string (uuid); `field_name`*: string; `validation_status`*: string; `normalized_value`*: string or null; `source_page`*: integer or null.

#### ItemExplanation

`checklist_id`*: string (uuid); `requirement_code`*: string; `description`*: string; `is_mandatory`*: boolean; `rule_type`*: string; `rule_text`*: string; `item_status`*: string; `decision_text`*: string; `status_conditions`*: object; `findings`*: list of [DocumentFinding](#documentfinding); `links`*: list of [EvidenceLink](#evidencelink); `requirement_source`*: [RequirementSource](#requirementsource) or null; `next_step`*: string or null; `review`*: [ItemReview](#itemreview) or null; `rules_version`*: string; `created_at`*: string; `limits`*: list of string.

#### ItemReview

`decision`*: `EVIDENCE_CONFIRMED` / `EVIDENCE_INSUFFICIENT` / `MORE_INFORMATION_NEEDED`; `note`*: string or null; `reviewed_at`*: string.

#### ItemReviewRequest

`decision`*: `EVIDENCE_CONFIRMED` / `EVIDENCE_INSUFFICIENT` / `MORE_INFORMATION_NEEDED`; `note`: string or null.

#### JobDetail

`job_id`*: string (uuid); `status`*: `QUEUED` / `RUNNING` / `COMPLETED` / `COMPLETED_WITH_WARNINGS` / `FAILED`; `stage`: `EXTRACTING_TEXT` / `OCR` / `CLASSIFYING` / `EXTRACTING_FIELDS` / `VALIDATING_FIELDS` / `COMPLETED` or null; `detected_document_type`*: string or null; `classification_confidence`: number or null; `quality_status`: `GOOD` / `NEEDS_ATTENTION` / `POOR` or null; `open_review_items`: integer; `pages_text_layer`*: integer; `pages_ocr`*: integer; `ocr_mean_confidence`*: number or null; `warning_count`*: integer; `error_code`*: string or null; `error_detail`*: string or null; `created_at`*: string; `started_at`*: string or null; `completed_at`*: string or null; `extraction_schema_version`*: string or null; `pipeline_version`*: string or null; `warnings`*: list of string; `pages`*: list of [PageDetail](#pagedetail); `fields`*: list of [DocumentField](#documentfield); `classification_signals`: list of string; `quality_checks`: list of [QualityCheck](#qualitycheck); `review_items`: list of [ReviewItem](#reviewitem).

#### JobSummary

`job_id`*: string (uuid); `status`*: `QUEUED` / `RUNNING` / `COMPLETED` / `COMPLETED_WITH_WARNINGS` / `FAILED`; `stage`: `EXTRACTING_TEXT` / `OCR` / `CLASSIFYING` / `EXTRACTING_FIELDS` / `VALIDATING_FIELDS` / `COMPLETED` or null; `detected_document_type`*: string or null; `classification_confidence`: number or null; `quality_status`: `GOOD` / `NEEDS_ATTENTION` / `POOR` or null; `open_review_items`: integer; `pages_text_layer`*: integer; `pages_ocr`*: integer; `ocr_mean_confidence`*: number or null; `warning_count`*: integer; `error_code`*: string or null; `error_detail`*: string or null; `created_at`*: string; `started_at`*: string or null; `completed_at`*: string or null.

#### KnowledgeSearchHit

`document_id`*: string (uuid); `title`*: string; `version`*: string; `document_type`*: string; `effective_date`*: string (date) or null; `in_effect`*: boolean; `superseded`*: boolean; `plan_name`*: string or null; `section_heading`*: string or null; `page`*: integer or null; `excerpt`*: string; `relevance`*: number; `weak_match`*: boolean.

#### KnowledgeSearchResponse

`query`*: string; `search_wording_changes`*: list of string; `as_of`*: string (date); `document_type`*: string or null; `hits`*: list of [KnowledgeSearchHit](#knowledgesearchhit); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### LoginRequest

`email`*: string; `password`*: string; `code`: string or null.

#### LoginResponse

`access_token`*: string; `token_type`: `bearer`; `expires_in`*: integer; `user`*: [UserSummary](#usersummary).

#### ManagedUser

`id`*: string (uuid); `email`*: string; `display_name`*: string; `role`*: string; `account_status`*: string; `organization_name`*: string or null; `member_number`*: string or null; `plan_name`*: string or null; `created_at`*: string; `last_login_at`*: string or null; `setup_pending`*: boolean; `two_step_enabled`*: boolean; `open_case_count`*: integer.

#### MarkReadRequest

`notification_ids`: list of string (uuid); `all`: boolean.

#### MeResponse

`id`*: string (uuid); `display_name`*: string; `email`*: string; `role`*: string; `organization`*: [OrganizationRef](#organizationref) or null; `member`*: [MemberRef](#memberref) or null; `permissions`*: list of string; `setup_pending`*: boolean; `two_step_enabled`*: boolean; `recovery_codes_left`*: integer.

#### MemberAuthorization

`auth_number`*: string; `provider_name`*: string; `service_name`*: string; `service_date`*: string (date); `status`*: [AuthorizationStatus](#authorizationstatus); `status_description`*: string; `valid_from`*: string (date) or null; `valid_to`*: string (date) or null; `last_status_change_at`*: string; `events`*: list of [AuthorizationEventOut](#authorizationeventout).

#### MemberAuthorizations

`items`*: list of [MemberAuthorization](#memberauthorization); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### MemberClaimRequest

`service_date`*: string (date); `service_name`*: string; `care_provider_name`*: string; `billed_amount`*: number or string; `prior_auth_number`: string or null; `document_ids`: list of string (uuid).

#### MemberRef

`member_number`*: string; `plan_code`*: string.

#### MyAppeals

`items`*: list of [AppealDetail](#appealdetail); `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### NoticeAnswer

`message_id`*: string (uuid); `question`*: string; `topic`*: string; `answer_type`*: `DOCUMENT_GROUNDED` / `CLARIFICATION` / `INSUFFICIENT_EVIDENCE` / `UNSUPPORTED_REQUEST`; `language`*: `en` / `te` / `hi`; `sentences`*: list of [ExplanationSentence](#explanationsentence); `sources`*: list of [ExplanationSource](#explanationsource); `generation_method`*: `FIXED_TEXT` / `LANGUAGE_MODEL_REWORDED` / `FIXED_TEXT_MODEL_UNAVAILABLE`; `escalation_reason`*: `REASON_UNCLEAR` / `POLICY_NOT_IDENTIFIED` / `EVIDENCE_CONFLICTS` / `DOCUMENT_UNREADABLE` / `CUSTOMER_DISPUTES_REASON` / `DECISION_REQUESTED` / `PROFESSIONAL_ADVICE` / `PERSON_REQUESTED` or null; `suggested_questions`*: list of string; `created_at`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### NoticeConversation

`items`*: list of [NoticeAnswer](#noticeanswer).

#### NotificationList

`items`*: list of [NotificationOut](#notificationout); `unread_count`*: integer.

#### NotificationOut

`notification_id`*: string (uuid); `kind`*: `CLAIM` / `AUTHORIZATION` / `APPEAL` / `CASE` / `ACCOUNT`; `title`*: string; `link`*: string; `read`*: boolean; `created_at`*: string.

#### OpenPoint

`field`*: string; `issue`*: `NEEDS_REVIEW` / `MISSING`.

#### OrganizationOption

`id`*: string (uuid); `name`*: string; `role`*: `MEMBER` / `PROVIDER` / `SUPPORT_AGENT` / `CLAIMS_PROCESSOR`.

#### OrganizationRef

`id`*: string (uuid); `name`*: string.

#### PageDetail

`page_number`*: integer; `method`*: `TEXT_LAYER` / `OCR` or null; `status`*: `OK` / `EMPTY` / `PARTIAL` / `LOW_QUALITY` / `UNREADABLE`; `char_count`*: integer; `ocr_confidence`*: number or null; `warning`*: string or null.

#### PasswordHelpRequest

`email`*: string.

#### PasswordOnly

`password`*: string.

#### Person

`id`: string (uuid) or null; `display_name`*: string; `role`: string or null.

#### PlanDocumentDetail

`document_id`*: string (uuid); `title`*: string; `version`*: string; `document_type`*: string; `effective_date`*: string (date) or null; `plan_name`*: string or null; `is_my_plan`*: boolean; `sections`*: list of [PlanDocumentSection](#plandocumentsection); `retrieved_at`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### PlanDocumentSection

`heading`*: string or null; `page`*: integer or null; `text`*: string; `chunk_ids`*: list of string (uuid).

#### PlanDocumentSummary

`document_id`*: string (uuid); `title`*: string; `version`*: string; `document_type`*: string; `effective_date`*: string (date) or null; `plan_name`*: string or null; `is_my_plan`*: boolean.

#### PlanOption

`plan_code`*: string; `plan_name`*: string.

#### PolicyDocument

`document_id`*: string (uuid); `document_key`*: string; `title`*: string; `version`*: string; `document_type`*: string; `plan_code`*: string or null; `policy_identifier`*: string or null; `effective_date`*: string (date) or null; `expiration_date`*: string (date) or null; `lifecycle_status`*: string; `ingestion_status`*: string; `ingestion_error_code`*: string or null; `audience`*: list of string; `source_filename`*: string; `page_count`*: integer or null; `chunk_count`*: integer; `embedding_model`*: string or null; `chunking_config`*: string or null; `ingested_at`*: string or null.

#### ProcessingRun

`job_id`*: string (uuid); `status`*: `QUEUED` / `RUNNING` / `COMPLETED` / `COMPLETED_WITH_WARNINGS` / `FAILED`; `stage`*: `EXTRACTING_TEXT` / `OCR` / `CLASSIFYING` / `EXTRACTING_FIELDS` / `VALIDATING_FIELDS` / `COMPLETED` or null; `error_code`*: string or null; `error_detail`*: string or null; `pages_text_layer`*: integer; `pages_ocr`*: integer; `created_at`*: string; `completed_at`*: string or null.

#### ProposedAction

`action_type`*: `CREATE_SUPPORT_CASE` / `UPLOAD_DOCUMENT` / `START_READINESS_CHECK` / `VIEW_CLAIM` / `VIEW_CASE`; `label`*: string; `requires_confirmation`*: boolean; `available`*: boolean; `prefill`: object.

#### ProvideInformationRequest

`version`*: integer; `message`*: string; `document_ids`: list of string (uuid).

#### QualityCheck

`code`*: string; `status`*: `PASS` / `WARN` / `FAIL`; `detail`*: string.

#### QuestionRequest

`message`*: string; `client_message_id`*: string (uuid); `language`: `en` / `te` / `hi`.

#### ReadinessChecks

`database`*: `ok` / `unavailable`; `schema_version`*: `ok` / `behind` / `unknown`; `document_storage`*: `ok` / `unavailable`.

#### ReadinessRequest

`procedure_code`*: string; `document_ids`*: list of string (uuid); `provider_note`: string or null.

#### ReadinessResponse

`status`*: `ok` / `not_ready`; `checks`*: [ReadinessChecks](#readinesschecks); `time`*: string.

#### ReadinessReviewQueue

`items`*: list of [app__schemas__readiness__ReviewQueueItem](#app__schemas__readiness__reviewqueueitem).

#### ReasonAssessmentOut

`reason_id`*: string; `category`*: `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `status`*: `SUFFICIENT_EVIDENCE` / `PARTIAL_EVIDENCE` / `INSUFFICIENT_EVIDENCE` / `CONFLICTING_EVIDENCE` / `OUTDATED_EVIDENCE` / `POLICY_NOT_FOUND` / `NEEDS_MANUAL_REVIEW`; `evidence_ids`*: list of string; `missing_information`*: list of string.

#### ReasonOut

`reason_id`*: string; `original_reason`*: string; `code`*: string or null; `code_meaning`: string or null; `entered_by_owner`: boolean; `primary_category`*: `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `secondary_categories`*: list of `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR`; `classification_status`*: `CLASSIFIED` / `NEEDS_MANUAL_REVIEW`; `category_evidence`*: list of [CategoryEvidence](#categoryevidence); `notes`*: list of string; `source`*: [Source](#source) or null.

#### Record

`kind`*: `claims` / `plan_benefits` / `requirements` / `support_case_proposal` / `document_sources` / `suggestions` / `translations`; `data`*: object.

#### RecordUsed

`kind`*: `CLAIM` / `PLAN_BENEFITS` / `REQUIREMENTS` / `UPLOADED_DOCUMENT`; `label`*: string; `detail`*: string or null.

#### ReindexRequest

`document_key`: string or null.

#### ReindexResult

`inserted`*: list of string; `updated`*: list of string; `skipped`*: list of string; `failed`*: object; `superseded`*: list of string; `retired`*: list of string; `chunks_written`*: integer.

#### RelatedDocument

`document_id`*: string (uuid); `filename`*: string; `fully_readable`*: boolean; `compared_field_count`*: integer; `added_at`*: string.

#### RelatedDocumentRequest

`document_id`*: string (uuid).

#### ReprocessRequest

`treat_as_denial`: boolean.

#### RequestedItem

`kind`*: `DOCUMENT` / `INFORMATION`; `description`*: string.

#### RequirementImpactOut

`requirement_code`*: string; `procedure_code`*: string; `description`*: string; `status`*: `NEW_IN_VERSION` / `IN_CHANGED_SECTION` / `UNCHANGED` / `NOT_FOUND_IN_NEW_VERSION`; `section`*: string or null.

#### RequirementItem

`requirement_code`*: string; `description`*: string; `is_mandatory`*: boolean; `rule_type`*: string; `source`*: [RequirementSource](#requirementsource) or null.

#### RequirementSetResponse

`procedure_code`*: string; `display_name`*: string; `version`*: string; `source_document_title`*: string; `source_document_version`*: string; `evidence_status`*: `SUPPORTED` / `PARTIALLY_SUPPORTED`; `requirements`*: list of [RequirementItem](#requirementitem); `disclaimer`: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### RequirementSetSummary

`procedure_code`*: string; `display_name`*: string; `version`*: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### RequirementSource

`document_id`*: string (uuid); `document_title`*: string; `document_version`*: string; `effective_date`*: string (date) or null; `section_heading`*: string or null; `page_start`*: integer or null; `chunk_id`*: string (uuid); `excerpt`*: string.

#### RetrievalInfo

`method`*: `DENSE` / `KEYWORD` / `EXACT` / `HYBRID`; `score`*: number; `dense_rank`*: integer or null; `keyword_rank`*: integer or null; `exact_rank`*: integer or null; `exact_terms`*: list of string; `similarity`*: number or null.

#### ReviewDecisionRequest

`decision`*: `CONFIRMED` / `CORRECTED` / `REJECTED`; `reviewer_value`: string or null; `note`: string or null.

#### ReviewItem

`item_id`*: string (uuid); `document_id`*: string (uuid); `item_type`*: `FIELD` / `DOCUMENT_TYPE` / `QUALITY`; `field_name`*: string; `reason`*: string; `ai_value`*: string or null; `ai_confidence`*: number or null; `source_page`*: integer or null; `status`*: `OPEN` / `RESOLVED`; `decision`*: `CONFIRMED` / `CORRECTED` / `REJECTED` or null; `reviewer_value`*: string or null; `reviewer_note`*: string or null; `reviewed_at`*: string or null; `created_at`*: string.

#### ReviewQueueRow

`case_id`*: string (uuid); `case_number`*: string; `case_status`*: `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED`; `denial_id`*: string (uuid); `member_reference`*: string or null; `notice_type`*: `CLAIM_DENIAL_NOTICE` / `PRIOR_AUTHORIZATION_DENIAL` / `MEDICATION_DENIAL` / `SERVICE_DENIAL` / `OTHER_INSURANCE_DOCUMENT` / `UNKNOWN_DOCUMENT_TYPE` or null; `reason_category`*: `DOCUMENTATION` / `AUTHORIZATION` / `ELIGIBILITY` / `COVERAGE_OR_BENEFIT` / `SUBMISSION` / `DUPLICATE` / `CODING_OR_PROCESSING` / `POLICY_SPECIFIC` / `OTHER` / `UNCLEAR` or null; `original_reason`*: string or null; `appeal_deadline`*: string or null; `content_withheld`*: boolean; `extraction_status`*: `NOT_READ` / `IN_PROGRESS` / `FAILED` / `PARTLY_READ` / `CONFLICTING_VALUES` / `DETAILS_MISSING` / `COMPLETE`; `evidence_status`*: `SUFFICIENT_EVIDENCE` / `PARTIAL_EVIDENCE` / `INSUFFICIENT_EVIDENCE` / `CONFLICTING_EVIDENCE` / `OUTDATED_EVIDENCE` / `POLICY_NOT_FOUND` / `NEEDS_MANUAL_REVIEW` or null; `explanation_status`*: `READY` / `LIMITED` / `NEEDS_REVIEW` or null; `triggers`*: list of `REASON_UNCLEAR` / `EXTRACTION_UNRELIABLE` / `FIELDS_CONFLICT` / `POLICY_NOT_FOUND` / `POLICY_CONFLICT` / `EVIDENCE_OUTDATED` / `CUSTOMER_DISPUTES` / `VALIDATION_FAILED` / `TRANSLATION_UNCERTAIN` / `PERSON_REQUESTED` / `DECISION_REQUESTED`; `assigned_to`*: string or null; `created_at`*: string; `updated_at`*: string.

#### SearchExplanation

`question_searched`*: string; `wording_changes`*: list of string; `min_relevance`*: number; `top_k`*: integer; `best_similarity`*: number; `decision`*: string; `decision_text`*: string; `candidates_found`*: integer; `passages`*: list of [ConsideredPassage](#consideredpassage).

#### SectionChangeOut

`heading`*: string; `status`*: `ADDED` / `REMOVED` / `CHANGED` / `UNCHANGED`; `changes`*: list of [StatementChangeOut](#statementchangeout).

#### SessionDetail

`session_id`*: string (uuid); `title`*: string; `messages`*: list of [HistoryMessage](#historymessage).

#### SessionPage

`items`*: list of [SessionSummary](#sessionsummary); `next_cursor`: string or null.

#### SessionSummary

`session_id`*: string (uuid); `title`*: string; `last_message_at`*: string; `created_at`*: string.

#### SimilarCase

`case_number`*: string; `category`*: `BENEFITS_QUESTION` / `CLAIM_INQUIRY` / `DOCUMENT_ISSUE` / `PA_READINESS_REVIEW` / `KNOWLEDGE_GAP` / `TECHNICAL_ISSUE` / `OTHER`; `status`*: `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED`; `summary_preview`*: string; `score`*: number; `reasons`*: list of string; `created_at`*: string.

#### SimilarCases

`case_number`*: string; `method`*: string; `items`*: list of [SimilarCase](#similarcase); `candidates_considered`*: integer; `note`: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### Source

`document_id`*: string (uuid); `filename`*: string; `page`: integer or null; `span_start`: integer or null; `span_end`: integer or null; `method`: `TEXT_LAYER` / `OCR` or null.

#### SourceCheck

`in_file`*: integer; `in_stored_text`*: integer; `from_records`*: integer; `not_found`*: integer.

#### SourcedValue

`value`*: string; `source`*: [Source](#source).

#### SpeechStatus

`available`*: boolean; `engine`*: string; `languages`*: list of `en` / `te` / `hi`; `max_seconds`*: integer; `max_audio_bytes`*: integer.

#### StaffClaim

`claim_number`*: string; `plan_code`*: string; `provider_name`*: string or null; `filed_by`*: `PROVIDER` / `MEMBER`; `service_date`*: string (date); `submission_date`*: string (date); `status`*: [ClaimStatus](#claimstatus); `status_reason_code`*: string or null; `last_status_change_at`*: string; `member_number`*: string; `service_name`*: string or null; `billed_amount`*: string or null; `version`*: integer.

#### StaffClaimDetail

`claim_number`*: string; `plan_code`*: string; `provider_name`*: string or null; `filed_by`*: `PROVIDER` / `MEMBER`; `service_date`*: string (date); `submission_date`*: string (date); `status`*: [ClaimStatus](#claimstatus); `status_reason_code`*: string or null; `last_status_change_at`*: string; `member_number`*: string; `service_name`*: string or null; `billed_amount`*: string or null; `version`*: integer; `status_description`*: string or null; `prior_auth_number`*: string or null; `amounts`*: [ClaimAmounts](#claimamounts); `events`*: list of [ClaimEventOut](#claimeventout); `checks`*: list of [ClaimCheck](#claimcheck); `documents`*: list of [AttachedDocument](#attacheddocument); `allowed_actions`*: list of `START` / `REQUEST_INFORMATION` / `PAY` / `DENY` or `PROVIDE_INFORMATION` / `CORRECT` / `CANCEL`; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### StaffClaimPage

`items`*: list of [StaffClaim](#staffclaim); `has_more`*: boolean; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### StatementChangeOut

`op`*: `REMOVED` / `ADDED` / `REWORDED`; `before`*: string or null; `after`*: string or null.

#### Statements

`reasons`: list of [DenialQuote](#denialquote); `unmatched_reason_codes`: list of [DenialQuote](#denialquote); `missing_documents`: list of [DenialQuote](#denialquote); `information_requests`: list of [DenialQuote](#denialquote); `appeal_instructions`: list of [DenialQuote](#denialquote); `contact`: list of [DenialQuote](#denialquote).

#### StopTwoStepRequest

`password`*: string; `code`*: string.

#### SubmitAuthorizationRequest

`member_number`*: string; `service_date`*: string (date); `service_name`*: string; `urgency`: `STANDARD` / `URGENT`; `justification`*: string; `document_ids`*: list of string (uuid).

#### SubmitClaimRequest

`member_number`*: string; `service_date`*: string (date); `service_name`*: string; `billed_amount`*: number or string; `prior_auth_number`: string or null; `document_ids`: list of string (uuid).

#### SupportRequest

`reason`: `REASON_UNCLEAR` / `POLICY_NOT_IDENTIFIED` / `EVIDENCE_CONFLICTS` / `DOCUMENT_UNREADABLE` / `CUSTOMER_DISPUTES_REASON` / `DECISION_REQUESTED` / `PROFESSIONAL_ADVICE` / `PERSON_REQUESTED`; `note`: string or null.

#### TemporaryPassword

`temporary_password`*: string; `expires_at`*: string.

#### ToolExecution

`tool_name`*: string; `result_status`*: string; `summary`*: string.

#### TranscriptionResponse

`text`*: string; `language`*: `en` / `te` / `hi`; `audio_ms`*: integer; `processing_ms`*: integer; `engine`*: string.

#### TranslateRequest

`language`*: `en` / `te` / `hi`.

#### TranslateResponse

`message_id`*: string (uuid); `language`*: `en` / `te` / `hi`; `text`*: string; `disclaimers`*: list of string; `complete`*: boolean.

#### TwoStepEnabled

`recovery_codes`*: list of string; `session`*: [LoginResponse](#loginresponse).

#### TwoStepSetup

`secret`*: string; `setup_uri`*: string; `qr_rows`*: list of string.

#### UpdateCaseRequest

`version`*: integer; `status`: `OPEN` / `ASSIGNED` / `IN_PROGRESS` / `AWAITING_USER` / `ESCALATED` / `RESOLVED` / `CLOSED` / `CANCELLED` or null; `note`: string or null; `internal`: boolean; `resolution_note`: string or null; `assign_to_me`: boolean; `release`: boolean; `assigned_to_user_id`: string (uuid) or null; `unassign`: boolean; `reason`: string or null.

#### UploadOptions

`accepted_types`*: list of [AcceptedType](#acceptedtype); `max_bytes`*: integer; `max_pdf_pages`*: integer; `max_image_megapixels`*: number; `retention_days`*: integer; `scans_readable`*: boolean.

#### UserAccessRequest

`action`*: `BLOCK` / `UNBLOCK` / `TURN_OFF_TWO_STEP`.

#### UserFormOptions

`plans`*: list of [PlanOption](#planoption); `organizations`*: list of [OrganizationOption](#organizationoption).

#### UserSummary

`id`*: string (uuid); `display_name`*: string; `role`*: string.

#### ValidAuthorization

`auth_number`*: string; `service_name`*: string.

#### ValidationError

`loc`*: list of string or integer; `msg`*: string; `type`*: string; `input`: any; `ctx`: object.

#### ValidationOut

`status`*: `PASSED` / `PASSED_WITH_REMOVALS` / `FAILED`; `sentences_checked`*: integer; `problems`*: list of string; `sources`*: [SourceCheck](#sourcecheck).

#### VersionComparison

`document_key`*: string; `title`*: string; `from_version`*: [DocumentVersionInfo](#documentversioninfo); `to_version`*: [DocumentVersionInfo](#documentversioninfo); `sections`*: list of [SectionChangeOut](#sectionchangeout); `requirements`*: list of [RequirementImpactOut](#requirementimpactout); `checklists_on_from_version`*: integer; `checklist_items_to_review`*: integer; `note`: string; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### VersionedDocument

`document_key`*: string; `title`*: string; `versions`*: list of [DocumentVersionInfo](#documentversioninfo).

#### WithdrawAppealRequest

`version`*: integer.

#### Workflow

`intent`*: string; `route`*: string; `confidence`*: number; `confidence_level`*: `HIGH` / `MEDIUM` / `LOW`; `signals`*: list of string; `topics`*: list of string; `steps`*: list of [app__schemas__chat__WorkflowStep](#app__schemas__chat__workflowstep); `evidence_status`*: string; `evidence_sources`*: integer; `retrieval_score`*: number or null; `missing_information`*: list of string; `next_steps`*: list of string; `escalation_recommended`*: boolean; `escalation_reason`*: string or null; `duration_ms`*: integer; `plan`: [WorkflowPlan](#workflowplan) or null.

#### WorkflowPlan

`name`*: `claim_follow_up` / `authorization_readiness`; `label`*: string; `planned_steps`*: integer; `max_steps`*: integer; `stopped_early`*: boolean; `stop_reason`*: string or null.

#### WorkflowTool

`tool_name`*: string; `result_status`*: string; `latency_ms`*: integer.

#### app__schemas__chat__WorkflowStep

`step`*: integer; `specialist`*: string; `action`*: string; `status`*: `COMPLETED` / `NO_RESULT` / `NEEDS_INPUT` / `REFUSED` / `FAILED` / `SKIPPED`; `tools`: list of [WorkflowTool](#workflowtool); `evidence`: integer; `duration_ms`: integer.

#### app__schemas__denial_evidence__WorkflowStep

`step`*: `CLASSIFY_REASONS` / `IDENTIFY_PLAN_AND_DATE` / `CHECK_RECORDS` / `RETRIEVE_AND_RANK` / `ASSESS`; `result`*: string.

#### app__schemas__denial_review__ReviewQueue

`items`*: list of [ReviewQueueRow](#reviewqueuerow); `total`*: integer; `data_environment`: `SYNTHETIC_PROTOTYPE`.

#### app__schemas__document__ReviewQueue

`items`*: list of [app__schemas__document__ReviewQueueItem](#app__schemas__document__reviewqueueitem); `open_count`*: integer.

#### app__schemas__document__ReviewQueueItem

`item_id`*: string (uuid); `document_id`*: string (uuid); `item_type`*: `FIELD` / `DOCUMENT_TYPE` / `QUALITY`; `field_name`*: string; `reason`*: string; `ai_value`*: string or null; `ai_confidence`*: number or null; `source_page`*: integer or null; `status`*: `OPEN` / `RESOLVED`; `decision`*: `CONFIRMED` / `CORRECTED` / `REJECTED` or null; `reviewer_value`*: string or null; `reviewer_note`*: string or null; `reviewed_at`*: string or null; `created_at`*: string; `filename`*: string; `detected_document_type`*: string or null; `case_numbers`*: list of string.

#### app__schemas__readiness__ReviewQueueItem

`checklist_id`*: string (uuid); `procedure_code`*: string; `case_numbers`*: list of string; `requirement_code`*: string; `description`*: string; `item_status`*: `SATISFIED` / `MISSING` / `UNREADABLE` / `NEEDS_MANUAL_REVIEW`; `next_step`*: string or null; `contradiction_count`*: integer; `created_at`*: string.

### Permissions per role

| Permission | Member | Provider | Agent | Claims processor | Admin |
|---|---|---|---|---|---|
| `chat:use` | yes | yes | yes |  | yes |
| `knowledge:read` | yes | yes | yes |  | yes |
| `claims:read:own` | yes |  |  |  |  |
| `claims:read:case_linked` |  |  | yes |  |  |
| `claims:submit` |  | yes |  |  |  |
| `claims:submit:own` | yes |  |  |  |  |
| `claims:process` |  |  |  | yes |  |
| `authorizations:request` |  | yes |  |  |  |
| `authorizations:decide` |  |  |  | yes |  |
| `authorizations:read:own` | yes |  |  |  |  |
| `appeals:file` | yes | yes |  |  |  |
| `appeals:decide` |  |  |  | yes |  |
| `benefits:read:own` | yes |  |  |  |  |
| `benefits:read:any` |  | yes | yes | yes | yes |
| `requirements:read` | yes | yes | yes |  | yes |
| `documents:upload` | yes | yes |  |  |  |
| `documents:read:own` | yes | yes |  |  |  |
| `documents:read:case_linked` |  |  | yes |  |  |
| `documents:review:case_linked` |  |  | yes |  |  |
| `documents:read:attached` |  |  |  | yes |  |
| `readiness:create` |  | yes |  |  |  |
| `readiness:read:own` |  | yes |  |  |  |
| `readiness:read:case_linked` |  |  | yes |  |  |
| `readiness:review:case_linked` |  |  | yes |  |  |
| `cases:create` | yes | yes |  |  |  |
| `cases:read:own` | yes | yes |  |  |  |
| `cases:update:own` | yes | yes |  |  |  |
| `cases:read:queue` |  |  | yes |  |  |
| `cases:read:assigned` |  |  | yes |  |  |
| `cases:update:assigned` |  |  | yes |  |  |
| `cases:assign:self` |  |  | yes |  |  |
| `cases:read:metadata_all` |  |  |  |  | yes |
| `cases:assign:any` |  |  |  |  | yes |
| `metrics:read` |  |  |  |  | yes |
| `knowledge_gaps:read` |  |  |  |  | yes |
| `policy_changes:read` |  | yes | yes |  | yes |
| `audit:read` |  |  |  |  | yes |
| `feedback:create` | yes | yes | yes |  | yes |
| `config:manage` |  |  |  |  | yes |
| `users:manage` |  |  |  |  | yes |

<!-- generated: end -->
