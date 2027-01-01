// Types mirroring the backend Pydantic schemas (backend/app/schemas/*) and doc 06.
// Phases 2, 4 and 5 endpoints are implemented; types marked "planned" follow the Phase 1 contract only.

export type Role = "MEMBER" | "PROVIDER" | "SUPPORT_AGENT" | "CLAIMS_PROCESSOR" | "ADMIN";
export type DataEnvironment = "SYNTHETIC_PROTOTYPE";

export const CLAIM_STATUSES = [
  "RECEIVED",
  "UNDER_PROCESSING",
  "PENDING_INFORMATION",
  "PROCESSED_PAID",
  "PROCESSED_DENIED",
  "CANCELLED",
] as const;
export type ClaimStatus = (typeof CLAIM_STATUSES)[number];

// --- Implemented (Phase 2) ---------------------------------------------------

export interface HealthResponse {
  status: "ok" | "degraded";
  checks: { api: "ok"; database: "ok" | "unavailable" };
  time: string;
}

export interface LoginResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: { id: string; display_name: string; role: Role };
}

export interface MeResponse {
  id: string;
  display_name: string;
  email: string;
  role: Role;
  organization: { id: string; name: string } | null;
  member: { member_number: string; plan_code: string } | null;
  permissions: string[];
  /** An administrator chose the password: nothing else works until the user picks their own. */
  setup_pending: boolean;
  two_step_enabled: boolean;
  recovery_codes_left: number;
}

export interface TwoStepSetup {
  secret: string;
  setup_uri: string;
  /** Rows of 0 and 1; empty when the server can't draw the picture. */
  qr_rows: string[];
}

export interface TwoStepEnabled {
  recovery_codes: string[];
  session: LoginResponse;
}

export interface TemporaryPassword {
  temporary_password: string;
  expires_at: string;
}

export type UserAccessAction = "BLOCK" | "UNBLOCK" | "TURN_OFF_TWO_STEP";

export interface ClaimSummary {
  claim_number: string;
  plan_code: string;
  provider_name: string | null;
  /** MEMBER: a bill the member paid and sent in themselves. */
  filed_by?: "PROVIDER" | "MEMBER";
  service_date: string;
  submission_date: string;
  status: ClaimStatus;
  status_reason_code: string | null;
  last_status_change_at: string;
}

export interface ClaimDetail extends ClaimSummary {
  member_number: string;
  status_description: string | null;
  data_environment: DataEnvironment;
}

export interface ClaimPage {
  items: ClaimSummary[];
  next_cursor: string | null;
  data_environment: DataEnvironment;
}

// Claim operations. Amounts are decimal strings, exactly as the backend stores them.
export const CLAIM_EVENT_TYPES = ["SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "PAID", "DENIED", "APPEAL_OVERTURNED", "CORRECTED", "CANCELLED"] as const;
export type ClaimEventType = (typeof CLAIM_EVENT_TYPES)[number];
export type ClaimAction = "START" | "REQUEST_INFORMATION" | "PAY" | "DENY";

/** What the person who submitted a claim can still do with it. */
export type SubmitterAction = "PROVIDE_INFORMATION" | "CORRECT" | "CANCEL";

export interface ClaimChange {
  field: "service_date" | "service_name" | "care_provider_name" | "billed_amount" | "prior_auth_number";
  before: string | null;
  after: string | null;
}

export interface NewMemberClaim {
  service_date: string;
  service_name: string;
  care_provider_name: string;
  billed_amount: string;
  prior_auth_number: string | null;
  document_ids: string[];
}

export interface ClaimCorrection {
  version: number;
  service_date: string;
  service_name: string;
  /** Only on a claim the member sent. */
  care_provider_name: string | null;
  billed_amount: string;
  prior_auth_number: string | null;
  reason: string;
  document_ids: string[];
}

export interface ClaimEvent {
  event_type: ClaimEventType;
  to_status: ClaimStatus;
  actor: "PROVIDER" | "MEMBER" | "INSURER";
  note: string | null;
  changes?: ClaimChange[];
  created_at: string;
}

export interface ClaimAmounts {
  billed: string | null;
  allowed: string | null;
  plan_paid: string | null;
  member_responsibility: string | null;
}

export interface ClaimHistory {
  claim_number: string;
  status: ClaimStatus;
  filed_by: "PROVIDER" | "MEMBER";
  version: number;
  service_name: string | null;
  prior_auth_number: string | null;
  documents: AttachedDocument[];
  allowed_actions: SubmitterAction[];
  amounts: ClaimAmounts;
  events: ClaimEvent[];
}

export interface StaffClaim extends ClaimSummary {
  member_number: string;
  service_name: string | null;
  billed_amount: string | null;
  version: number;
}

export interface StaffClaimPage {
  items: StaffClaim[];
  has_more: boolean;
}

export interface RecordCheck {
  label: string;
  passed: boolean;
  detail: string;
}

export interface AttachedDocument {
  document_id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  attached_at: string;
  available: boolean;
}

export interface StaffClaimDetail extends StaffClaim {
  status_description: string | null;
  prior_auth_number: string | null;
  amounts: ClaimAmounts;
  events: ClaimEvent[];
  checks: RecordCheck[];
  documents: AttachedDocument[];
  allowed_actions: (ClaimAction | SubmitterAction)[];
}

export interface Eligibility {
  member_number: string;
  service_date: string;
  covered: boolean;
  reason: string | null;
  plan_code: string;
  plan_name: string;
  services: { service_name: string; benefit_category: string; prior_auth_required: boolean; in_network_cost_share: string | null }[];
  /** This clinic's approvals that are valid on the date. */
  authorizations: { auth_number: string; service_name: string }[];
}

/** What a bill says. Empty where it is silent or unclear; the clinic checks it before sending a claim. */
export interface BillReading {
  member_number: string | null;
  service_date: string | null;
  service_name: string | null;
  billed_amount: string | null;
  prior_auth_number: string | null;
  readable: boolean;
}

export interface NewClaim {
  member_number: string;
  service_date: string;
  service_name: string;
  billed_amount: string;
  prior_auth_number: string | null;
  document_ids: string[];
}

export interface ClaimDecision {
  version: number;
  action: ClaimAction;
  reason_code?: string;
  message?: string;
  allowed_amount?: string;
  member_responsibility?: string;
}

// Prior authorization.
export const AUTHORIZATION_STATUSES = ["SUBMITTED", "IN_REVIEW", "PENDING_INFORMATION", "APPROVED", "DENIED", "CANCELLED"] as const;
export type AuthorizationStatus = (typeof AUTHORIZATION_STATUSES)[number];
export const AUTHORIZATION_EVENT_TYPES = ["SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "APPROVED", "DENIED", "CANCELLED"] as const;
export type AuthorizationEventType = (typeof AUTHORIZATION_EVENT_TYPES)[number];
export type AuthorizationAction = "START" | "REQUEST_INFORMATION" | "APPROVE" | "DENY";

export interface AuthorizationEvent {
  event_type: AuthorizationEventType;
  to_status: AuthorizationStatus;
  actor: "PROVIDER" | "INSURER";
  note: string | null;
  created_at: string;
}

/** What the member sees: no provider notes, files or member number. */
export interface MemberAuthorization {
  auth_number: string;
  provider_name: string;
  service_name: string;
  service_date: string;
  status: AuthorizationStatus;
  status_description: string;
  valid_from: string | null;
  valid_to: string | null;
  last_status_change_at: string;
  events: AuthorizationEvent[];
}

export interface Authorization extends Omit<MemberAuthorization, "events"> {
  member_number: string;
  plan_code: string;
  urgency: "STANDARD" | "URGENT";
  created_at: string;
  version: number;
}

export interface AuthorizationPage {
  items: Authorization[];
  has_more: boolean;
}

export interface AuthorizationDetail extends Authorization {
  justification: string;
  documents: AttachedDocument[];
  events: AuthorizationEvent[];
  checks: RecordCheck[];
  allowed_actions: (AuthorizationAction | "PROVIDE_INFORMATION" | "CANCEL")[];
}

export interface NewAuthorization {
  member_number: string;
  service_date: string;
  service_name: string;
  urgency: "STANDARD" | "URGENT";
  justification: string;
  document_ids: string[];
}

export interface AuthorizationDecision {
  version: number;
  action: AuthorizationAction;
  reason_code?: string;
  message?: string;
  valid_from?: string;
  valid_to?: string;
}

// Appeals against a denied claim.
export const APPEAL_STATUSES = ["SUBMITTED", "IN_REVIEW", "PENDING_INFORMATION", "OVERTURNED", "UPHELD", "WITHDRAWN"] as const;
export type AppealStatus = (typeof APPEAL_STATUSES)[number];
export const APPEAL_EVENT_TYPES = ["SUBMITTED", "STARTED", "INFORMATION_REQUESTED", "INFORMATION_PROVIDED", "OVERTURNED", "UPHELD", "WITHDRAWN"] as const;
export type AppealEventType = (typeof APPEAL_EVENT_TYPES)[number];
export type AppealAction = "START" | "REQUEST_INFORMATION" | "OVERTURN" | "UPHOLD";

export interface AppealEvent {
  event_type: AppealEventType;
  to_status: AppealStatus;
  actor: "MEMBER" | "PROVIDER" | "INSURER";
  note: string | null;
  created_at: string;
}

export interface Appeal {
  appeal_number: string;
  claim_number: string;
  filed_by: "MEMBER" | "PROVIDER";
  member_number: string;
  provider_name: string | null;
  service_name: string | null;
  service_date: string;
  denial_description: string | null;
  status: AppealStatus;
  status_description: string;
  created_at: string;
  last_status_change_at: string;
  version: number;
}

export interface AppealPage {
  items: Appeal[];
  has_more: boolean;
}

/** `link` is a page of this app. */
export interface NotificationItem {
  notification_id: string;
  kind: "CLAIM" | "AUTHORIZATION" | "APPEAL" | "CASE" | "ACCOUNT";
  title: string;
  link: string;
  read: boolean;
  created_at: string;
}

export interface NotificationList {
  items: NotificationItem[];
  unread_count: number;
}

/** `reason` is null and `documents` empty for the party that didn't file. `claim` is only sent to the insurer. */
export interface AppealDetail extends Appeal {
  reason: string | null;
  documents: AttachedDocument[];
  events: AppealEvent[];
  claim: StaffClaimDetail | null;
  notice: string | null;
  allowed_actions: (AppealAction | "PROVIDE_INFORMATION" | "WITHDRAW")[];
}

export interface AppealDecision {
  version: number;
  action: AppealAction;
  message?: string;
  allowed_amount?: string;
  member_responsibility?: string;
}

export interface BenefitSource {
  document_title: string;
  document_version: string;
  effective_date: string | null;
  page_start: number | null;
  chunk_id: string;
}

export interface BenefitItem {
  benefit_category: string;
  service_name: string;
  in_network_cost_share: string | null;
  out_of_network_cost_share: string | null;
  prior_auth_required: boolean;
  visit_limit: string | null;
  limitations: string | null;
  source: BenefitSource | null;
}

export interface BenefitsResponse {
  plan_code: string;
  plan_name: string;
  plan_year: number;
  effective_start: string;
  effective_end: string | null;
  benefits: BenefitItem[];
  data_environment: DataEnvironment;
}

// --- Chat (Phase 4, backend/app/schemas/chat.py) -----------------------------

export interface Citation {
  marker: string;
  chunk_id: string | null;
  document_id: string;
  document_title: string;
  document_type: string;
  document_version: string;
  effective_date: string | null;
  section_heading: string | null;
  page_start: number | null;
  page_end: number | null;
  excerpt: string;
}

export type EvidenceStatus = "SUPPORTED" | "INSUFFICIENT" | "CONFLICTING" | "VERIFIED_RECORD" | "NOT_APPLICABLE";
export type AnswerType =
  | "DOCUMENT_GROUNDED"
  | "TOOL_RESULT"
  | "CLARIFICATION"
  | "INSUFFICIENT_EVIDENCE"
  | "UNSUPPORTED_REQUEST"
  | "ERROR";

export interface ProposedAction {
  action_type: "CREATE_SUPPORT_CASE" | "UPLOAD_DOCUMENT" | "START_READINESS_CHECK" | "VIEW_CLAIM" | "VIEW_CASE";
  label: string;
  requires_confirmation: boolean;
  /** False when the action's backend arrives in a later phase. */
  available: boolean;
  prefill: Record<string, unknown>;
}

// --- Tools and support cases (Phase 5) ----------------------------------------

export interface ToolExecution {
  tool_name: string;
  result_status: string;
  summary: string;
}

export interface RequirementSource {
  document_id: string;
  document_title: string;
  document_version: string;
  effective_date: string | null;
  section_heading: string | null;
  page_start: number | null;
  chunk_id: string;
  excerpt: string;
}

export interface RequirementItem {
  requirement_code: string;
  description: string;
  is_mandatory: boolean;
  rule_type: string;
  /** null when the stated passage couldn't be verified in the source document. */
  source: RequirementSource | null;
}

export interface RequirementSet {
  procedure_code: string;
  display_name: string;
  version: string;
  source_document_title: string;
  source_document_version: string;
  evidence_status: "SUPPORTED" | "PARTIALLY_SUPPORTED";
  requirements: RequirementItem[];
  disclaimer: string;
}

export const CASE_CATEGORIES = [
  "BENEFITS_QUESTION",
  "CLAIM_INQUIRY",
  "DOCUMENT_ISSUE",
  "PA_READINESS_REVIEW",
  "KNOWLEDGE_GAP",
  "TECHNICAL_ISSUE",
  "OTHER",
] as const;
export type CaseCategory = (typeof CASE_CATEGORIES)[number];

export const CASE_STATUSES = ["OPEN", "ASSIGNED", "IN_PROGRESS", "AWAITING_USER", "ESCALATED", "RESOLVED", "CLOSED", "CANCELLED"] as const;
export type CaseStatus = (typeof CASE_STATUSES)[number];

export interface SupportCaseProposal {
  category: CaseCategory;
  summary: string;
  escalation_reason: string;
  related_session_id: string | null;
  idempotency_key: string;
  requires_confirmation: true;
}

/** Structured tool output shown next to an answer. Discriminated by `kind`. */
export type ChatRecord =
  | { kind: "claims"; data: { claims: (ClaimSummary & { status_description?: string | null })[] } }
  | { kind: "plan_benefits"; data: BenefitsResponse }
  | { kind: "requirements"; data: RequirementSet }
  | { kind: "support_case_proposal"; data: SupportCaseProposal }
  | { kind: "document_sources"; data: { sources: DocumentSource[] } }
  | { kind: "suggestions"; data: { options: GuidedOption[] } }
  | { kind: "translations"; data: Record<string, unknown> };

export type Language = "en" | "te" | "hi";

/** A choice the assistant offers; `message` is what gets sent when the customer picks it. */
export interface GuidedOption {
  label: Record<Language, string>;
  message: string;
}

export interface PlanDocumentSummary {
  document_id: string;
  title: string;
  version: string;
  document_type: string;
  effective_date: string | null;
  plan_name: string | null;
  is_my_plan: boolean;
}

export interface PlanDocumentDetail extends PlanDocumentSummary {
  retrieved_at?: string;
  data_environment?: DataEnvironment;
  sections: { heading: string | null; page: number | null; text: string; chunk_ids: string[] }[];
}

// IHSA 2.0 Phase 5: filtered search and policy version comparison
export interface KnowledgeSearchHit {
  document_id: string;
  title: string;
  version: string;
  document_type: string;
  effective_date: string | null;
  in_effect: boolean;
  superseded: boolean;
  plan_name: string | null;
  section_heading: string | null;
  page: number | null;
  excerpt: string;
  relevance: number;
  weak_match: boolean;
}

export interface KnowledgeSearchResponse {
  query: string;
  search_wording_changes: string[];
  as_of: string;
  document_type: string | null;
  hits: KnowledgeSearchHit[];
}

export interface DocumentVersionInfo {
  document_id: string;
  version: string;
  effective_date: string | null;
  lifecycle_status: string;
}

export interface VersionedDocument {
  document_key: string;
  title: string;
  versions: DocumentVersionInfo[];
}

export type StatementOp = "REMOVED" | "ADDED" | "REWORDED";
export type RequirementImpactStatus = "NEW_IN_VERSION" | "IN_CHANGED_SECTION" | "UNCHANGED" | "NOT_FOUND_IN_NEW_VERSION";

export interface VersionComparison {
  document_key: string;
  title: string;
  from_version: DocumentVersionInfo;
  to_version: DocumentVersionInfo;
  sections: {
    heading: string;
    status: "ADDED" | "REMOVED" | "CHANGED" | "UNCHANGED";
    changes: { op: StatementOp; before: string | null; after: string | null }[];
  }[];
  requirements: {
    requirement_code: string;
    procedure_code: string;
    description: string;
    status: RequirementImpactStatus;
    section: string | null;
  }[];
  checklists_on_from_version: number;
  checklist_items_to_review: number;
  note: string;
}

/** IHSA 2.0 Phase 12: what the server heard in a voice recording; shown for checking before it is sent. */
export interface Transcription {
  text: string;
  language: Language;
  audio_ms: number;
  processing_ms: number;
  engine: string;
}

export interface SpeechStatus {
  available: boolean;
  engine: string;
  languages: Language[];
  max_seconds: number;
  max_audio_bytes: number;
}

export interface TranslatedAnswer {
  message_id: string;
  language: Language;
  text: string;
  disclaimers: string[];
  complete: boolean;
}

/** A page of the caller's own uploaded file that an answer quotes. */
export interface DocumentSource {
  marker: string;
  document_id: string;
  filename: string;
  page: number;
  excerpt: string;
}

export interface CreateCaseRequest {
  category: CaseCategory;
  summary: string;
  escalation_reason?: string;
  related_session_id?: string | null;
  related_claim_number?: string | null;
  related_checklist_id?: string | null;
  document_ids?: string[];
}

export interface CaseEvent {
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  note: string | null;
  /** A note for staff; the requester never gets it. */
  is_internal?: boolean;
  actor_display_name: string;
  created_at: string;
}

export interface CasePerson {
  id?: string | null;
  display_name: string;
  role?: string | null;
}

export interface CaseSummary {
  case_id: string;
  case_number: string;
  category: CaseCategory;
  status: CaseStatus;
  escalation_reason: string;
  summary_preview: string;
  assigned_to?: CasePerson | null;
  created_at: string;
  updated_at: string;
}

export interface CaseDetail {
  case_id: string;
  case_number: string;
  category: CaseCategory;
  status: CaseStatus;
  escalation_reason: string;
  summary: string;
  related_session_id: string | null;
  related_claim_number: string | null;
  resolution_note: string | null;
  version: number;
  events: CaseEvent[];
  created_at: string;
  updated_at: string;
  data_environment: DataEnvironment;
  /** "full": creator / assigned agent; "summary": queue agent or admin (no linked content, no notes). */
  view?: "full" | "summary";
  created_by?: CasePerson | null;
  assigned_to?: CasePerson | null;
  related_checklist_id?: string | null;
  related_denial_id?: string | null;
  related_claim_status?: string | null;
  documents?: { document_id: string; original_filename: string }[];
  conversation_excerpt?: { sender: string; content: string; created_at: string }[];
  /** Actions the backend currently permits for the caller; the backend re-validates each request. */
  allowed_actions?: CaseAction[];
  resolved_at?: string | null;
  closed_at?: string | null;
}

export type CaseAction =
  | "assign_to_me" | "start" | "release" | "request_info" | "resume" | "resolve" | "reopen" | "close"
  | "cancel" | "add_note" | "assign" | "unassign" | "escalate";

export interface CaseUpdate {
  version: number;
  status?: CaseStatus;
  note?: string;
  internal?: boolean;
  resolution_note?: string;
  assign_to_me?: boolean;
  release?: boolean;
  assigned_to_user_id?: string;
  unassign?: boolean;
  reason?: string;
}

export interface AgentSummary {
  id: string;
  display_name: string;
  open_assigned_count: number;
}

export interface AuditEvent {
  id: number;
  occurred_at: string;
  request_id: string | null;
  actor: { id: string; display_name: string; role: string | null } | null;
  action: string;
  resource_type: string | null;
  resource_ref: string | null;
  outcome: "SUCCESS" | "DENIED" | "FAILURE";
  reason_code: string | null;
  metadata: Record<string, unknown>;
}

export type Counted = Record<string, number>;

export interface AdminMetrics {
  period: { from: string; to: string; timezone: string };
  generated_at: string;
  chat: {
    user_messages: number;
    assistant_messages: number;
    by_intent: Counted;
    by_evidence_status: Counted;
    escalations_offered: number;
    latency_ms: { p50: number | null; p95: number | null; sample_size: number };
  };
  tools: Record<string, Counted>;
  cases: {
    created: number;
    created_by_status: Counted;
    created_by_category: Counted;
    created_by_escalation_reason: Counted;
    escalated_from_chat: number;
    resolved_in_period: number;
    median_hours_to_resolution: number | null;
    created_per_day: { date: string; count: number }[];
    resolved_per_day: { date: string; count: number }[];
    current_by_status: Counted;
    current_open_workload: number;
    current_unassigned_open: number;
  };
  documents: { jobs_by_status: Counted; failures_by_error_code: Counted; top_field_issues: { field_name: string; status: string; count: number | "<3" }[] };
  readiness: { by_status: Counted; by_review_state: Counted };
  security: { access_denied_events: number; rejected_case_updates: number };
  feedback?: { HELPFUL: number; NOT_HELPFUL: number };
  unavailable: string[];
}

export interface KnowledgeGaps {
  period: { from: string; to: string; timezone: string };
  data_environment?: DataEnvironment;
  items: { gap_topic: string; evidence_status: string; occurrences: number; distinct_users: number; last_seen_at: string; example_intents: string[] }[];
  suppressed_topics: number;
  by_intent: { intent: string; evidence_status: string; occurrences: number }[];
  requirement_set_misses: { requested_procedure_code: string; occurrences: number }[];
  tool_failures: { tool_name: string; result_status: string; occurrences: number }[];
  note: string;
}

export interface CasePage {
  items: CaseSummary[];
  next_cursor: string | null;
}

export interface SessionSummary {
  session_id: string;
  title: string;
  last_message_at: string;
  created_at: string;
}

// --- IHSA 2.0 workflow trace (backend/app/schemas/chat.py: Workflow) ------------------------------
export type WorkflowStepStatus = "COMPLETED" | "NO_RESULT" | "NEEDS_INPUT" | "REFUSED" | "FAILED" | "SKIPPED";

// A bounded multi-step plan (IHSA 2.0 Phase 2).
export interface WorkflowPlan {
  name: "claim_follow_up" | "authorization_readiness";
  label: string;
  planned_steps: number;
  max_steps: number;
  stopped_early: boolean;
  stop_reason: string | null;
}

export interface WorkflowStep {
  step: number;
  specialist: string;
  action: string;
  status: WorkflowStepStatus;
  tools: { tool_name: string; result_status: string; latency_ms: number }[];
  evidence: number;
  duration_ms: number;
}

export interface Workflow {
  intent: string;
  route: string;
  confidence: number;
  confidence_level: "HIGH" | "MEDIUM" | "LOW";
  signals: string[];
  topics: string[];
  steps: WorkflowStep[];
  evidence_status: string;
  evidence_sources: number;
  retrieval_score: number | null;
  missing_information: string[];
  next_steps: string[];
  escalation_recommended: boolean;
  escalation_reason: string | null;
  duration_ms: number;
  plan?: WorkflowPlan | null;
}

export interface HistoryMessage {
  message_id: string;
  sender: "USER" | "ASSISTANT";
  content: string;
  intent: string | null;
  answer_type: AnswerType | null;
  evidence_status: EvidenceStatus | null;
  citations: Citation[];
  tool_executions: ToolExecution[];
  records: ChatRecord[];
  proposed_actions: ProposedAction[];
  disclaimers: string[];
  workflow?: Workflow | null;
  created_at: string;
}

export interface SessionDetail {
  session_id: string;
  title: string;
  messages: HistoryMessage[];
}

export interface ChatResponse {
  session_id: string;
  message_id: string;
  intent: string;
  answer_type: AnswerType;
  evidence_status: EvidenceStatus;
  answer_text: string;
  citations: Citation[];
  tool_executions: ToolExecution[];
  records: ChatRecord[];
  proposed_actions: ProposedAction[];
  language?: Language;
  escalation: { offered: boolean; reason: string | null };
  disclaimers: string[];
  latency_ms: number;
  created_at: string;
  workflow?: Workflow | null;
  data_environment: DataEnvironment;
}

// --- Documents and readiness (Phase 6, backend/app/schemas/document.py, readiness.py) ---------

export const JOB_STATUSES = ["QUEUED", "RUNNING", "COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED"] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
export const FIELD_STATUSES = ["VALID", "ABSENT", "ILLEGIBLE", "INVALID_FORMAT", "INCONSISTENT", "LOW_CONFIDENCE"] as const;
export type FieldValidationStatus = (typeof FIELD_STATUSES)[number];
export const CHECKLIST_STATUSES = ["SATISFIED", "MISSING", "UNREADABLE", "NEEDS_MANUAL_REVIEW"] as const;
export type ChecklistItemStatus = (typeof CHECKLIST_STATUSES)[number];
export const READINESS_STATUSES = ["DOCUMENTATION_APPEARS_COMPLETE", "DOCUMENTATION_INCOMPLETE", "MANUAL_REVIEW_REQUIRED"] as const;
export type ReadinessStatus = (typeof READINESS_STATUSES)[number];
export type DeclaredPurpose = "PA_REQUEST" | "SUPPORTING_DOCUMENT" | "DENIAL_NOTICE" | "OTHER";
export type JobStage = "EXTRACTING_TEXT" | "OCR" | "CLASSIFYING" | "EXTRACTING_FIELDS" | "VALIDATING_FIELDS" | "COMPLETED";

export interface PageDetail {
  page_number: number;
  method: "TEXT_LAYER" | "OCR" | null;
  status: "OK" | "EMPTY" | "PARTIAL" | "LOW_QUALITY" | "UNREADABLE";
  char_count: number;
  ocr_confidence: number | null;
  warning: string | null;
}

export interface DocumentField {
  field_id: string;
  field_name: string;
  raw_value: string | null;
  normalized_value: string | null;
  validation_status: FieldValidationStatus;
  validation_message: string | null;
  source_page: number | null;
  extraction_method: "TEXT_LAYER" | "OCR" | null;
  /** OCR word confidence 0–1; not a calibrated probability. null for text-layer values. */
  confidence: number | null;
  /** IHSA 2.0 Phase 3 provenance: the rule that found the value and its character offsets in the page text. */
  engine?: "LABEL_RULE" | "PATTERN_RULE" | "LLM_GROUNDED" | "LABEL_MEANING" | "VALUE_SHAPE" | null;
  span_start?: number | null;
  span_end?: number | null;
  /** Heuristic 0–1 (engine × OCR confidence × validation); not a calibrated probability. */
  field_confidence?: number | null;
}

export type QualityStatus = "GOOD" | "NEEDS_ATTENTION" | "POOR";

export interface QualityCheck {
  code: string;
  status: "PASS" | "WARN" | "FAIL";
  detail: string;
}

export type ReviewDecision = "CONFIRMED" | "CORRECTED" | "REJECTED";

/** A value a person should check. ai_value never changes; the reviewer's decision sits next to it. */
export interface ReviewItem {
  item_id: string;
  document_id: string;
  item_type: "FIELD" | "DOCUMENT_TYPE" | "QUALITY";
  field_name: string;
  reason: string;
  ai_value: string | null;
  ai_confidence: number | null;
  source_page: number | null;
  status: "OPEN" | "RESOLVED";
  decision: ReviewDecision | null;
  reviewer_value: string | null;
  reviewer_note: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface ReviewQueueItem extends ReviewItem {
  filename: string;
  detected_document_type: string | null;
  case_numbers: string[];
}

export interface ReviewQueue {
  items: ReviewQueueItem[];
  open_count: number;
}

export interface JobSummary {
  job_id: string;
  status: JobStatus;
  detected_document_type: string | null;
  classification_confidence?: number | null;
  quality_status?: QualityStatus | null;
  open_review_items?: number;
  pages_text_layer: number;
  pages_ocr: number;
  ocr_mean_confidence: number | null;
  warning_count: number;
  error_code: string | null;
  error_detail: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface JobDetail extends JobSummary {
  extraction_schema_version: string | null;
  pipeline_version: string | null;
  warnings: string[];
  pages: PageDetail[];
  fields: DocumentField[];
  classification_signals?: string[];
  quality_checks?: QualityCheck[];
  review_items?: ReviewItem[];
}

export interface DocumentSummary {
  document_id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  page_count: number;
  declared_purpose: DeclaredPurpose | null;
  created_at: string;
  expires_at: string;
  latest_job: JobSummary | null;
  data_environment: DataEnvironment;
  /** IHSA 2.0 Phase 6 upload scanning. NOT_SCANNED means no anti-virus engine checked the file. */
  scan_status?: ScanStatus;
  scan_engine?: string | null;
}

export type ScanStatus = "CLEAN" | "NOT_SCANNED" | "QUARANTINED";

// --- IHSA 2.0 Phase 6 operations report (GET /admin/operations) ---------------------------------
export interface OperationsAlert {
  kind: string;
  severity: "critical" | "high" | "medium" | "info";
  message: string;
  subject?: string;
  count?: number;
  last_at?: string;
}

export interface OperationsReport {
  generated_at: string;
  job_runner: "in_process" | "worker";
  malware_scanner: "none" | "clamav" | "eicar-test";
  queue: {
    counts: Record<"QUEUED" | "RUNNING" | "SUCCEEDED" | "DEAD", number>;
    retrying: number;
    oldest_queued_seconds: number | null;
    dead_jobs: { job_id: string; kind: string; attempts: number; error_code: string | null; finished_at: string | null }[];
  };
  workers: { worker_id: string; mode: string; last_seen_at: string; seconds_since_seen: number; jobs_succeeded: number; jobs_failed: number }[];
  documents: {
    scan_status: Record<ScanStatus, number>;
    analysis_jobs_24h: Record<string, number>;
    analysis_seconds_p50: number | null;
    analysis_seconds_p95: number | null;
    ocr_pages_24h: number;
    quarantined: { document_id: string; engine: string | null; signature: string | null; uploaded_at: string; owner_role: string }[];
  };
  assistant: {
    answers_24h: number;
    by_evidence_status: Record<string, number>;
    insufficient_or_conflicting_24h: number;
    insufficient_or_conflicting_rate: number | null;
    escalations_24h: number;
    latency_ms_p50: number | null;
    latency_ms_p95: number | null;
    tool_results_24h: Record<string, number>;
    tool_failures_24h: number;
  };
  http: { route: string; requests: number; mean_ms: number | null; p95_ms_upper_bound: number | null }[];
  audit_chain: {
    ok: boolean;
    events_checked: number;
    first_position: number | null;
    last_position: number | null;
    head_hash: string | null;
    starts_after_purge: boolean;
    problems: string[];
  };
  alerts: OperationsAlert[];
}

export interface DocumentDetail extends Omit<DocumentSummary, "latest_job"> {
  latest_job: JobDetail | null;
}

export interface DocumentText {
  document_id: string;
  data_environment?: DataEnvironment;
  pages: { page_number: number; text: string; readable: boolean; handwritten: boolean; unclear_words: string[] }[];
}

export type ManagedRole = "MEMBER" | "PROVIDER" | "SUPPORT_AGENT" | "CLAIMS_PROCESSOR";

export interface ManagedUser {
  id: string;
  email: string;
  display_name: string;
  role: Role;
  account_status: string;
  organization_name: string | null;
  member_number: string | null;
  plan_name: string | null;
  created_at: string;
  last_login_at: string | null;
  setup_pending: boolean;
  two_step_enabled: boolean;
  open_case_count: number;
}

export interface UserFormOptions {
  plans: { plan_code: string; plan_name: string }[];
  organizations: { id: string; name: string; role: ManagedRole }[];
}

export interface CreateUserRequest {
  email: string;
  display_name: string;
  role: ManagedRole;
  password: string;
  plan_code?: string;
  organization_id?: string;
}

export interface ItemEvidence {
  field_id: string;
  document_id: string;
  field_name: string;
  validation_status: string;
  normalized_value: string | null;
  source_page: number | null;
}

// IHSA 2.0 Phase 4: evidence-linked readiness.
export type EvidenceLinkRole = "SUPPORTS" | "CONFLICTS" | "UNREADABLE" | "NOT_MATCHING" | "DOCUMENT" | "UNCLASSIFIED";
export type ItemReviewDecision = "EVIDENCE_CONFIRMED" | "EVIDENCE_INSUFFICIENT" | "MORE_INFORMATION_NEEDED";

export interface EvidenceLink {
  document_id: string;
  original_filename: string;
  role: EvidenceLinkRole;
  page: number | null;
  field_name: string | null;
  /** The extracted value exactly as it appears on the page. */
  quote: string | null;
  span_start: number | null;
  span_end: number | null;
  basis: string | null;
  field_review?: { decision: ReviewDecision; reviewer_value: string | null } | null;
}

export interface ItemReview {
  decision: ItemReviewDecision;
  note: string | null;
  reviewed_at: string;
}

export interface ConsistencyFinding {
  kind: "VALUES_DIFFER" | "DATE_ORDER" | "PROCEDURE_MISMATCH";
  field_name: string;
  statements: { value: string; document_id: string; filename: string; page: number | null }[];
  detail: string;
}

export interface ReadinessReviewQueueItem {
  checklist_id: string;
  procedure_code: string;
  case_numbers: string[];
  requirement_code: string;
  description: string;
  item_status: ChecklistItemStatus;
  next_step: string | null;
  contradiction_count: number;
  created_at: string;
}

export interface ChecklistItem {
  requirement_code: string;
  description: string;
  rule_type: string;
  is_mandatory: boolean;
  item_status: ChecklistItemStatus;
  explanation: string;
  evidence: ItemEvidence[];
  requirement_source: RequirementSource | null;
  next_step?: string | null;
  links?: EvidenceLink[];
  review?: ItemReview | null;
}

export type ChecklistCounts = Record<ChecklistItemStatus, number>;

export interface ChecklistSummary {
  checklist_id: string;
  procedure_code: string;
  readiness_status: ReadinessStatus;
  review_state: string;
  counts: ChecklistCounts;
  created_at: string;
}

export interface ChecklistDetail extends ChecklistSummary {
  display_name: string;
  requirement_set_version: string;
  requirement_source_document: string | null;
  rules_version: string;
  documents: { document_id: string; original_filename: string; job_id: string; detected_document_type: string | null }[];
  items: ChecklistItem[];
  warnings: string[];
  provider_note: string | null;
  reviewer_summary: string;
  /** Server-decided offer to send the checklist for human review (created only on confirmation). */
  consistency_findings?: ConsistencyFinding[];
  escalation_offer?: { category: CaseCategory; escalation_reason: string; summary: string; related_checklist_id: string; document_ids: string[] } | null;
  disclaimer: string;
  data_environment: DataEnvironment;
}

export interface RequirementSetSummary {
  procedure_code: string;
  display_name: string;
  version: string;
  data_environment?: DataEnvironment;
}
// --- IHSA 2.0 Phase 9: handoff summary, similar cases, support operations -----------------------------

export type HandoffSourceKind =
  | "CASE"
  | "CASE_EVENT"
  | "MESSAGE"
  | "CITATION"
  | "TOOL"
  | "CLAIM"
  | "CHECKLIST"
  | "CHECKLIST_ITEM"
  | "DOCUMENT";

export interface HandoffSource {
  kind: HandoffSourceKind;
  ref: string;
  label: string;
  at: string | null;
  page: number | null;
  quote: string | null;
}

export interface HandoffSection {
  key: "request" | "assistant" | "claims" | "readiness" | "documents" | "history" | "check";
  heading: string;
  statements: { text: string; sources: HandoffSource[] }[];
}

export interface CaseHandoff {
  case_id: string;
  case_number: string;
  generated_at: string;
  method: "TEMPLATE_FROM_RECORDS";
  sections: HandoffSection[];
  disclaimer: string;
  data_environment: DataEnvironment;
}

export interface SimilarCase {
  case_number: string;
  category: CaseCategory;
  status: CaseStatus;
  summary_preview: string;
  score: number;
  reasons: string[];
  created_at: string;
}

export interface SimilarCases {
  case_number: string;
  method: string;
  items: SimilarCase[];
  candidates_considered: number;
  note: string;
  data_environment: DataEnvironment;
}

export interface Percentiles {
  sample_size: number;
  p50: number | null;
  p90: number | null;
}

export interface SupportOperations {
  data_environment: DataEnvironment;
  period: { from: string; to: string; timezone: "UTC" };
  generated_at: string;
  backlog: {
    open_work: number;
    unassigned: number;
    by_age: Record<"under_1_day" | "1_to_3_days" | "3_to_7_days" | "7_to_14_days" | "over_14_days", number>;
    age_hours_by_status: Record<string, Percentiles>;
    oldest_open_hours: number | null;
    idle_over_days: number;
    idle: number;
  };
  workload: { agent: string; total: number; by_status: Record<string, number>; oldest_hours: number | null }[];
  timing: {
    hours_to_first_assignment: Percentiles;
    hours_to_resolution: Percentiles;
    hours_to_resolution_by_category: Record<string, Percentiles>;
    reopened: number;
  };
  documents: {
    finished_jobs: number;
    failed: number;
    failure_rate_pct: number | null;
    analysed: number;
    unreadable: number;
    unreadable_rate_pct: number | null;
    poor_quality: number;
    poor_quality_rate_pct: number | null;
    duplicate_text: number;
    duplicate_text_rate_pct: number | null;
    used_ocr: number;
    processing_ms_text_layer: Percentiles;
    processing_ms_ocr: Percentiles;
    review_items: { open: number; resolved: number };
    checklist_items_for_manual_review: number;
  };
  denial_notices: {
    notices: number;
    reading: Record<"read_as_denial" | "type_uncertain" | "not_a_denial" | "failed" | "not_finished", number>;
    confirmed_by_requester: number;
    explained: number;
    explained_by_language: Partial<Record<Language, number>>;
    sent_to_a_person: number;
  };
  rework: {
    uploads: number;
    same_file_uploaded_again: number;
    same_file_uploaders: number;
    same_file_rate_pct: number | null;
    repeated_questions: number;
    repeated_question_users: number;
    requesters_with_several_cases_same_category: number;
    cases_from_those_requesters: number;
    claims_with_several_cases: number;
  };
  limitations: string[];
}

// IHSA 2.0 Phase 10: explanations read from what was stored when a result was produced.
export type PassageOutcome = "CITED" | "USED" | "SUPERSEDED_VERSION" | "BELOW_THRESHOLD" | "NOT_NEEDED" | "OVER_CONTEXT_LIMIT";

export interface ConsideredPassage {
  title: string;
  version: string;
  document_type: string;
  lifecycle_status: string;
  effective_date: string | null;
  section_heading: string | null;
  page: number | null;
  similarity: number;
  keyword_rank: number;
  outcome: PassageOutcome;
  cited_as: string | null;
  outcome_text: string;
}

export interface SearchExplanation {
  question_searched: string;
  wording_changes: string[];
  min_relevance: number;
  top_k: number;
  best_similarity: number;
  decision: string;
  decision_text: string;
  candidates_found: number;
  passages: ConsideredPassage[];
}

export interface AnswerExplanation {
  message_id: string;
  question: string | null;
  answered_at: string;
  answer_type: string | null;
  evidence_status: string | null;
  citation_check: string | null;
  interpretation: {
    intent: string;
    route: string;
    handled_by: string[];
    confidence: number;
    confidence_level: "HIGH" | "MEDIUM" | "LOW";
    signals: string[];
    topics: string[];
  } | null;
  steps: WorkflowStep[];
  searches: SearchExplanation[];
  search_recorded: boolean;
  records_used: { kind: "CLAIM" | "PLAN_BENEFITS" | "REQUIREMENTS" | "UPLOADED_DOCUMENT"; label: string; detail: string | null }[];
  citations: { marker: string; title: string; version: string; section_heading: string | null; page: number | null; excerpt: string }[];
  missing_information: string[];
  limits: string[];
}

export interface DocumentFinding {
  document_id: string;
  original_filename: string;
  detected_document_type: string | null;
  field_name: string | null;
  found: boolean;
  validation_status: string | null;
  value: string | null;
  page: number | null;
  note: string;
}

export interface ItemExplanation {
  checklist_id: string;
  requirement_code: string;
  description: string;
  is_mandatory: boolean;
  rule_type: string;
  rule_text: string;
  item_status: string;
  decision_text: string;
  status_conditions: Record<string, string>;
  findings: DocumentFinding[];
  links: EvidenceLink[];
  requirement_source: RequirementSource | null;
  next_step: string | null;
  review: ItemReview | null;
  rules_version: string;
  created_at: string;
  limits: string[];
}

export interface DownloadLink {
  document_id: string;
  url: string;
  expires_at: string;
  expires_in_seconds: number;
}

// --- Denial Explanation Assistant, Phase 2: denial notice intake (backend app/schemas/denial.py) ---------------
export type DenialChosenType = "MEDICAL_CLAIM" | "PRIOR_AUTHORIZATION" | "MEDICATION" | "TREATMENT_PROCEDURE" | "SERVICE_BENEFIT" | "NOT_SURE";
export type DenialNoticeType =
  | "CLAIM_DENIAL_NOTICE" | "PRIOR_AUTHORIZATION_DENIAL" | "MEDICATION_DENIAL" | "SERVICE_DENIAL"
  | "OTHER_INSURANCE_DOCUMENT" | "UNKNOWN_DOCUMENT_TYPE";
export const DENIAL_STATUSES = [
  "UPLOADED", "PROCESSING", "FAILED", "UNREADABLE", "NOT_A_DENIAL_NOTICE", "AWAITING_CONFIRMATION",
  "MORE_INFORMATION_REQUIRED", "NEEDS_MANUAL_REVIEW", "DETAILS_CONFIRMED", "SUPPORT_REQUESTED",
] as const;
export type DenialStatus = (typeof DENIAL_STATUSES)[number];
export type DenialIssue = "ABSENT" | "UNREADABLE" | "CONFLICTING_VALUES" | "INVALID_FORMAT" | "LOW_CONFIDENCE";
export type DenialFieldGroup = "MEMBER_AND_CLAIM" | "DENIAL" | "POLICY" | "REVIEW";

export interface DenialSource {
  document_id: string;
  filename: string;
  page: number | null;
  span_start: number | null;
  span_end: number | null;
  method: "TEXT_LAYER" | "OCR" | null;
}

export interface DenialField {
  field_name: string;
  group: DenialFieldGroup;
  required: boolean;
  status: ChecklistItemStatus;
  issue: DenialIssue | null;
  message: string | null;
  extracted_value: string | null;
  normalized_value: string | null;
  confidence: number | null;
  source: DenialSource | null;
  conflicting_values: { value: string; source: DenialSource }[];
  correction: { value: string; corrected_at: string; corrected_by: string } | null;
}

export interface DenialQuote {
  quote: string;
  code: string | null;
  status: ChecklistItemStatus;
  issue: DenialIssue | null;
  confidence: number | null;
  source: DenialSource;
}

export type DenialWarning = "MEMBER_NUMBER_DIFFERS_FROM_ACCOUNT" | "PAGES_NOT_FULLY_READ" | "TYPE_DIFFERS_FROM_SELECTION";

export interface DenialSummary {
  denial_id: string;
  document_id: string;
  original_filename: string;
  chosen_type: DenialChosenType;
  notice_type: DenialNoticeType | null;
  status: DenialStatus;
  stage: JobStage | null;
  reference_number: string | null;
  notice_date: string | null;
  support_case: { case_id: string; case_number: string; status: CaseStatus } | null;
  /** The latest explanation, without its text; null when none was written. */
  explanation_state: {
    status: "READY" | "LIMITED" | "NEEDS_REVIEW";
    language: Language;
    languages: Language[];
    human_review: "NOT_NEEDED" | "RECOMMENDED";
    created_at: string;
  } | null;
  created_at: string;
  updated_at: string;
  last_activity_at: string;
  data_environment: DataEnvironment;
}

export interface DenialPage {
  items: DenialSummary[];
  next_cursor: string | null;
}

export interface DenialDetail extends DenialSummary {
  error_detail: string | null;
  classification: {
    status: "DETECTED" | "NEEDS_CONFIRMATION" | "NOT_DENIAL";
    notice_type: DenialNoticeType;
    confidence: number;
    evidence: string[];
    confirmed_notice_type: DenialNoticeType | null;
  } | null;
  confirmed_at: string | null;
  fields: DenialField[];
  statements: Record<
    "reasons" | "unmatched_reason_codes" | "missing_documents" | "information_requests" | "appeal_instructions" | "contact",
    DenialQuote[]
  >;
  warnings: DenialWarning[];
  unreadable_pages: number[];
  related_documents: { document_id: string; filename: string; fully_readable: boolean; compared_field_count: number; added_at: string }[];
  processing_history: {
    job_id: string; status: JobStatus; stage: JobStage | null; error_code: string | null; error_detail: string | null;
    pages_text_layer: number; pages_ocr: number; created_at: string; completed_at: string | null;
  }[];
  can_edit: boolean;
}

// Phase 6: human review (backend app/schemas/denial_review.py).
export type ReviewScope = "queue" | "assigned" | "all";
export type ReviewTrigger =
  | "REASON_UNCLEAR" | "EXTRACTION_UNRELIABLE" | "FIELDS_CONFLICT" | "POLICY_NOT_FOUND" | "POLICY_CONFLICT" | "EVIDENCE_OUTDATED"
  | "CUSTOMER_DISPUTES" | "VALIDATION_FAILED" | "TRANSLATION_UNCERTAIN" | "PERSON_REQUESTED" | "DECISION_REQUESTED";
export type FindingKind = "FIELD_CONFIRMED" | "FIELD_CORRECTED" | "FIELD_NOT_IN_NOTICE";

export interface DenialFinding {
  entry_id: string;
  field_name: string;
  kind: FindingKind;
  original_value: string | null;
  reviewed_value: string | null;
  reason: string | null;
  source_page: number | null;
  source_quote: string | null;
  evidence_check: "FOUND_ON_PAGE" | "NOT_MACHINE_READABLE" | null;
  reviewed_by: string;
  reviewed_at: string;
  is_current: boolean;
}

export interface DenialReviewState {
  denial_id: string;
  case: DenialSummary["support_case"];
  case_version: number | null;
  can_review: boolean;
  triggers: ReviewTrigger[];
  open_points: { field: string; issue: "NEEDS_REVIEW" | "MISSING" }[];
  findings: DenialFinding[];
  information_requests: {
    entry_id: string; items: { kind: "DOCUMENT" | "INFORMATION"; description: string }[]; note: string | null; requested_by: string; requested_at: string;
  }[];
  explanations: {
    entry_id: string; language: Language; text: string; value_check: "VALUES_IN_SOURCES" | "VALUES_CONFIRMED_BY_REVIEWER";
    written_by: string; written_at: string; is_current: boolean;
  }[];
  data_environment: DataEnvironment;
}

export interface ReviewQueueRow {
  case_id: string;
  case_number: string;
  case_status: CaseStatus;
  denial_id: string;
  member_reference: string | null;
  notice_type: DenialNoticeType | null;
  reason_category: string | null;
  original_reason: string | null;
  appeal_deadline: string | null;
  content_withheld: boolean;
  extraction_status: "NOT_READ" | "IN_PROGRESS" | "FAILED" | "PARTLY_READ" | "CONFLICTING_VALUES" | "DETAILS_MISSING" | "COMPLETE";
  evidence_status: string | null;
  explanation_status: "READY" | "LIMITED" | "NEEDS_REVIEW" | null;
  triggers: ReviewTrigger[];
  assigned_to: string | null;
  created_at: string;
  updated_at: string;
}

export interface DenialReviewQueue {
  items: ReviewQueueRow[];
  total: number;
  data_environment: DataEnvironment;
}

export interface FieldReviewInput {
  case_version: number;
  job_id: string;
  field_name: string;
  kind: FindingKind;
  value?: string;
  reason?: string;
  source_page?: number;
  source_quote?: string;
}

// Phase 4: explanations, questions and hand-off (backend app/schemas/denial_explanation.py).
export type ExplanationBasis = "NOTICE" | "POLICY" | "RECORD" | "INFERRED" | "UNAVAILABLE" | "NEEDS_VERIFICATION" | "GUIDANCE";
export type ExplanationMethod = "FIXED_TEXT" | "LANGUAGE_MODEL_REWORDED" | "FIXED_TEXT_MODEL_UNAVAILABLE";
export interface DenialCaseLink {
  case: { case_id: string; case_number: string; status: CaseStatus };
  already_open: boolean;
}

export type RequestedReason =
  | "REASON_UNCLEAR" | "POLICY_NOT_IDENTIFIED" | "EVIDENCE_CONFLICTS" | "DOCUMENT_UNREADABLE"
  | "CUSTOMER_DISPUTES_REASON" | "DECISION_REQUESTED" | "PROFESSIONAL_ADVICE" | "PERSON_REQUESTED";

export interface ExplanationSentence {
  sentence_id: string;
  text: string;
  basis: ExplanationBasis;
  source_ids: string[];
  original_text: string | null;
  wording: "FIXED" | "LANGUAGE_MODEL";
}

export interface ExplanationSource {
  source_id: string;
  kind: string;
  title: string;
  document_id: string | null;
  document_type: string | null;
  page_number: number | null;
  section: string | null;
  version: string | null;
  policy_identifier: string | null;
  applicability_status: string | null;
  traceability: "PAGE" | "SECTION_ONLY" | "RECORD";
  supporting_text: string;
  opens_in: "UPLOADED_DOCUMENT" | "PLAN_DOCUMENT" | null;
}

/** A plan document that a notice's explanation or answers cite, opened from the citation. */
export interface CitedDocument {
  document_id: string;
  title: string;
  version: string;
  document_type: string;
  effective_date: string | null;
  expiration_date: string | null;
  policy_identifier: string | null;
  is_latest_version: boolean;
  sections: { heading: string | null; page: number | null; text: string; chunk_ids: string[] }[];
  data_environment: DataEnvironment;
}

export interface DenialExplanation {
  explanation_id: string;
  denial_id: string;
  denial_document_id: string;
  package_id: string;
  language: Language;
  status: "READY" | "LIMITED" | "NEEDS_REVIEW";
  evidence_status: string;
  generation_method: ExplanationMethod;
  validation: {
    status: "PASSED" | "PASSED_WITH_REMOVALS" | "FAILED";
    sentences_checked: number;
    problems: string[];
    sources: { in_file: number; in_stored_text: number; from_records: number; not_found: number };
  };
  human_review: "NOT_NEEDED" | "RECOMMENDED" | "REQUESTED";
  summary: ExplanationSentence[];
  sections: { key: "happened" | "why" | "means" | "missing" | "next" | "important"; title: string; sentences: ExplanationSentence[] }[];
  sources: ExplanationSource[];
  escalation: {
    recommended: boolean;
    reasons: string[];
    denial_document_id: string;
    evidence_status: string;
    missing_information: string[];
    source_ids: string[];
    support_category: string;
    support_case: { case_id: string; case_number: string; status: CaseStatus } | null;
  };
  suggested_questions: string[];
  is_current: boolean;
  records_withheld: boolean;
  created_at: string;
  data_environment: DataEnvironment;
}

export interface NoticeAnswer {
  message_id: string;
  question: string;
  topic: string;
  answer_type: "DOCUMENT_GROUNDED" | "CLARIFICATION" | "INSUFFICIENT_EVIDENCE" | "UNSUPPORTED_REQUEST";
  language: Language;
  sentences: ExplanationSentence[];
  sources: ExplanationSource[];
  generation_method: ExplanationMethod;
  escalation_reason: RequestedReason | null;
  suggested_questions: string[];
  created_at: string;
  data_environment: DataEnvironment;
}

export interface EscalationResult {
  case: { case_id: string; case_number: string; status: CaseStatus };
  already_open: boolean;
  conversation_shared: boolean;
}

/** What the server accepts for an upload (GET /documents/upload-options). */
export interface UploadOptions {
  accepted_types: { mime_type: string; extensions: string[] }[];
  max_bytes: number;
  max_pdf_pages: number;
  max_image_megapixels: number;
  retention_days: number;
  scans_readable: boolean;
}

export interface DenialDetailsUpdate {
  job_id: string;
  corrections?: { field_name: string; value: string }[];
  confirm?: boolean;
  notice_type?: DenialNoticeType;
}
