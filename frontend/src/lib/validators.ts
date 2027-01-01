// Lightweight runtime guards for backend responses (no schema library needed for this scope).
import {
  type AdminMetrics,
  type AgentSummary,
  type AuditEvent,
  type KnowledgeGaps,
  CHECKLIST_STATUSES,
  DENIAL_STATUSES,
  type DenialDetail,
  type DenialSummary,
  FIELD_STATUSES,
  JOB_STATUSES,
  READINESS_STATUSES,
  type ChecklistDetail,
  type ChecklistSummary,
  type DocumentDetail,
  type DocumentText,
  type DocumentSummary,
  type RequirementSetSummary,
  type ReviewQueue,
  type ReviewQueueItem,
  CASE_CATEGORIES,
  CASE_STATUSES,
  APPEAL_EVENT_TYPES,
  APPEAL_STATUSES,
  type Appeal,
  type AppealDetail,
  type NotificationList,
  type AppealPage,
  AUTHORIZATION_EVENT_TYPES,
  AUTHORIZATION_STATUSES,
  type Authorization,
  type AuthorizationDetail,
  type AuthorizationPage,
  type MemberAuthorization,
  CLAIM_EVENT_TYPES,
  CLAIM_STATUSES,
  type BenefitsResponse,
  type CaseDetail,
  type CasePage,
  type ChatRecord,
  type ChatResponse,
  type ClaimDetail,
  type ClaimHistory,
  type BillReading,
  type Eligibility,
  type StaffClaim,
  type StaffClaimDetail,
  type StaffClaimPage,
  type ClaimPage,
  type ClaimSummary,
  type HealthResponse,
  type LoginResponse,
  type MeResponse,
  type SessionDetail,
  type SessionSummary,
  ReadinessReviewQueueItem,
} from "../types/api";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
const isStr = (v: unknown): v is string => typeof v === "string";
const isStrOrNull = (v: unknown) => v === null || isStr(v);
const ROLES = ["MEMBER", "PROVIDER", "SUPPORT_AGENT", "CLAIMS_PROCESSOR", "ADMIN"];

export const isHealth = (v: unknown): v is HealthResponse =>
  isObj(v) && (v.status === "ok" || v.status === "degraded") && isObj(v.checks);

export const isLogin = (v: unknown): v is LoginResponse =>
  isObj(v) && isStr(v.access_token) && isObj(v.user) && ROLES.includes(v.user.role as string);

export const isMe = (v: unknown): v is MeResponse =>
  isObj(v) && isStr(v.id) && ROLES.includes(v.role as string) && Array.isArray(v.permissions);

export const isClaimSummary = (v: unknown): v is ClaimSummary =>
  isObj(v) &&
  isStr(v.claim_number) &&
  isStr(v.submission_date) &&
  isStr(v.last_status_change_at) &&
  (CLAIM_STATUSES as readonly string[]).includes(v.status as string) &&
  isStrOrNull(v.provider_name);

export const isClaimDetail = (v: unknown): v is ClaimDetail =>
  isClaimSummary(v) && isObj(v) && isStr(v.member_number) && isStrOrNull(v.status_description);

export const isClaimPage = (v: unknown): v is ClaimPage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isClaimSummary) && isStrOrNull(v.next_cursor);

const isClaimAmounts = (v: unknown) =>
  isObj(v) && [v.billed, v.allowed, v.plan_paid, v.member_responsibility].every(isStrOrNull);
const isClaimEvent = (v: unknown) =>
  isObj(v) && (CLAIM_EVENT_TYPES as readonly string[]).includes(v.event_type as string) && isStr(v.created_at) && isStrOrNull(v.note) &&
  (v.changes === undefined || (Array.isArray(v.changes) && v.changes.every((c) => isObj(c) && isStr(c.field) && isStrOrNull(c.before) && isStrOrNull(c.after))));
const isStaffClaim = (v: unknown): v is StaffClaim =>
  isClaimSummary(v) && isObj(v) && isStr(v.member_number) && isStrOrNull(v.service_name) && isStrOrNull(v.billed_amount) && typeof v.version === "number";

const isRecordChecks = (v: unknown) =>
  Array.isArray(v) && v.every((c) => isObj(c) && isStr(c.label) && typeof c.passed === "boolean" && isStr(c.detail));
const isAttached = (v: unknown) =>
  Array.isArray(v) && v.every((d) => isObj(d) && isStr(d.document_id) && isStr(d.original_filename) && typeof d.size_bytes === "number" && typeof d.available === "boolean");

export const isClaimHistory = (v: unknown): v is ClaimHistory =>
  isObj(v) && isStr(v.claim_number) && typeof v.version === "number" && isStrOrNull(v.service_name) && isStrOrNull(v.prior_auth_number) && isAttached(v.documents) &&
  Array.isArray(v.allowed_actions) && v.allowed_actions.every(isStr) && isClaimAmounts(v.amounts) && Array.isArray(v.events) && v.events.every(isClaimEvent);
export const isStaffClaimPage = (v: unknown): v is StaffClaimPage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isStaffClaim) && typeof v.has_more === "boolean";
export const isStaffClaimDetail = (v: unknown): v is StaffClaimDetail =>
  isStaffClaim(v) && isObj(v) && isStrOrNull(v.status_description) && isStrOrNull(v.prior_auth_number) && isClaimAmounts(v.amounts) &&
  Array.isArray(v.events) && v.events.every(isClaimEvent) &&
  isRecordChecks(v.checks) && isAttached(v.documents) &&
  Array.isArray(v.allowed_actions) && v.allowed_actions.every(isStr);
export const isBillReading = (v: unknown): v is BillReading =>
  isObj(v) && typeof v.readable === "boolean" &&
  [v.member_number, v.service_date, v.service_name, v.billed_amount, v.prior_auth_number].every(isStrOrNull);
export const isEligibility = (v: unknown): v is Eligibility =>
  isObj(v) && isStr(v.member_number) && isStr(v.plan_name) && typeof v.covered === "boolean" && isStrOrNull(v.reason) &&
  Array.isArray(v.services) && v.services.every((s) => isObj(s) && isStr(s.service_name) && typeof s.prior_auth_required === "boolean") &&
  Array.isArray(v.authorizations) && v.authorizations.every((a) => isObj(a) && isStr(a.auth_number) && isStr(a.service_name));

const isAuthorizationBase = (v: unknown): v is Obj =>
  isObj(v) && isStr(v.auth_number) && isStr(v.provider_name) && isStr(v.service_name) && isStr(v.service_date) &&
  AUTHORIZATION_STATUSES.includes(v.status as never) && isStr(v.status_description) && isStrOrNull(v.valid_from) && isStrOrNull(v.valid_to);
const isAuthorizationEvents = (v: unknown) =>
  Array.isArray(v) && v.every((e) => isObj(e) && AUTHORIZATION_EVENT_TYPES.includes(e.event_type as never) && isStrOrNull(e.note) && isStr(e.created_at));
const isAuthorization = (v: unknown): v is Authorization =>
  isAuthorizationBase(v) && isStr(v.member_number) && isStr(v.urgency) && typeof v.version === "number";
export const isAuthorizationPage = (v: unknown): v is AuthorizationPage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isAuthorization) && typeof v.has_more === "boolean";
export const isAuthorizationDetail = (v: unknown): v is AuthorizationDetail =>
  isAuthorization(v) && isObj(v) && isStr(v.justification) && isAuthorizationEvents(v.events) && isRecordChecks(v.checks) &&
  isAttached(v.documents) && Array.isArray(v.allowed_actions) && v.allowed_actions.every(isStr);
export const isMemberAuthorizations = (v: unknown): v is { items: MemberAuthorization[] } =>
  isObj(v) && Array.isArray(v.items) && v.items.every((a) => isAuthorizationBase(a) && isAuthorizationEvents(a.events));

const isAppeal = (v: unknown): v is Appeal =>
  isObj(v) && isStr(v.appeal_number) && isStr(v.claim_number) && (v.filed_by === "MEMBER" || v.filed_by === "PROVIDER") &&
  isStrOrNull(v.service_name) && isStr(v.service_date) && isStrOrNull(v.denial_description) &&
  APPEAL_STATUSES.includes(v.status as never) && isStr(v.status_description) && typeof v.version === "number";
export const isAppealPage = (v: unknown): v is AppealPage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isAppeal) && typeof v.has_more === "boolean";
export const isAppealDetail = (v: unknown): v is AppealDetail =>
  isAppeal(v) && isObj(v) && isStrOrNull(v.reason) && isStrOrNull(v.notice) && isAttached(v.documents) &&
  Array.isArray(v.events) && v.events.every((e) => isObj(e) && APPEAL_EVENT_TYPES.includes(e.event_type as never) && isStrOrNull(e.note) && isStr(e.created_at)) &&
  (v.claim === null || isStaffClaimDetail(v.claim)) && Array.isArray(v.allowed_actions) && v.allowed_actions.every(isStr);
export const isMyAppeals = (v: unknown): v is { items: AppealDetail[] } => isObj(v) && Array.isArray(v.items) && v.items.every(isAppealDetail);

export const isNotificationList = (v: unknown): v is NotificationList =>
  isObj(v) && typeof v.unread_count === "number" && Array.isArray(v.items) &&
  v.items.every((n) => isObj(n) && isStr(n.notification_id) && isStr(n.title) && isStr(n.created_at) && typeof n.read === "boolean" &&
    isStr(n.link) && /^\/(?!\/)/.test(n.link));

export const isBenefits = (v: unknown): v is BenefitsResponse =>
  isObj(v) &&
  isStr(v.plan_code) &&
  isStr(v.plan_name) &&
  Array.isArray(v.benefits) &&
  v.benefits.every((b) => isObj(b) && isStr(b.benefit_category) && isStr(b.service_name) && typeof b.prior_auth_required === "boolean");

const isCitation = (v: unknown) =>
  isObj(v) && isStr(v.marker) && isStr(v.document_title) && isStr(v.document_version) && isStr(v.excerpt);

const isRequirementItem = (v: unknown) =>
  isObj(v) &&
  isStr(v.requirement_code) &&
  isStr(v.description) &&
  typeof v.is_mandatory === "boolean" &&
  (v.source === null || (isObj(v.source) && isStr(v.source.document_title) && isStr(v.source.excerpt)));

const RECORD_DATA: Record<ChatRecord["kind"], (d: Obj) => boolean> = {
  claims: (d) => Array.isArray(d.claims) && d.claims.every(isClaimSummary),
  plan_benefits: (d) => isBenefits(d),
  requirements: (d) => isStr(d.procedure_code) && isStr(d.disclaimer) && Array.isArray(d.requirements) && d.requirements.every(isRequirementItem),
  support_case_proposal: (d) =>
    (CASE_CATEGORIES as readonly string[]).includes(d.category as string) && isStr(d.summary) && isStr(d.idempotency_key),
  suggestions: (d) => Array.isArray(d.options) && d.options.every((o) => isObj(o) && isStr(o.message) && isObj(o.label)),
  document_sources: (d) =>
    Array.isArray(d.sources) &&
    d.sources.every((s) => isObj(s) && isStr(s.marker) && isStr(s.filename) && isStr(s.excerpt) && typeof s.page === "number"),
  translations: (d) => isObj(d),
};

export const isChatRecord = (v: unknown): v is ChatRecord =>
  isObj(v) && isStr(v.kind) && v.kind in RECORD_DATA && isObj(v.data) && RECORD_DATA[v.kind as ChatRecord["kind"]](v.data);

const isToolExecution = (v: unknown) => isObj(v) && isStr(v.tool_name) && isStr(v.result_status) && isStr(v.summary);

// Older stored messages may predate tools; absent lists are treated as empty, malformed ones are rejected.
const optionalList = (v: unknown, item: (x: unknown) => boolean) => v === undefined || (Array.isArray(v) && v.every(item));

export const isChatResponse = (v: unknown): v is ChatResponse =>
  isObj(v) &&
  optionalList(v.records, isChatRecord) &&
  optionalList(v.tool_executions, isToolExecution) &&
  isStr(v.session_id) &&
  isStr(v.message_id) &&
  isStr(v.answer_text) &&
  isStr(v.answer_type) &&
  isStr(v.evidence_status) &&
  Array.isArray(v.citations) &&
  v.citations.every(isCitation) &&
  Array.isArray(v.proposed_actions) &&
  isObj(v.escalation);

export const isSessionPage = (v: unknown): v is { items: SessionSummary[]; next_cursor: string | null } =>
  isObj(v) &&
  Array.isArray(v.items) &&
  v.items.every((s) => isObj(s) && isStr(s.session_id) && isStr(s.title)) &&
  isStrOrNull(v.next_cursor ?? null);

export const isSessionDetail = (v: unknown): v is SessionDetail =>
  isObj(v) &&
  isStr(v.session_id) &&
  Array.isArray(v.messages) &&
  v.messages.every(
    (m) =>
      isObj(m) &&
      (m.sender === "USER" || m.sender === "ASSISTANT") &&
      isStr(m.content) &&
      optionalList(m.records, isChatRecord) &&
      optionalList(m.tool_executions, isToolExecution),
  );

const isCaseSummary = (v: unknown) =>
  isObj(v) &&
  isStr(v.case_id) &&
  isStr(v.case_number) &&
  /^CASE-\d{4}-\d{6}$/.test(v.case_number) &&
  (CASE_STATUSES as readonly string[]).includes(v.status as string) &&
  (CASE_CATEGORIES as readonly string[]).includes(v.category as string);

export const isCaseDetail = (v: unknown): v is CaseDetail =>
  isCaseSummary(v) && isObj(v) && isStr(v.summary) && Array.isArray(v.events);

export const isCasePage = (v: unknown): v is CasePage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isCaseSummary) && isStrOrNull(v.next_cursor ?? null);

// --- Phase 6 documents and readiness ---------------------------------------------------------
const inList = (list: readonly string[], v: unknown) => list.includes(v as string);
const isJob = (v: unknown) =>
  isObj(v) && isStr(v.job_id) && inList(JOB_STATUSES, v.status) && isStrOrNull(v.error_code) && isStrOrNull(v.error_detail);
const isField = (v: unknown) =>
  isObj(v) && isStr(v.field_name) && inList(FIELD_STATUSES, v.validation_status) && isStrOrNull(v.raw_value) && isStrOrNull(v.normalized_value);
const isJobDetail = (v: unknown) =>
  isJob(v) && isObj(v) && Array.isArray(v.fields) && v.fields.every(isField) && Array.isArray(v.pages) && Array.isArray(v.warnings);

export const isDocumentSummary = (v: unknown): v is DocumentSummary =>
  isObj(v) && isStr(v.document_id) && isStr(v.original_filename) && typeof v.page_count === "number" &&
  (v.latest_job === null || isJob(v.latest_job));

export const isDocumentDetail = (v: unknown): v is DocumentDetail =>
  isObj(v) && isStr(v.document_id) && isStr(v.original_filename) && (v.latest_job === null || isJobDetail(v.latest_job));

export const isDocumentText = (v: unknown): v is DocumentText =>
  isObj(v) && isStr(v.document_id) && Array.isArray(v.pages);

export const isDocumentPage = (v: unknown): v is { items: DocumentSummary[]; next_cursor: string | null } =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isDocumentSummary) && isStrOrNull(v.next_cursor ?? null);

const REVIEW_TYPES = ["FIELD", "DOCUMENT_TYPE", "QUALITY"] as const;
const isReviewItem = (v: unknown) =>
  isObj(v) && isStr(v.item_id) && isStr(v.document_id) && inList(REVIEW_TYPES, v.item_type) && isStr(v.field_name) &&
  inList(["OPEN", "RESOLVED"], v.status) && isStrOrNull(v.ai_value);

export const isReviewQueueItem = (v: unknown): v is ReviewQueueItem =>
  isReviewItem(v) && isObj(v) && isStr(v.filename) && Array.isArray(v.case_numbers);

export const isReviewQueue = (v: unknown): v is ReviewQueue =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isReviewQueueItem) && typeof v.open_count === "number";

export const isAnalyzeResponse = (v: unknown): v is { job_id: string; status: string } =>
  isObj(v) && isStr(v.job_id) && inList(JOB_STATUSES, v.status);

const isCounts = (v: unknown) => isObj(v) && CHECKLIST_STATUSES.every((s) => typeof v[s] === "number");

const isChecklistSummary = (v: unknown): v is ChecklistSummary =>
  isObj(v) && isStr(v.checklist_id) && isStr(v.procedure_code) && inList(READINESS_STATUSES, v.readiness_status) && isCounts(v.counts);

export const isReadinessReviewQueue = (v: unknown): v is { items: ReadinessReviewQueueItem[] } =>
  isObj(v) &&
  Array.isArray(v.items) &&
  v.items.every((i) => isObj(i) && isStr(i.checklist_id) && isStr(i.requirement_code) && inList(CHECKLIST_STATUSES, i.item_status));

export const isChecklistDetail = (v: unknown): v is ChecklistDetail => {
  if (!isChecklistSummary(v) || !isObj(v) || !Array.isArray(v.items) || !isStr(v.reviewer_summary) || !isStr(v.disclaimer)) return false;
  const items = v.items as unknown[];
  if (!items.every((i) => isObj(i) && isStr(i.requirement_code) && inList(CHECKLIST_STATUSES, i.item_status) && isStr(i.explanation))) {
    return false;
  }
  // The displayed counts must agree with the items they summarize; a mismatch is rejected, not shown.
  const counts = v.counts as Record<string, number>;
  return CHECKLIST_STATUSES.every((s) => items.filter((i) => (i as Obj).item_status === s).length === counts[s]);
};

export const isChecklistPage = (v: unknown): v is { items: ChecklistSummary[]; next_cursor: string | null } =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isChecklistSummary) && isStrOrNull(v.next_cursor ?? null);

export const isRequirementSets = (v: unknown): v is RequirementSetSummary[] =>
  Array.isArray(v) && v.every((s) => isObj(s) && isStr(s.procedure_code) && isStr(s.display_name) && isStr(s.version));

// --- Phase 7 administration -------------------------------------------------------------------
const isCounted = (v: unknown) => isObj(v) && Object.values(v).every((n) => typeof n === "number");

export const isAdminMetrics = (v: unknown): v is AdminMetrics =>
  isObj(v) && isObj(v.period) && isObj(v.cases) && isObj(v.chat) && isObj(v.documents) && isObj(v.readiness) &&
  typeof v.cases.created === "number" && isCounted(v.cases.created_by_status) && isCounted(v.cases.current_by_status) &&
  Array.isArray(v.cases.created_per_day) && isCounted(v.chat.by_evidence_status) && Array.isArray(v.unavailable);

// IHSA 2.0 Phase 6
export const isOperationsReport = (v: unknown): v is import("../types/api").OperationsReport =>
  isObj(v) && isObj(v.queue) && isCounted(v.queue.counts) && Array.isArray(v.queue.dead_jobs) && Array.isArray(v.workers) &&
  isObj(v.documents) && isCounted(v.documents.scan_status) && Array.isArray(v.documents.quarantined) &&
  isObj(v.assistant) && typeof v.assistant.answers_24h === "number" && Array.isArray(v.http) &&
  isObj(v.audit_chain) && typeof v.audit_chain.ok === "boolean" && Array.isArray(v.audit_chain.problems) &&
  Array.isArray(v.alerts) && v.alerts.every((a) => isObj(a) && isStr(a.kind) && isStr(a.message) && isStr(a.severity));

export const isKnowledgeGaps = (v: unknown): v is KnowledgeGaps =>
  isObj(v) && Array.isArray(v.items) && Array.isArray(v.by_intent) && Array.isArray(v.tool_failures) &&
  typeof v.suppressed_topics === "number";

export const isAuditPage = (v: unknown): v is { items: AuditEvent[]; next_cursor: string | null } =>
  isObj(v) && Array.isArray(v.items) &&
  v.items.every((e) => isObj(e) && typeof e.id === "number" && isStr(e.action) && ["SUCCESS", "DENIED", "FAILURE"].includes(e.outcome as string)) &&
  isStrOrNull(v.next_cursor ?? null);

export const isAgents = (v: unknown): v is AgentSummary[] =>
  Array.isArray(v) && v.every((a) => isObj(a) && isStr(a.id) && isStr(a.display_name) && typeof a.open_assigned_count === "number");

export const isPlanDocumentSummaryList = (v: unknown): v is import("../types/api").PlanDocumentSummary[] =>
  Array.isArray(v) && v.every((d) => isObj(d) && isStr(d.document_id) && isStr(d.title) && isStr(d.version));

export const isPlanDocumentDetail = (v: unknown): v is import("../types/api").PlanDocumentDetail =>
  isObj(v) && isStr(v.document_id) && isStr(v.title) && Array.isArray(v.sections);

export const isKnowledgeSearchResponse = (v: unknown): v is import("../types/api").KnowledgeSearchResponse =>
  isObj(v) && isStr(v.query) && Array.isArray(v.search_wording_changes) && Array.isArray(v.hits) &&
  v.hits.every((h) => isObj(h) && isStr(h.document_id) && isStr(h.title) && isStr(h.version) && isStr(h.excerpt) &&
    typeof h.in_effect === "boolean" && typeof h.superseded === "boolean");

export const isVersionedDocuments = (v: unknown): v is import("../types/api").VersionedDocument[] =>
  Array.isArray(v) && v.every((d) => isObj(d) && isStr(d.document_key) && isStr(d.title) && Array.isArray(d.versions));

export const isVersionComparison = (v: unknown): v is import("../types/api").VersionComparison =>
  isObj(v) && isStr(v.document_key) && isObj(v.from_version) && isObj(v.to_version) && Array.isArray(v.sections) &&
  Array.isArray(v.requirements) && typeof v.checklists_on_from_version === "number" && isStr(v.note);

const LANGS = ["en", "hi", "te"];
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const isTranscription = (v: unknown): v is import("../types/api").Transcription =>
  isObj(v) && isStr(v.text) && LANGS.includes(v.language as string) && isNum(v.audio_ms) && isNum(v.processing_ms) && isStr(v.engine);
export const isSpeechStatus = (v: unknown): v is import("../types/api").SpeechStatus =>
  isObj(v) && typeof v.available === "boolean" && isStr(v.engine) && Array.isArray(v.languages) &&
  v.languages.every((l) => LANGS.includes(l as string)) && isNum(v.max_seconds) && isNum(v.max_audio_bytes);
export const isTranslatedAnswer = (v: unknown): v is import("../types/api").TranslatedAnswer =>
  isObj(v) && isStr(v.message_id) && isStr(v.language) && isStr(v.text) && typeof v.complete === "boolean";

export const isManagedUser = (v: unknown): v is import("../types/api").ManagedUser =>
  isObj(v) && isStr(v.id) && isStr(v.email) && isStr(v.display_name) && isStr(v.role);

export const isTemporaryPassword = (v: unknown): v is import("../types/api").TemporaryPassword =>
  isObj(v) && isStr(v.temporary_password) && isStr(v.expires_at);

export const isTwoStepSetup = (v: unknown): v is import("../types/api").TwoStepSetup =>
  isObj(v) && isStr(v.secret) && Array.isArray(v.qr_rows) && v.qr_rows.every((r) => isStr(r) && /^[01]+$/.test(r));

export const isTwoStepEnabled = (v: unknown): v is import("../types/api").TwoStepEnabled =>
  isObj(v) && Array.isArray(v.recovery_codes) && v.recovery_codes.every(isStr) && isLogin(v.session);

export const isManagedUsers = (v: unknown): v is import("../types/api").ManagedUser[] =>
  Array.isArray(v) && v.every(isManagedUser);

export const isUserFormOptions = (v: unknown): v is import("../types/api").UserFormOptions =>
  isObj(v) && Array.isArray(v.plans) && Array.isArray(v.organizations);
// IHSA 2.0 Phase 9
export const isCaseHandoff = (v: unknown): v is import("../types/api").CaseHandoff =>
  isObj(v) && isStr(v.case_number) && v.method === "TEMPLATE_FROM_RECORDS" && Array.isArray(v.sections) &&
  v.sections.every((s) => isObj(s) && isStr(s.heading) && Array.isArray(s.statements) &&
    s.statements.every((st) => isObj(st) && isStr(st.text) && Array.isArray(st.sources) && st.sources.length > 0));

export const isSimilarCases = (v: unknown): v is import("../types/api").SimilarCases =>
  isObj(v) && isStr(v.case_number) && isStr(v.note) && Array.isArray(v.items) &&
  v.items.every((i) => isObj(i) && isStr(i.case_number) && typeof i.score === "number" && Array.isArray(i.reasons));

export const isSupportOperations = (v: unknown): v is import("../types/api").SupportOperations =>
  isObj(v) && isObj(v.backlog) && isObj(v.backlog.by_age) && Array.isArray(v.workload) && isObj(v.timing) &&
  isObj(v.documents) && isObj(v.denial_notices) && isObj(v.rework) && Array.isArray(v.limitations);

// IHSA 2.0 Phase 10: explanations.
export const isAnswerExplanation = (v: unknown): v is import("../types/api").AnswerExplanation =>
  isObj(v) && isStr(v.message_id) && Array.isArray(v.steps) && Array.isArray(v.searches) &&
  typeof v.search_recorded === "boolean" && Array.isArray(v.citations) && Array.isArray(v.limits) &&
  (v.searches as unknown[]).every((s) => isObj(s) && isStr(s.decision) && Array.isArray(s.passages));

export const isItemExplanation = (v: unknown): v is import("../types/api").ItemExplanation =>
  isObj(v) && isStr(v.requirement_code) && isStr(v.rule_text) && isStr(v.item_status) && isObj(v.status_conditions) &&
  Array.isArray(v.findings) && Array.isArray(v.links) && Array.isArray(v.limits);

export const isDownloadLink = (v: unknown): v is import("../types/api").DownloadLink =>
  isObj(v) && isStr(v.document_id) && isStr(v.url) && v.url.startsWith("/api/v1/documents/download/") &&
  isStr(v.expires_at) && typeof v.expires_in_seconds === "number";

// --- Denial notices ---------------------------------------------------------------------------
const isDenialSummary = (v: unknown): v is DenialSummary =>
  isObj(v) && isStr(v.denial_id) && isStr(v.document_id) && isStr(v.original_filename) && inList(DENIAL_STATUSES, v.status);

const isDenialField = (v: unknown) =>
  isObj(v) && isStr(v.field_name) && inList(CHECKLIST_STATUSES, v.status) && isStrOrNull(v.extracted_value) && Array.isArray(v.conflicting_values);

export const isDenialDetail = (v: unknown): v is DenialDetail =>
  isDenialSummary(v) && isObj(v) && Array.isArray(v.fields) && v.fields.every(isDenialField) && isObj(v.statements) &&
  ["reasons", "unmatched_reason_codes", "missing_documents", "information_requests", "appeal_instructions", "contact"].every((k) =>
    Array.isArray((v.statements as Obj)[k])) &&
  Array.isArray(v.warnings) && Array.isArray(v.unreadable_pages) && Array.isArray(v.related_documents) && Array.isArray(v.processing_history);

export const isDenialPage = (v: unknown): v is import("../types/api").DenialPage =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isDenialSummary);

export const isUploadOptions = (v: unknown): v is import("../types/api").UploadOptions =>
  isObj(v) && typeof v.max_bytes === "number" && typeof v.max_pdf_pages === "number" && typeof v.scans_readable === "boolean" &&
  Array.isArray(v.accepted_types) && v.accepted_types.every((t) => isObj(t) && isStr(t.mime_type) && Array.isArray(t.extensions));

export const isCitedDocument = (v: unknown): v is import("../types/api").CitedDocument =>
  isObj(v) && isStr(v.document_id) && isStr(v.title) && isStr(v.version) && Array.isArray(v.sections) &&
  v.sections.every((s) => isObj(s) && isStr(s.text));

const isSentence = (v: unknown) =>
  isObj(v) && isStr(v.sentence_id) && isStr(v.text) && isStr(v.basis) && Array.isArray(v.source_ids) && isStrOrNull(v.original_text);
const isSource = (v: unknown) => isObj(v) && isStr(v.source_id) && isStr(v.title) && isStr(v.supporting_text);

export const isDenialExplanation = (v: unknown): v is import("../types/api").DenialExplanation =>
  isObj(v) && isStr(v.explanation_id) && isStr(v.language) && isStr(v.status) && isStr(v.human_review) && isObj(v.validation) &&
  Array.isArray(v.summary) && v.summary.every(isSentence) && Array.isArray(v.sections) &&
  v.sections.every((s) => isObj(s) && isStr(s.key) && isStr(s.title) && Array.isArray(s.sentences) && s.sentences.every(isSentence)) &&
  Array.isArray(v.sources) && v.sources.every(isSource) && isObj(v.escalation) && Array.isArray(v.suggested_questions) &&
  typeof v.is_current === "boolean";

export const isNoticeAnswer = (v: unknown): v is import("../types/api").NoticeAnswer =>
  isObj(v) && isStr(v.message_id) && isStr(v.question) && isStr(v.answer_type) && Array.isArray(v.sentences) &&
  v.sentences.every(isSentence) && Array.isArray(v.sources) && v.sources.every(isSource) && Array.isArray(v.suggested_questions);

export const isNoticeConversation = (v: unknown): v is { items: import("../types/api").NoticeAnswer[] } =>
  isObj(v) && Array.isArray(v.items) && v.items.every(isNoticeAnswer);

export const isEscalationResult = (v: unknown): v is import("../types/api").EscalationResult =>
  isObj(v) && isObj(v.case) && isStr(v.case.case_number) && typeof v.already_open === "boolean" && typeof v.conversation_shared === "boolean";

export const isDenialReview = (v: unknown): v is import("../types/api").DenialReviewState =>
  isObj(v) && isStr(v.denial_id) && typeof v.can_review === "boolean" &&
  ["triggers", "open_points", "findings", "information_requests", "explanations"].every((k) => Array.isArray(v[k]));

export const isDenialReviewQueue = (v: unknown): v is import("../types/api").DenialReviewQueue =>
  isObj(v) && typeof v.total === "number" && Array.isArray(v.items) &&
  v.items.every((i) => isObj(i) && isStr(i.case_id) && isStr(i.case_number) && isStr(i.denial_id) && Array.isArray(i.triggers));

export const isDenialCaseLink = (v: unknown): v is import("../types/api").DenialCaseLink =>
  isObj(v) && isObj(v.case) && isStr(v.case.case_number) && typeof v.already_open === "boolean";
