# Database design

PostgreSQL 18, reached through SQLAlchemy 2. The schema is created only by Alembic: 16 migrations, `0001` to `0016`, in one line. The API never changes the schema itself.

The diagrams and table lists in section 4 are **generated from the SQLAlchemy models** (`python -m scripts.build_reference_docs`, checked by a test).
`alembic check` in CI makes sure that models and migrations agree.

Related: [architecture](architecture.md), [AI and RAG](ai-and-rag.md), [security](security-and-privacy.md).

## 1. The main relationships

```mermaid
erDiagram
  organizations |o--o{ users : employs
  users |o--o| members : "signs in as"
  plans ||--o{ members : covers
  members ||--o{ claims : has
  users ||--o{ uploaded_documents : owns
  uploaded_documents ||--o{ document_processing_jobs : "is read by"
  document_processing_jobs ||--o{ extracted_fields : finds
  uploaded_documents ||--o| denial_notices : "is treated as"
  denial_notices ||--o{ denial_evidence_packages : "is supported by"
  denial_evidence_packages ||--o{ denial_explanations : "is explained from"
  denial_notices ||--o| conversation_sessions : "is discussed in"
  denial_notices |o--o{ support_cases : "is sent to"
  support_cases ||--o{ denial_review_entries : "is reviewed in"
  knowledge_documents ||--o{ document_chunks : "is split into"
  conversation_messages ||--o{ message_citations : cites
  document_chunks |o--o{ message_citations : "is cited by"
```

## 2. Ownership and access

- **Every private record leads to one account.** Documents and notices have `owner_user_id`, conversations `user_id`, cases `created_by_user_id`. The services filter by it on every request.
- **Role.** `users.role` is one of `MEMBER`, `PROVIDER`, `SUPPORT_AGENT`, `ADMIN`. Permissions per role are in the code, not in a table ([list](api-reference.md#permissions-per-role)).
- **Members.** An account can be linked to one member record. That record gives the plan, and the plan limits which documents a search may see.
- **Support agents** reach a document or notice only through a support case assigned to them, and only while that case is open.
- **Providers and members aren't linked.** No table says which provider treats which member. Providers therefore see only their own uploads.

## 3. Rules the database itself enforces

| Rule | How |
|---|---|
| The audit log can't be changed, deleted from or emptied | Triggers `trg_audit_logs_append_only` and `trg_audit_logs_no_truncate` |
| Each audit entry contains the hash of the one before | Trigger `trg_audit_logs_chain`, checked with `scripts/verify_audit_chain.py` |
| What a reviewer entered can't be changed | Trigger `trg_denial_review_entries_no_update` |
| One notice per uploaded document; one conversation per notice | Unique constraints |
| One open support case per notice | Partial unique index `uq_support_cases_open_denial` |
| One current version per plan document | Partial unique index `uq_knowledge_documents_active_key` |
| Statuses and types have only known values; positions, confidences and dates are plausible | Check constraints |
| A corrected value never overwrites the value that was read | Separate columns or tables (`denial_corrections`, `denial_review_entries`, `document_review_items`) |

**Vectors.** `document_chunks.embedding` is a plain `REAL[]` with 384 numbers. There is no vector extension: similarity is worked out in Python over
the passages the user may read. This is enough for this small collection and would have to change for a large one. The full-text column `content_tsv` has a GIN index.

**Deleting.** Deleting a notice or document also deletes its readings, evidence, explanations, conversation and review entries (`cascade`). Records needed as proof use `restrict`.
Uploaded documents, conversations and ended tokens have an expiry date; `python -m scripts.cleanup_expired` removes them. It has to be scheduled by whoever runs IHSA.

## 4. Tables

In the lists, `?` marks a column that may be empty, and brackets after a foreign key say what happens when the other row is deleted.

<!-- generated: start -->

48 tables.

### People and organisations

```mermaid
erDiagram
  organizations |o--o{ users : organization_id
  users |o--o{ members : user_id
  plans ||--o{ members : plan_id
  users ||--o{ revoked_tokens : user_id
  organizations {
    uuid id PK
  }
  users {
    uuid organization_id FK
    uuid id PK
  }
  members {
    uuid user_id FK
    uuid plan_id FK
    uuid id PK
  }
  revoked_tokens {
    uuid jti PK
    uuid user_id FK
  }
```

#### organizations

Payer and provider organisations.

- **Columns:** `name`, `org_type`, `id`, `is_synthetic`, `created_at`
- **Primary key:** `id`
- **Unique:** `name`
- **Checks:** org_type_valid

#### users

Accounts, password hash, role and status.

- **Columns:** `email`, `display_name`, `password_hash`?, `role`, `organization_id`?, `account_status`, `failed_login_count`, `last_login_at`?, `token_version`, `password_changed_at`?, `must_change_password`, `temporary_password_expires_at`?, `two_step_salt`?, `two_step_enabled_at`?, `two_step_last_step`?, `recovery_code_hashes`, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `organization_id` → `organizations.id` (restrict)
- **Unique:** `email`
- **Indexes:** `ix_users_organization_id`, `ix_users_role`
- **Checks:** account_status_valid, email_lowercase, failed_login_count_non_negative, org_required_for_staff, role_valid, two_step_has_salt

#### members

Insured members: number, plan, coverage dates; at most one account each.

- **Columns:** `member_number`, `user_id`?, `plan_id`, `coverage_start`, `coverage_end`?, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `user_id` → `users.id` (restrict), `plan_id` → `plans.id` (restrict)
- **Unique:** `member_number`, `user_id`
- **Indexes:** `ix_members_plan_id`
- **Checks:** coverage_dates_ordered, member_number_format

#### revoked_tokens

Tokens ended by signing out.

- **Columns:** `jti`, `user_id`, `expires_at`
- **Primary key:** `jti`
- **Foreign keys:** `user_id` → `users.id` (cascade)
- **Indexes:** `ix_revoked_tokens_expires_at`

### Plans and claims

```mermaid
erDiagram
  knowledge_documents |o--o{ plans : source_document_id
  plans ||--o{ plan_benefits : plan_id
  members ||--o{ claims : member_id
  plans ||--o{ claims : plan_id
  organizations |o--o{ claims : provider_organization_id
  users |o--o{ claims : submitted_by_user_id
  claims ||--o{ claim_events : claim_id
  users ||--o{ claim_events : actor_user_id
  claims ||--o{ claim_documents : claim_id
  uploaded_documents ||--o{ claim_documents : uploaded_document_id
  users ||--o{ notifications : user_id
  claims ||--o{ claim_appeals : claim_id
  users ||--o{ claim_appeals : filed_by_user_id
  claim_appeals ||--o{ claim_appeal_events : appeal_id
  users ||--o{ claim_appeal_events : actor_user_id
  claim_appeals ||--o{ claim_appeal_documents : appeal_id
  uploaded_documents ||--o{ claim_appeal_documents : uploaded_document_id
  members ||--o{ prior_authorizations : member_id
  plans ||--o{ prior_authorizations : plan_id
  organizations ||--o{ prior_authorizations : provider_organization_id
  users ||--o{ prior_authorizations : requested_by_user_id
  prior_authorizations ||--o{ prior_authorization_events : authorization_id
  users ||--o{ prior_authorization_events : actor_user_id
  prior_authorizations ||--o{ prior_authorization_documents : authorization_id
  uploaded_documents ||--o{ prior_authorization_documents : uploaded_document_id
  plans {
    uuid source_document_id FK
    uuid id PK
  }
  plan_benefits {
    uuid plan_id FK
    uuid id PK
  }
  claims {
    uuid member_id FK
    uuid plan_id FK
    uuid provider_organization_id FK
    uuid submitted_by_user_id FK
    uuid id PK
  }
  claim_events {
    uuid claim_id FK
    uuid actor_user_id FK
    uuid id PK
  }
  claim_documents {
    uuid claim_id PK, FK
    uuid uploaded_document_id PK, FK
  }
  notifications {
    uuid user_id FK
    uuid id PK
  }
  claim_appeals {
    uuid claim_id FK
    uuid filed_by_user_id FK
    uuid id PK
  }
  claim_appeal_events {
    uuid appeal_id FK
    uuid actor_user_id FK
    uuid id PK
  }
  claim_appeal_documents {
    uuid appeal_id PK, FK
    uuid uploaded_document_id PK, FK
  }
  prior_authorizations {
    uuid member_id FK
    uuid plan_id FK
    uuid provider_organization_id FK
    uuid requested_by_user_id FK
    uuid id PK
  }
  prior_authorization_events {
    uuid authorization_id FK
    uuid actor_user_id FK
    uuid id PK
  }
  prior_authorization_documents {
    uuid authorization_id PK, FK
    uuid uploaded_document_id PK, FK
  }
```

#### plans

Fictional plans and their dates.

- **Columns:** `plan_code`, `plan_name`, `plan_year`, `effective_start`, `effective_end`?, `summary`?, `is_active`, `source_document_id`?, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `source_document_id` → `knowledge_documents.id` (set null)
- **Unique:** `plan_code`
- **Checks:** effective_dates_ordered, plan_code_format, plan_year_range

#### plan_benefits

Cost share, limits and authorization need per service.

- **Columns:** `plan_id`, `benefit_category`, `service_name`, `in_network_cost_share`?, `out_of_network_cost_share`?, `prior_auth_required`, `visit_limit`?, `limitations`?, `id`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `plan_id` → `plans.id` (cascade)
- **Unique:** `plan_id, benefit_category, service_name`
- **Indexes:** `ix_plan_benefits_plan_id`
- **Checks:** benefit_category_format

#### claims

Synthetic claims: service, amounts, status and version.

- **Columns:** `claim_number`, `member_id`, `plan_id`, `provider_organization_id`?, `service_date`, `submission_date`, `status`, `status_reason_code`?, `status_description`?, `billed_amount`?, `last_status_change_at`, `submitted_by_user_id`?, `filed_by`, `care_provider_name`?, `service_name`?, `prior_auth_number`?, `allowed_amount`?, `plan_paid_amount`?, `member_responsibility`?, `version`, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `member_id` → `members.id` (restrict), `plan_id` → `plans.id` (restrict), `provider_organization_id` → `organizations.id` (restrict), `submitted_by_user_id` → `users.id` (restrict)
- **Unique:** `claim_number`
- **Indexes:** `ix_claims_member_id_submission_date`, `ix_claims_plan_id`, `ix_claims_provider_organization_id`, `ix_claims_status`
- **Checks:** amounts_consistent, billed_amount_non_negative, claim_number_format, filed_by_valid, status_valid, submission_after_service

#### claim_events

Every step of a claim, with who took it. Can't be changed.

- **Columns:** `claim_id`, `event_type`, `from_status`?, `to_status`, `actor_user_id`, `reason_code`?, `note`?, `changes`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `claim_id` → `claims.id` (cascade), `actor_user_id` → `users.id` (restrict)
- **Indexes:** `ix_claim_events_claim_created`
- **Checks:** event_type_valid

#### claim_documents

Files attached to a claim; the insurer can open these.

- **Columns:** `claim_id`, `uploaded_document_id`, `linked_at`
- **Primary key:** `claim_id`, `uploaded_document_id`
- **Foreign keys:** `claim_id` → `claims.id` (cascade), `uploaded_document_id` → `uploaded_documents.id`

#### notifications

One line per person per change: a number and what happened. Deleted after 90 days.

- **Columns:** `user_id`, `kind`, `title`, `link`, `read_at`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `user_id` → `users.id` (cascade)
- **Indexes:** `ix_notifications_unread`, `ix_notifications_user_created`
- **Checks:** kind_valid, link_internal

#### claim_appeals

Appeals: who filed, why, status and version. One per claim unless withdrawn.

- **Columns:** `appeal_number`, `claim_id`, `filed_by`, `filed_by_user_id`, `reason`, `denial_description`?, `status`, `status_description`, `last_status_change_at`, `version`, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `claim_id` → `claims.id` (cascade), `filed_by_user_id` → `users.id` (restrict)
- **Unique:** `appeal_number`
- **Indexes:** `ix_claim_appeals_status`, `uq_claim_appeals_one_per_claim` (unique)
- **Checks:** appeal_number_format, filed_by_valid, status_valid

#### claim_appeal_events

Every step of an appeal, with who took it. Can't be changed.

- **Columns:** `appeal_id`, `event_type`, `from_status`?, `to_status`, `actor_user_id`, `note`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `appeal_id` → `claim_appeals.id` (cascade), `actor_user_id` → `users.id` (restrict)
- **Indexes:** `ix_claim_appeal_events_appeal_created`
- **Checks:** event_type_valid

#### claim_appeal_documents

Files attached to an appeal; the insurer can open these.

- **Columns:** `appeal_id`, `uploaded_document_id`, `linked_at`
- **Primary key:** `appeal_id`, `uploaded_document_id`
- **Foreign keys:** `appeal_id` → `claim_appeals.id` (cascade), `uploaded_document_id` → `uploaded_documents.id`

#### prior_authorizations

Requests: service, date, status, validity period and version.

- **Columns:** `auth_number`, `member_id`, `plan_id`, `provider_organization_id`, `requested_by_user_id`, `service_name`, `service_date`, `urgency`, `justification`, `status`, `status_reason_code`?, `status_description`, `valid_from`?, `valid_to`?, `last_status_change_at`, `version`, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `member_id` → `members.id` (restrict), `plan_id` → `plans.id` (restrict), `provider_organization_id` → `organizations.id` (restrict), `requested_by_user_id` → `users.id` (restrict)
- **Unique:** `auth_number`
- **Indexes:** `ix_prior_authorizations_member_id`, `ix_prior_authorizations_provider_organization_id`, `ix_prior_authorizations_status`
- **Checks:** approval_has_period, auth_number_format, period_ordered, status_valid, urgency_valid

#### prior_authorization_events

Every step of a request, with who took it. Can't be changed.

- **Columns:** `authorization_id`, `event_type`, `from_status`?, `to_status`, `actor_user_id`, `reason_code`?, `note`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `authorization_id` → `prior_authorizations.id` (cascade), `actor_user_id` → `users.id` (restrict)
- **Indexes:** `ix_prior_authorization_events_auth_created`
- **Checks:** event_type_valid

#### prior_authorization_documents

Files attached to a request; the insurer can open these.

- **Columns:** `authorization_id`, `uploaded_document_id`, `linked_at`
- **Primary key:** `authorization_id`, `uploaded_document_id`
- **Foreign keys:** `authorization_id` → `prior_authorizations.id` (cascade), `uploaded_document_id` → `uploaded_documents.id`

### Plan documents for retrieval

```mermaid
erDiagram
  plans |o--o{ knowledge_documents : plan_id
  knowledge_documents |o--o{ knowledge_documents : superseded_by_id
  knowledge_documents ||--o{ document_chunks : document_id
  knowledge_documents {
    uuid plan_id FK
    uuid superseded_by_id FK
    uuid id PK
  }
  document_chunks {
    uuid document_id FK
    uuid id PK
  }
```

#### knowledge_documents

One row per document version: audience, plan, dates, content hash, lifecycle. `collection` separates general documents from denial policies.

- **Columns:** `document_key`, `title`, `version`, `document_type`, `audience`, `plan_id`?, `effective_date`?, `expiration_date`?, `policy_identifier`?, `collection`, `source_filename`, `source_type`, `content_sha256`, `ingestion_status`, `ingestion_error_code`?, `lifecycle_status`, `superseded_by_id`?, `page_count`?, `chunk_count`, `embedding_model`?, `chunking_config`?, `ingested_at`?, `id`, `is_synthetic`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `plan_id` → `plans.id` (restrict), `superseded_by_id` → `knowledge_documents.id` (set null)
- **Unique:** `document_key, version`
- **Indexes:** `ix_knowledge_documents_audience`, `ix_knowledge_documents_lifecycle_status_ingestion_status`, `uq_knowledge_documents_active_key` (unique)
- **Checks:** audience_valid, collection_valid, document_type_valid, effective_period_ordered, ingestion_status_valid, lifecycle_status_valid

#### document_chunks

Passages with page and character position, embedding and full-text vector.

- **Columns:** `document_id`, `chunk_index`, `section_heading`?, `page_start`?, `page_end`?, `char_start`, `char_end`, `content`, `content_tsv`, `token_count`, `embedding`, `embedding_dim`, `embedding_model`, `created_at`, `id`
- **Primary key:** `id`
- **Foreign keys:** `document_id` → `knowledge_documents.id` (cascade)
- **Unique:** `document_id, chunk_index`
- **Indexes:** `ix_document_chunks_content_tsv`, `ix_document_chunks_document_id`
- **Checks:** char_range_valid, embedding_dim_matches

### Uploaded documents

```mermaid
erDiagram
  users ||--o{ uploaded_documents : owner_user_id
  uploaded_documents ||--o{ document_processing_jobs : uploaded_document_id
  users ||--o{ document_processing_jobs : requested_by_user_id
  document_processing_jobs ||--o{ extracted_fields : job_id
  document_processing_jobs ||--o{ document_review_items : job_id
  uploaded_documents ||--o{ document_review_items : uploaded_document_id
  users |o--o{ document_review_items : reviewed_by_user_id
  uploaded_documents {
    uuid owner_user_id FK
    uuid id PK
  }
  document_processing_jobs {
    uuid uploaded_document_id FK
    uuid requested_by_user_id FK
    uuid id PK
  }
  extracted_fields {
    uuid job_id FK
    uuid id PK
  }
  document_review_items {
    uuid job_id FK
    uuid uploaded_document_id FK
    uuid reviewed_by_user_id FK
    uuid id PK
  }
```

#### uploaded_documents

File metadata, owner, random storage key, scan result, expiry date. The file itself is in private storage.

- **Columns:** `owner_user_id`, `original_filename`, `storage_key`, `mime_type`, `size_bytes`, `page_count`, `content_sha256`, `declared_purpose`?, `expires_at`, `deleted_at`?, `scan_status`, `scan_engine`?, `scan_signature`?, `scanned_at`?, `id`, `is_synthetic`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `owner_user_id` → `users.id`
- **Unique:** `storage_key`
- **Indexes:** `ix_uploaded_documents_expires_at`, `ix_uploaded_documents_owner_created`
- **Checks:** mime_type_valid, page_count_positive, purpose_valid, quarantine_key, scan_status_valid, sha256_format, size_positive, storage_key_format

#### document_processing_jobs

Each reading of a document: status, page details, type, quality.

- **Columns:** `uploaded_document_id`, `requested_by_user_id`, `status`, `detected_document_type`?, `stage`?, `pages_text_layer`, `pages_ocr`, `ocr_mean_confidence`?, `extraction_schema_version`?, `pipeline_version`?, `warning_count`, `page_details`, `warnings`, `classification_confidence`?, `classification_signals`, `quality_status`?, `quality_checks`, `text_sha256`?, `error_code`?, `error_detail`?, `started_at`?, `completed_at`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `uploaded_document_id` → `uploaded_documents.id` (cascade), `requested_by_user_id` → `users.id`
- **Indexes:** `ix_document_processing_jobs_document_created`, `ix_document_processing_jobs_status`, `ix_document_processing_jobs_text_sha256`
- **Checks:** classification_confidence_range, document_type_valid, error_code_iff_failed, error_code_valid, ocr_confidence_range, quality_status_valid, stage_valid, status_valid, text_sha256_format

#### extracted_fields

Values read, with page, position, method and confidence.

- **Columns:** `job_id`, `field_name`, `raw_value`?, `normalized_value`?, `validation_status`, `validation_message`?, `source_page`?, `extraction_method`?, `confidence`?, `engine`?, `span_start`?, `span_end`?, `field_confidence`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `job_id` → `document_processing_jobs.id` (cascade)
- **Unique:** `job_id, field_name`
- **Checks:** absent_has_no_raw_value, confidence_range, engine_valid, field_confidence_range, method_valid, normalized_only_when_usable, raw_value_required, source_page_positive, span_valid, validation_status_valid

#### document_review_items

Values a person has to check, with the decision beside the value that was read.

- **Columns:** `job_id`, `uploaded_document_id`, `item_type`, `field_name`, `reason`, `ai_value`?, `ai_confidence`?, `source_page`?, `status`, `decision`?, `reviewer_value`?, `reviewer_note`?, `reviewed_by_user_id`?, `reviewed_at`?, `id`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `job_id` → `document_processing_jobs.id` (cascade), `uploaded_document_id` → `uploaded_documents.id` (cascade), `reviewed_by_user_id` → `users.id`
- **Unique:** `job_id, item_type, field_name`
- **Indexes:** `ix_document_review_items_document_status`
- **Checks:** ai_confidence_range, correction_has_value, decision_iff_resolved, decision_valid, item_type_valid, reviewer_iff_resolved, status_valid

### Denial notices

```mermaid
erDiagram
  users ||--o{ denial_notices : owner_user_id
  uploaded_documents ||--o{ denial_notices : uploaded_document_id
  document_processing_jobs |o--o{ denial_notices : confirmed_job_id
  document_processing_jobs ||--o{ denial_analyses : job_id
  document_processing_jobs ||--o{ denial_statements : job_id
  denial_notices ||--o{ denial_corrections : denial_id
  document_processing_jobs ||--o{ denial_corrections : job_id
  users ||--o{ denial_corrections : corrected_by_user_id
  denial_notices ||--o{ denial_related_documents : denial_id
  uploaded_documents ||--o{ denial_related_documents : uploaded_document_id
  denial_notices ||--o{ denial_evidence_packages : denial_id
  document_processing_jobs ||--o{ denial_evidence_packages : job_id
  users ||--o{ denial_evidence_packages : created_by_user_id
  denial_notices ||--o{ denial_explanations : denial_id
  denial_evidence_packages ||--o{ denial_explanations : package_id
  users ||--o{ denial_explanations : user_id
  denial_notices ||--o{ denial_review_entries : denial_id
  support_cases ||--o{ denial_review_entries : case_id
  document_processing_jobs ||--o{ denial_review_entries : job_id
  users ||--o{ denial_review_entries : reviewer_user_id
  denial_explanations |o--o{ denial_review_entries : explanation_id
  denial_notices {
    uuid owner_user_id FK
    uuid uploaded_document_id FK
    uuid confirmed_job_id FK
    uuid id PK
  }
  denial_analyses {
    uuid job_id PK, FK
  }
  denial_statements {
    uuid job_id FK
    uuid id PK
  }
  denial_corrections {
    uuid denial_id FK
    uuid job_id FK
    uuid corrected_by_user_id FK
    uuid id PK
  }
  denial_related_documents {
    uuid denial_id PK, FK
    uuid uploaded_document_id PK, FK
  }
  denial_evidence_packages {
    uuid denial_id FK
    uuid job_id FK
    uuid created_by_user_id FK
    uuid id PK
  }
  denial_explanations {
    uuid denial_id FK
    uuid package_id FK
    uuid user_id FK
    uuid id PK
  }
  denial_review_entries {
    uuid denial_id FK
    uuid case_id FK
    uuid job_id FK
    uuid reviewer_user_id FK
    uuid explanation_id FK
    uuid id PK
  }
```

#### denial_notices

A document its owner treats as a denial notice, and the confirmation.

- **Columns:** `owner_user_id`, `uploaded_document_id`, `chosen_type`, `owner_says_denial`, `confirmed_notice_type`?, `confirmed_at`?, `confirmed_job_id`?, `id`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `owner_user_id` → `users.id`, `uploaded_document_id` → `uploaded_documents.id` (cascade), `confirmed_job_id` → `document_processing_jobs.id` (cascade)
- **Unique:** `uploaded_document_id`
- **Indexes:** `ix_denial_notices_owner_updated`
- **Checks:** chosen_type_valid, confirmation_complete, confirmed_type_valid

#### denial_analyses

Whether a reading looks like a denial, and which kind.

- **Columns:** `job_id`, `status`, `notice_type`, `confidence`, `signals`, `created_at`
- **Primary key:** `job_id`
- **Foreign keys:** `job_id` → `document_processing_jobs.id` (cascade)
- **Checks:** confidence_range, notice_type_valid, status_valid

#### denial_statements

Quotes from the notice (reasons, conflicts and so on) with their place.

- **Columns:** `job_id`, `kind`, `display_order`, `quote`, `code`?, `field_name`?, `source_page`, `span_start`?, `span_end`?, `extraction_method`, `validation_status`, `confidence`?, `id`
- **Primary key:** `id`
- **Foreign keys:** `job_id` → `document_processing_jobs.id` (cascade)
- **Indexes:** `ix_denial_statements_job_kind`
- **Checks:** confidence_range, field_iff_conflict, kind_valid, method_valid, source_page_positive, span_valid, validation_status_valid

#### denial_corrections

Corrections by the owner beside the value read.

- **Columns:** `denial_id`, `job_id`, `field_name`, `extracted_value`?, `corrected_value`, `corrected_by_user_id`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `denial_id` → `denial_notices.id` (cascade), `job_id` → `document_processing_jobs.id` (cascade), `corrected_by_user_id` → `users.id`
- **Indexes:** `ix_denial_corrections_denial_job`

#### denial_related_documents

Other documents compared with the notice.

- **Columns:** `denial_id`, `uploaded_document_id`, `values`, `fully_readable`, `added_at`
- **Primary key:** `denial_id`, `uploaded_document_id`
- **Foreign keys:** `denial_id` → `denial_notices.id` (cascade), `uploaded_document_id` → `uploaded_documents.id` (cascade)

#### denial_evidence_packages

Reason categories, passages, ranking and assessment for one reading.

- **Columns:** `denial_id`, `job_id`, `assessment_status`, `requires_human_review`, `inputs_hash`, `package`, `created_by_user_id`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `denial_id` → `denial_notices.id` (cascade), `job_id` → `document_processing_jobs.id` (cascade), `created_by_user_id` → `users.id`
- **Indexes:** `ix_denial_evidence_packages_denial_created`
- **Checks:** assessment_status_valid

#### denial_explanations

Explanations per language with method, checks and sources.

- **Columns:** `denial_id`, `package_id`, `user_id`, `language`, `rules_version`, `generation_method`, `status`, `validation_status`, `human_review_status`, `evidence_refs`, `content`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `denial_id` → `denial_notices.id` (cascade), `package_id` → `denial_evidence_packages.id` (cascade), `user_id` → `users.id`
- **Indexes:** `ix_denial_explanations_denial_language`, `ix_denial_explanations_user_created`
- **Checks:** generation_method_valid, human_review_status_valid, language_valid, status_valid, validation_status_valid

#### denial_review_entries

What a support agent found, asked or wrote. Can't be changed.

- **Columns:** `denial_id`, `case_id`, `job_id`, `reviewer_user_id`, `kind`, `field_name`?, `original_value`?, `reviewed_value`?, `reason`?, `source_page`?, `source_quote`?, `evidence_check`?, `requested_items`, `language`?, `explanation_text`?, `explanation_id`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `denial_id` → `denial_notices.id` (cascade), `case_id` → `support_cases.id` (cascade), `job_id` → `document_processing_jobs.id` (cascade), `reviewer_user_id` → `users.id`, `explanation_id` → `denial_explanations.id` (cascade)
- **Indexes:** `ix_denial_review_entries_denial_created`
- **Checks:** correction_complete, evidence_check_valid, explanation_complete, field_iff_finding, kind_valid, language_valid

### Conversations

```mermaid
erDiagram
  users ||--o{ conversation_sessions : user_id
  denial_notices |o--o{ conversation_sessions : denial_id
  conversation_sessions ||--o{ conversation_messages : session_id
  conversation_messages |o--o{ conversation_messages : reply_to_id
  conversation_messages ||--o{ message_citations : message_id
  document_chunks |o--o{ message_citations : chunk_id
  knowledge_documents ||--o{ message_citations : document_id
  conversation_messages ||--o{ user_feedback : message_id
  users ||--o{ user_feedback : user_id
  conversation_messages |o--o{ tool_invocations : message_id
  users ||--o{ tool_invocations : user_id
  conversation_sessions {
    uuid user_id FK
    uuid denial_id FK
    uuid id PK
  }
  conversation_messages {
    uuid session_id FK
    uuid reply_to_id FK
    uuid id PK
  }
  message_citations {
    uuid message_id FK
    uuid chunk_id FK
    uuid document_id FK
    uuid id PK
  }
  user_feedback {
    uuid message_id FK
    uuid user_id FK
    uuid id PK
  }
  tool_invocations {
    uuid message_id FK
    uuid user_id FK
    uuid id PK
  }
```

#### conversation_sessions

One conversation of one user, optionally about one notice.

- **Columns:** `user_id`, `denial_id`?, `title`, `last_message_at`, `expires_at`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `user_id` → `users.id` (cascade), `denial_id` → `denial_notices.id` (cascade)
- **Indexes:** `ix_conversation_sessions_expires_at`, `ix_conversation_sessions_user_id_last_message_at`, `uq_conversation_sessions_denial` (unique)

#### conversation_messages

Questions and answers with evidence state.

- **Columns:** `session_id`, `sender`, `content`, `client_message_id`?, `reply_to_id`?, `intent`?, `answer_type`?, `evidence_status`?, `citation_check`?, `escalation_offered`, `escalation_reason`?, `proposed_actions`, `disclaimers`, `gap_topic`?, `tool_executions`, `records`, `latency_ms`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `session_id` → `conversation_sessions.id` (cascade), `reply_to_id` → `conversation_messages.id` (cascade)
- **Indexes:** `ix_conversation_messages_created_at_evidence_status`, `ix_conversation_messages_session_id_created_at`, `uq_conversation_messages_client_id` (unique)
- **Checks:** answer_type_valid, citation_check_valid, content_length, evidence_status_valid, sender_valid

#### message_citations

Passages an answer cites, with title and version at that time.

- **Columns:** `message_id`, `chunk_id`?, `document_id`, `marker`, `retrieval_rank`, `retrieval_score`, `document_title`, `document_version`, `document_type`, `effective_date`?, `section_heading`?, `page_start`?, `page_end`?, `excerpt`, `id`
- **Primary key:** `id`
- **Foreign keys:** `message_id` → `conversation_messages.id` (cascade), `chunk_id` → `document_chunks.id` (set null), `document_id` → `knowledge_documents.id` (restrict)
- **Unique:** `message_id, marker`

#### user_feedback

Helpful or not, one per message and user.

- **Columns:** `message_id`, `user_id`, `rating`, `comment`?, `updated_at`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `message_id` → `conversation_messages.id` (cascade), `user_id` → `users.id` (cascade)
- **Unique:** `message_id, user_id`
- **Checks:** rating_valid

#### tool_invocations

Which tool ran, with which safe arguments and result.

- **Columns:** `message_id`?, `user_id`, `tool_name`, `requested_by`, `arguments_redacted`, `result_status`, `latency_ms`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `message_id` → `conversation_messages.id` (set null), `user_id` → `users.id` (cascade)
- **Indexes:** `ix_tool_invocations_created_at_tool_name_result_status`
- **Checks:** result_status_valid

### Authorization readiness

```mermaid
erDiagram
  pa_requirement_sets ||--o{ pa_requirements : requirement_set_id
  users ||--o{ authorization_checklists : created_by_user_id
  organizations ||--o{ authorization_checklists : organization_id
  pa_requirement_sets ||--o{ authorization_checklists : requirement_set_id
  knowledge_documents |o--o{ authorization_checklists : requirement_source_document_id
  authorization_checklists ||--o{ authorization_checklist_items : checklist_id
  pa_requirements ||--o{ authorization_checklist_items : requirement_id
  authorization_checklists ||--o{ checklist_documents : checklist_id
  uploaded_documents ||--o{ checklist_documents : uploaded_document_id
  document_processing_jobs ||--o{ checklist_documents : job_id
  authorization_checklist_items ||--o{ checklist_evidence_links : checklist_item_id
  uploaded_documents ||--o{ checklist_evidence_links : uploaded_document_id
  extracted_fields |o--o{ checklist_evidence_links : field_id
  authorization_checklist_items ||--o{ checklist_item_reviews : checklist_item_id
  authorization_checklists ||--o{ checklist_item_reviews : checklist_id
  users ||--o{ checklist_item_reviews : reviewer_user_id
  pa_requirement_sets {
    uuid id PK
  }
  pa_requirements {
    uuid requirement_set_id FK
    uuid id PK
  }
  authorization_checklists {
    uuid created_by_user_id FK
    uuid organization_id FK
    uuid requirement_set_id FK
    uuid requirement_source_document_id FK
    uuid id PK
  }
  authorization_checklist_items {
    uuid checklist_id FK
    uuid requirement_id FK
    uuid id PK
  }
  checklist_documents {
    uuid checklist_id PK, FK
    uuid uploaded_document_id PK, FK
    uuid job_id FK
  }
  checklist_evidence_links {
    uuid checklist_item_id FK
    uuid uploaded_document_id FK
    uuid field_id FK
    uuid id PK
  }
  checklist_item_reviews {
    uuid checklist_item_id FK
    uuid checklist_id FK
    uuid reviewer_user_id FK
    uuid id PK
  }
```

#### pa_requirement_sets

Versioned requirement sets per fictional procedure.

- **Columns:** `procedure_code`, `display_name`, `aliases`, `version`, `source_document_key`, `is_active`, `id`, `is_synthetic`, `created_at`
- **Primary key:** `id`
- **Unique:** `procedure_code, version`
- **Indexes:** `uq_pa_requirement_sets_active_code` (unique)
- **Checks:** procedure_code_format

#### pa_requirements

The single requirements and their rule.

- **Columns:** `requirement_set_id`, `requirement_code`, `description`, `is_mandatory`, `rule_type`, `rule_params`, `source_phrase`, `display_order`, `id`
- **Primary key:** `id`
- **Foreign keys:** `requirement_set_id` → `pa_requirement_sets.id` (cascade)
- **Unique:** `requirement_set_id, requirement_code`
- **Checks:** rule_type_valid

#### authorization_checklists

One checklist run with its counts.

- **Columns:** `created_by_user_id`, `organization_id`, `requirement_set_id`, `requirement_source_document_id`?, `readiness_status`, `review_state`, `satisfied_count`, `missing_count`, `unreadable_count`, `manual_review_count`, `reviewer_summary`?, `provider_note`?, `disclaimer_version`, `warnings`, `rules_version`, `consistency_findings`, `id`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `created_by_user_id` → `users.id`, `organization_id` → `organizations.id`, `requirement_set_id` → `pa_requirement_sets.id`, `requirement_source_document_id` → `knowledge_documents.id`
- **Indexes:** `ix_authorization_checklists_creator_created`
- **Checks:** counts_non_negative, readiness_status_valid, review_state_valid

#### authorization_checklist_items

Result per requirement.

- **Columns:** `checklist_id`, `requirement_id`, `item_status`, `evidence_field_ids`, `explanation`, `next_step`?, `id`
- **Primary key:** `id`
- **Foreign keys:** `checklist_id` → `authorization_checklists.id` (cascade), `requirement_id` → `pa_requirements.id`
- **Unique:** `checklist_id, requirement_id`
- **Checks:** item_status_valid

#### checklist_documents

Documents used, with the reading used.

- **Columns:** `checklist_id`, `uploaded_document_id`, `job_id`
- **Primary key:** `checklist_id`, `uploaded_document_id`
- **Foreign keys:** `checklist_id` → `authorization_checklists.id` (cascade), `uploaded_document_id` → `uploaded_documents.id`, `job_id` → `document_processing_jobs.id`

#### checklist_evidence_links

Where the evidence for an item stands.

- **Columns:** `checklist_item_id`, `uploaded_document_id`, `field_id`?, `role`, `field_name`?, `page`?, `quote`?, `span_start`?, `span_end`?, `basis`?, `display_order`, `id`
- **Primary key:** `id`
- **Foreign keys:** `checklist_item_id` → `authorization_checklist_items.id` (cascade), `uploaded_document_id` → `uploaded_documents.id` (cascade), `field_id` → `extracted_fields.id` (cascade)
- **Indexes:** `ix_checklist_evidence_links_checklist_item_id`, `ix_checklist_evidence_links_document`
- **Checks:** page_positive, role_valid, span_valid

#### checklist_item_reviews

A person's check of an item.

- **Columns:** `checklist_item_id`, `checklist_id`, `reviewer_user_id`, `decision`, `note`?, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `checklist_item_id` → `authorization_checklist_items.id` (cascade), `checklist_id` → `authorization_checklists.id` (cascade), `reviewer_user_id` → `users.id`
- **Unique:** `checklist_item_id`
- **Indexes:** `ix_checklist_item_reviews_checklist_id`
- **Checks:** decision_valid

### Support cases

```mermaid
erDiagram
  users ||--o{ support_cases : created_by_user_id
  users |o--o{ support_cases : assigned_to_user_id
  conversation_sessions |o--o{ support_cases : related_session_id
  claims |o--o{ support_cases : related_claim_id
  authorization_checklists |o--o{ support_cases : related_checklist_id
  denial_notices |o--o{ support_cases : related_denial_id
  support_cases ||--o{ support_case_events : case_id
  users ||--o{ support_case_events : actor_user_id
  users |o--o{ support_case_events : from_assignee_id
  users |o--o{ support_case_events : to_assignee_id
  support_cases ||--o{ support_case_documents : case_id
  uploaded_documents ||--o{ support_case_documents : uploaded_document_id
  support_cases {
    uuid created_by_user_id FK
    uuid assigned_to_user_id FK
    uuid related_session_id FK
    uuid related_claim_id FK
    uuid related_checklist_id FK
    uuid related_denial_id FK
    uuid id PK
  }
  support_case_events {
    uuid case_id FK
    uuid actor_user_id FK
    uuid from_assignee_id FK
    uuid to_assignee_id FK
    uuid id PK
  }
  support_case_documents {
    uuid case_id PK, FK
    uuid uploaded_document_id PK, FK
  }
```

#### support_cases

Case, status, assignee, links and version number.

- **Columns:** `case_number`, `created_by_user_id`, `assigned_to_user_id`?, `category`, `status`, `escalation_reason`, `summary`, `related_session_id`?, `related_claim_id`?, `related_checklist_id`?, `related_denial_id`?, `requested_reason`?, `evidence_references`, `resolution_note`?, `idempotency_key`, `request_hash`, `version`, `resolved_at`?, `closed_at`?, `id`, `updated_at`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `created_by_user_id` → `users.id` (restrict), `assigned_to_user_id` → `users.id` (restrict), `related_session_id` → `conversation_sessions.id` (set null), `related_claim_id` → `claims.id` (restrict), `related_checklist_id` → `authorization_checklists.id` (restrict), `related_denial_id` → `denial_notices.id` (set null)
- **Unique:** `case_number`, `created_by_user_id, idempotency_key`
- **Indexes:** `ix_support_cases_assigned_to_user_id_status`, `ix_support_cases_created_by_user_id_created_at`, `ix_support_cases_related_checklist_id`, `ix_support_cases_status_created_at`, `uq_support_cases_open_denial` (unique)
- **Checks:** case_number_format, category_valid, escalation_reason_valid, status_valid, summary_length, version_positive

#### support_case_events

History of a case; some notes are for staff only.

- **Columns:** `case_id`, `actor_user_id`, `event_type`, `from_status`?, `to_status`?, `from_assignee_id`?, `to_assignee_id`?, `note`?, `is_internal`, `id`, `created_at`
- **Primary key:** `id`
- **Foreign keys:** `case_id` → `support_cases.id` (cascade), `actor_user_id` → `users.id` (restrict), `from_assignee_id` → `users.id` (restrict), `to_assignee_id` → `users.id` (restrict)
- **Indexes:** `ix_support_case_events_case_id_created_at`
- **Checks:** event_type_valid

#### support_case_documents

Documents the customer shared with the case.

- **Columns:** `case_id`, `uploaded_document_id`, `linked_at`
- **Primary key:** `case_id`, `uploaded_document_id`
- **Foreign keys:** `case_id` → `support_cases.id` (cascade), `uploaded_document_id` → `uploaded_documents.id`

### Operation and audit

```mermaid
erDiagram
  users |o--o{ audit_logs : actor_user_id
  audit_logs {
    bigint id PK
    uuid actor_user_id FK
  }
  background_jobs {
    uuid id PK
  }
  worker_heartbeats {
    varchar worker_id PK
  }
```

#### audit_logs

Append-only, hash-chained record of actions.

- **Columns:** `id`, `occurred_at`, `request_id`?, `actor_user_id`?, `actor_role`?, `action`, `resource_type`?, `resource_ref`?, `outcome`, `reason_code`?, `metadata`, `chain_position`, `prev_hash`?, `entry_hash`
- **Primary key:** `id`
- **Foreign keys:** `actor_user_id` → `users.id` (set null)
- **Unique:** `chain_position`
- **Indexes:** `ix_audit_logs_action_occurred_at`, `ix_audit_logs_actor_user_id_occurred_at`, `ix_audit_logs_occurred_at`, `ix_audit_logs_outcome`
- **Checks:** entry_hash_format, outcome_valid

#### background_jobs

Queue for document reading, with retries.

- **Columns:** `kind`, `payload`, `idempotency_key`, `status`, `attempts`, `max_attempts`, `run_after`, `locked_by`?, `locked_at`?, `last_error_code`?, `last_error_detail`?, `started_at`?, `finished_at`?, `id`, `created_at`
- **Primary key:** `id`
- **Unique:** `idempotency_key`
- **Indexes:** `ix_background_jobs_status_run_after`
- **Checks:** attempts_valid, kind_valid, lock_iff_running, status_valid

#### worker_heartbeats

Which workers are alive.

- **Columns:** `worker_id`, `mode`, `started_at`, `last_seen_at`, `jobs_succeeded`, `jobs_failed`
- **Primary key:** `worker_id`

<!-- generated: end -->
