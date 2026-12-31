// Typed service functions for implemented endpoints; see lib/features.ts for what exists.
import { apiRequest, uploadRequest } from "../lib/api-client";
import {
  isAdminMetrics,
  isAgents,
  isAuditPage,
  isKnowledgeGaps,
  isOperationsReport,
  isCaseHandoff,
  isSimilarCases,
  isSupportOperations,
  isAnalyzeResponse,
  isChecklistDetail,
  isChecklistPage,
  isDenialCaseLink,
  isDenialDetail,
  isDenialExplanation,
  isEscalationResult,
  isNoticeAnswer,
  isNoticeConversation,
  isDenialPage, isDenialReview, isDenialReviewQueue,
  isCitedDocument,
  isUploadOptions,
  isDocumentDetail,
  isReadinessReviewQueue,
  isReviewQueue,
  isReviewQueueItem,
  isDocumentText,
  isDocumentPage,
  isDocumentSummary,
  isRequirementSets,
  isBenefits,
  isCaseDetail,
  isCasePage,
  isChatResponse,
  isClaimDetail,
  isClaimPage,
  isHealth,
  isLogin,
  isManagedUser,
  isManagedUsers,
  isMe,
  isPlanDocumentDetail,
  isPlanDocumentSummaryList,
  isKnowledgeSearchResponse,
  isVersionComparison,
  isVersionedDocuments,
  isSessionDetail,
  isSessionPage,
  isTranslatedAnswer,
  isTranscription,
  isSpeechStatus,
  isAnswerExplanation,
  isDownloadLink,
  isItemExplanation,
  isUserFormOptions,
} from "../lib/validators";
import type {
  ReviewDecision,
  ReviewQueue,
  ReviewQueueItem,
  CreateUserRequest,
  ManagedUser,
  UserFormOptions,
  PlanDocumentDetail,
  PlanDocumentSummary,
  KnowledgeSearchResponse,
  VersionComparison,
  VersionedDocument,
  Language,
  TranslatedAnswer,
  Transcription,
  SpeechStatus,
  AnswerExplanation,
  DownloadLink,
  ItemExplanation,
  AdminMetrics,
  AgentSummary,
  AuditEvent,
  CaseUpdate,
  KnowledgeGaps,
  ChecklistDetail,
  ChecklistSummary,
  DeclaredPurpose,
  DocumentDetail,
  DocumentText,
  DocumentSummary,
  RequirementSetSummary,
  BenefitsResponse,
  CaseDetail,
  CaseHandoff,
  SimilarCases,
  CasePage,
  CaseStatus,
  CreateCaseRequest,
  ChatResponse,
  ClaimDetail,
  ClaimPage,
  ClaimStatus,
  HealthResponse,
  LoginResponse,
  MeResponse,
  SessionDetail,
  SessionSummary,
  ItemReviewDecision,
  ReadinessReviewQueueItem,
  DenialChosenType,
  DenialDetail,
  DenialExplanation,
  EscalationResult,
  NoticeAnswer,
  RequestedReason,
  DenialDetailsUpdate,
  CitedDocument,
  DenialCaseLink,
  DenialPage, DenialReviewQueue, DenialReviewState, FieldReviewInput, ReviewScope,
  UploadOptions,
} from "../types/api";

export const healthService = {
  // /health answers 503 with a degraded body; callers treat that ApiError as "degraded".
  get: (signal?: AbortSignal) => apiRequest<HealthResponse>("/health", { auth: false, signal, validate: isHealth }),
};

export const authService = {
  login: (email: string, password: string, code?: string) =>
    apiRequest<LoginResponse>("/auth/login", { method: "POST", body: { email, password, ...(code ? { code } : {}) }, auth: false, validate: isLogin }),
  me: (signal?: AbortSignal) => apiRequest<MeResponse>("/auth/me", { signal, validate: isMe }),
  logout: () => apiRequest<null>("/auth/logout", { method: "POST", expectEmpty: true }),
};

export const claimsService = {
  list: (params: { status?: ClaimStatus[]; limit?: number; cursor?: string | null }, signal?: AbortSignal) =>
    apiRequest<ClaimPage>("/claims", {
      query: { status: params.status, limit: params.limit, cursor: params.cursor },
      signal,
      validate: isClaimPage,
    }),
  get: (claimNumber: string, signal?: AbortSignal) =>
    apiRequest<ClaimDetail>(`/claims/${encodeURIComponent(claimNumber)}`, { signal, validate: isClaimDetail }),
};

export const benefitsService = {
  get: (planCode: string, benefitCategory?: string, signal?: AbortSignal) =>
    apiRequest<BenefitsResponse>(`/benefits/${encodeURIComponent(planCode)}`, {
      query: { benefit_category: benefitCategory },
      signal,
      validate: isBenefits,
    }),
};

// Phase 4 chat API (doc 06 §3.3).
export const knowledgeService = {
  documents: (signal?: AbortSignal) =>
    apiRequest<PlanDocumentSummary[]>("/knowledge/documents", {
      signal,
      validate: isPlanDocumentSummaryList,
    }),
  document: (documentId: string, signal?: AbortSignal) =>
    apiRequest<PlanDocumentDetail>(`/knowledge/documents/${encodeURIComponent(documentId)}`, {
      signal,
      validate: isPlanDocumentDetail,
    }),
  // IHSA 2.0 Phase 5
  search: (params: { q: string; document_type?: string; as_of?: string; include_superseded?: boolean }, signal?: AbortSignal) =>
    apiRequest<KnowledgeSearchResponse>("/knowledge/search", {
      query: {
        q: params.q,
        document_type: params.document_type || undefined,
        as_of: params.as_of || undefined,
        include_superseded: params.include_superseded ? "true" : undefined,
      },
      signal,
      validate: isKnowledgeSearchResponse,
    }),
  versions: (signal?: AbortSignal) =>
    apiRequest<VersionedDocument[]>("/knowledge/versions", { signal, validate: isVersionedDocuments }),
  compare: (documentKey: string, versions: { from_version?: string; to_version?: string }, signal?: AbortSignal) =>
    apiRequest<VersionComparison>(`/knowledge/versions/${encodeURIComponent(documentKey)}/compare`, {
      query: { from_version: versions.from_version || undefined, to_version: versions.to_version || undefined },
      signal,
      validate: isVersionComparison,
    }),
};

export const chatService = {
  send: (body: { session_id: string | null; client_message_id: string; message: string; language: Language }, signal?: AbortSignal) =>
    apiRequest<ChatResponse>("/chat", { method: "POST", body, signal, validate: isChatResponse, timeoutMs: 75_000 }),
  sessions: (signal?: AbortSignal) =>
    apiRequest<{ items: SessionSummary[]; next_cursor: string | null }>("/chat/sessions", { query: { limit: 20 }, signal, validate: isSessionPage }),
  session: (sessionId: string, signal?: AbortSignal) =>
    apiRequest<SessionDetail>(`/chat/sessions/${encodeURIComponent(sessionId)}`, { signal, validate: isSessionDetail }),
  /** IHSA 2.0 Phase 12: whether voice input is available here, and its limits. */
  speechStatus: (signal?: AbortSignal) => apiRequest<SpeechStatus>("/chat/speech", { signal, validate: isSpeechStatus }),
  /** IHSA 2.0 Phase 12: a short recording turned into text on the server (not stored, not sent anywhere else). */
  transcribe: (audio: Blob, language: Language, signal?: AbortSignal) => {
    const form = new FormData();
    const ext = audio.type.includes("ogg") ? "ogg" : audio.type.includes("mp4") ? "m4a" : audio.type.includes("wav") ? "wav" : "webm";
    form.append("file", audio, `voice.${ext}`);
    form.append("language", language);
    return apiRequest<Transcription>("/chat/transcriptions", { method: "POST", body: form, signal, validate: isTranscription, timeoutMs: 90_000 });
  },
  /** One of my answers in another language, without asking again. */
  translate: (messageId: string, language: Language) =>
    apiRequest<TranslatedAnswer>(`/chat/messages/${encodeURIComponent(messageId)}/translate`, {
      method: "POST",
      body: { language },
      validate: isTranslatedAnswer,
      timeoutMs: 75_000,
    }),
  /** IHSA 2.0 Phase 10: why one of my answers says what it says (steps, searches, evidence). */
  explain: (messageId: string, signal?: AbortSignal) =>
    apiRequest<AnswerExplanation>(`/chat/messages/${encodeURIComponent(messageId)}/explanation`, { signal, validate: isAnswerExplanation }),
  /** FR-034: rate one of my assistant answers; re-rating replaces the earlier rating. */
  feedback: (messageId: string, rating: "HELPFUL" | "NOT_HELPFUL") =>
    apiRequest<{ message_id: string; rating: string; updated_at: string }>(
      `/chat/messages/${encodeURIComponent(messageId)}/feedback`,
      {
        method: "POST",
        body: { rating },
        validate: (v): v is { message_id: string; rating: string; updated_at: string } =>
          typeof v === "object" && v !== null && (v as { rating?: unknown }).rating === rating,
      },
    ),
};

// Phase 5 support cases (doc 06 §3.8). Creation is always a user-confirmed request carrying an
// Idempotency-Key; retrying with the same key returns the same case instead of a duplicate.
export const supportCasesService = {
  create: (body: CreateCaseRequest, idempotencyKey: string) =>
    apiRequest<CaseDetail>("/support-cases", {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
      validate: isCaseDetail,
    }),
  list: (
    params: {
      scope?: "mine" | "queue" | "assigned" | "all";
      status?: CaseStatus[];
      category?: string;
      case_number?: string;
      cursor?: string | null;
      limit?: number;
    },
    signal?: AbortSignal,
  ) =>
    apiRequest<CasePage>("/support-cases", {
      query: {
        scope: params.scope,
        status: params.status,
        category: params.category,
        case_number: params.case_number,
        cursor: params.cursor,
        limit: params.limit ?? 20,
      },
      signal,
      validate: isCasePage,
    }),
  /** Validated by the backend lifecycle rules; `version` makes a stale or repeated request fail with 409. */
  update: (caseId: string, body: CaseUpdate) =>
    apiRequest<CaseDetail>(`/support-cases/${encodeURIComponent(caseId)}`, { method: "PATCH", body, validate: isCaseDetail }),
  get: (caseId: string, signal?: AbortSignal) =>
    apiRequest<CaseDetail>(`/support-cases/${encodeURIComponent(caseId)}`, { signal, validate: isCaseDetail }),
  /** IHSA 2.0 Phase 9: source-linked summary for the assigned agent. */
  handoff: (caseId: string, signal?: AbortSignal) =>
    apiRequest<CaseHandoff>(`/support-cases/${encodeURIComponent(caseId)}/handoff`, { signal, validate: isCaseHandoff }),
  /** IHSA 2.0 Phase 9: possibly related cases among those the caller can already see (staff, read-only). */
  similar: (caseId: string, signal?: AbortSignal) =>
    apiRequest<SimilarCases>(`/support-cases/${encodeURIComponent(caseId)}/similar`, { signal, validate: isSimilarCases }),
};

// Phase 6 documents (doc 06 §3.6). Upload stores the file only; analysis is a separate request
// whose result is read back by polling GET /documents/{id}.
export const documentsService = {
  upload: (file: File, purpose?: DeclaredPurpose) => {
    const form = new FormData();
    form.append("file", file, file.name);
    if (purpose) form.append("declared_purpose", purpose);
    return apiRequest<DocumentSummary>("/documents", { method: "POST", body: form, validate: isDocumentSummary });
  },
  /** The same upload, reporting the percentage of the file that has been sent. */
  uploadWithProgress: (file: File, purpose: DeclaredPurpose, onProgress: (percent: number) => void, signal?: AbortSignal) => {
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("declared_purpose", purpose);
    return uploadRequest<DocumentSummary>("/documents", form, { onProgress, signal, validate: isDocumentSummary });
  },
  uploadOptions: (signal?: AbortSignal) => apiRequest<UploadOptions>("/documents/upload-options", { signal, validate: isUploadOptions }),
  list: (signal?: AbortSignal) => apiRequest<{ items: DocumentSummary[]; next_cursor: string | null }>("/documents", { signal, validate: isDocumentPage }),
  get: (id: string, signal?: AbortSignal) =>
    apiRequest<DocumentDetail>(`/documents/${encodeURIComponent(id)}`, { signal, validate: isDocumentDetail }),
  // Scanned pages are read again here (the text is never stored), which can take a while on a CPU.
  text: (id: string, signal?: AbortSignal) =>
    apiRequest<DocumentText>(`/documents/${encodeURIComponent(id)}/text`, { signal, validate: isDocumentText, timeoutMs: 150_000 }),
  /** IHSA 2.0 Phase 10: a link that works for a few minutes; the server checks and logs each use. */
  downloadLink: (id: string) =>
    apiRequest<DownloadLink>(`/documents/${encodeURIComponent(id)}/download-link`, { method: "POST", body: {}, validate: isDownloadLink }),
  analyze: (id: string) =>
    apiRequest<{ job_id: string; status: string }>(`/documents/${encodeURIComponent(id)}/analyze`, {
      method: "POST",
      body: {},
      validate: isAnalyzeResponse,
    }),
};

// IHSA 2.0 Phase 3 document review queue: the support agent assigned to a case that links the document
// confirms, corrects or rejects a value the pipeline wasn't sure about. The AI value is never overwritten.
export const documentReviewsService = {
  queue: (status: "OPEN" | "RESOLVED" = "OPEN", signal?: AbortSignal) =>
    apiRequest<ReviewQueue>(`/document-reviews?status=${status}`, { signal, validate: isReviewQueue }),
  decide: (itemId: string, body: { decision: ReviewDecision; reviewer_value?: string | null; note?: string | null }) =>
    apiRequest<ReviewQueueItem>(`/document-reviews/${encodeURIComponent(itemId)}/decision`, {
      method: "POST",
      body,
      validate: isReviewQueueItem,
    }),
};

// Phase 6 readiness (doc 06 §3.7). A checklist is documentation completeness only, never an approval.
export const readinessService = {
  requirementSets: (signal?: AbortSignal) =>
    apiRequest<RequirementSetSummary[]>("/authorization/requirement-sets", { signal, validate: isRequirementSets }),
  create: (body: { procedure_code: string; document_ids: string[]; provider_note?: string | null }) =>
    apiRequest<ChecklistDetail>("/authorization/readiness", { method: "POST", body, validate: isChecklistDetail }),
  list: (signal?: AbortSignal) =>
    apiRequest<{ items: ChecklistSummary[]; next_cursor: string | null }>("/authorization/checklists", { signal, validate: isChecklistPage }),
  get: (id: string, signal?: AbortSignal) =>
    apiRequest<ChecklistDetail>(`/authorization/checklists/${encodeURIComponent(id)}`, { signal, validate: isChecklistDetail }),
  // IHSA 2.0 Phase 4: support reviewers' item checks, stored next to the computed status.
  reviewQueue: (signal?: AbortSignal) =>
    apiRequest<{ items: ReadinessReviewQueueItem[] }>("/authorization/review-queue", { signal, validate: isReadinessReviewQueue }),
  /** IHSA 2.0 Phase 10: the rule behind one item's status and what it found in each document. */
  explainItem: (checklistId: string, requirementCode: string, signal?: AbortSignal) =>
    apiRequest<ItemExplanation>(
      `/authorization/checklists/${encodeURIComponent(checklistId)}/items/${encodeURIComponent(requirementCode)}/explanation`,
      { signal, validate: isItemExplanation },
    ),
  reviewItem: (checklistId: string, requirementCode: string, body: { decision: ItemReviewDecision; note?: string | null }) =>
    apiRequest<ChecklistDetail>(
      `/authorization/checklists/${encodeURIComponent(checklistId)}/items/${encodeURIComponent(requirementCode)}/review`,
      { method: "POST", body, validate: isChecklistDetail },
    ),
};

// Phase 7 administration (doc 06 section 3.9). Read-only views of persisted data.
export const adminService = {
  metrics: (range: { from?: string; to?: string }, signal?: AbortSignal) =>
    apiRequest<AdminMetrics>("/admin/metrics", { query: range, signal, validate: isAdminMetrics }),
  operations: (signal?: AbortSignal) =>
    apiRequest<import("../types/api").OperationsReport>("/admin/operations", { signal, validate: isOperationsReport }),
  supportOperations: (range: { from?: string; to?: string }, signal?: AbortSignal) =>
    apiRequest<import("../types/api").SupportOperations>("/admin/support-operations", {
      query: range,
      signal,
      validate: isSupportOperations,
    }),
  knowledgeGaps: (range: { from?: string; to?: string }, signal?: AbortSignal) =>
    apiRequest<KnowledgeGaps>("/admin/knowledge-gaps", { query: range, signal, validate: isKnowledgeGaps }),
  auditEvents: (
    params: { action?: string; outcome?: string; resource_type?: string; resource_ref?: string; cursor?: string | null },
    signal?: AbortSignal,
  ) =>
    apiRequest<{ items: AuditEvent[]; next_cursor: string | null }>("/admin/audit-events", {
      query: { ...params, limit: 25 },
      signal,
      validate: isAuditPage,
    }),
  agents: (signal?: AbortSignal) => apiRequest<AgentSummary[]>("/admin/support-agents", { signal, validate: isAgents }),
  users: (role: string, signal?: AbortSignal) =>
    apiRequest<ManagedUser[]>("/admin/users", { query: role ? { role } : {}, signal, validate: isManagedUsers }),
  userOptions: (signal?: AbortSignal) =>
    apiRequest<UserFormOptions>("/admin/users/options", {
      signal,
      validate: isUserFormOptions,
    }),
  createUser: (body: CreateUserRequest) =>
    apiRequest<ManagedUser>("/admin/users", {
      method: "POST",
      body,
      validate: isManagedUser,
    }),
};

// Denial notices: what a notice states, its explanation, and questions about it. No endpoint judges a denial.
const denialPath = (id: string, rest = "") => `/denials/${encodeURIComponent(id)}${rest}`;
export const denialsService = {
  create: (documentId: string, denialType: DenialChosenType) =>
    apiRequest<DenialDetail>("/denials", { method: "POST", body: { document_id: documentId, denial_type: denialType }, validate: isDenialDetail }),
  list: (query: { limit?: number; cursor?: string | null } = {}, signal?: AbortSignal) =>
    apiRequest<DenialPage>("/denials", { query, signal, validate: isDenialPage }),
  get: (id: string, signal?: AbortSignal) => apiRequest<DenialDetail>(denialPath(id), { signal, validate: isDenialDetail }),
  details: (id: string, body: DenialDetailsUpdate) =>
    apiRequest<DenialDetail>(denialPath(id, "/details"), { method: "POST", body, validate: isDenialDetail }),
  reprocess: (id: string, treatAsDenial: boolean) =>
    apiRequest<DenialDetail>(denialPath(id, "/reprocess"), { method: "POST", body: { treat_as_denial: treatAsDenial }, validate: isDenialDetail }),
  // The other document is read during this request; a scan can take a while on a CPU.
  addRelated: (id: string, documentId: string) =>
    apiRequest<DenialDetail>(denialPath(id, "/related-documents"), {
      method: "POST", body: { document_id: documentId }, validate: isDenialDetail, timeoutMs: 150_000,
    }),
  removeRelated: (id: string, documentId: string) =>
    apiRequest<DenialDetail>(denialPath(id, `/related-documents/${encodeURIComponent(documentId)}`), { method: "DELETE", validate: isDenialDetail }),
  requestSupport: (id: string, body: { reason: RequestedReason; note?: string }) =>
    apiRequest<DenialCaseLink>(denialPath(id, "/support-case"), { method: "POST", body, validate: isDenialCaseLink }),
  citedDocument: (id: string, documentId: string, signal?: AbortSignal) =>
    apiRequest<CitedDocument>(denialPath(id, `/cited-documents/${encodeURIComponent(documentId)}`), { signal, validate: isCitedDocument }),
  remove: (id: string) => apiRequest<null>(denialPath(id), { method: "DELETE", expectEmpty: true }),
  // Phase 4. Writing one can include a policy search and, if configured, a language model.
  explanation: (id: string, signal?: AbortSignal, language?: Language) =>
    apiRequest<DenialExplanation>(denialPath(id, `/explanation${language ? `?language=${language}` : ""}`), { signal, validate: isDenialExplanation }),
  explain: (id: string, language: Language, regenerate = false) =>
    apiRequest<DenialExplanation>(denialPath(id, "/explanation"), {
      method: "POST", body: { language, regenerate }, validate: isDenialExplanation, timeoutMs: 120_000,
    }),
  questions: (id: string, signal?: AbortSignal) =>
    apiRequest<{ items: NoticeAnswer[] }>(denialPath(id, "/explanation/questions"), { signal, validate: isNoticeConversation }),
  ask: (id: string, message: string, language: Language, clientMessageId: string) =>
    apiRequest<NoticeAnswer>(denialPath(id, "/explanation/questions"), {
      method: "POST", body: { message, language, client_message_id: clientMessageId }, validate: isNoticeAnswer, timeoutMs: 120_000,
    }),
  escalate: (id: string, body: { reason: RequestedReason; note?: string; include_conversation: boolean }) =>
    apiRequest<EscalationResult>(denialPath(id, "/explanation/escalate"), { method: "POST", body, validate: isEscalationResult }),
  // Phase 6: human review.
  reviewQueue: (query: { scope: ReviewScope; limit: number; offset: number }, signal?: AbortSignal) =>
    apiRequest<DenialReviewQueue>("/denial-reviews", { query, signal, validate: isDenialReviewQueue }),
  review: (id: string, signal?: AbortSignal) => apiRequest<DenialReviewState>(denialPath(id, "/review"), { signal, validate: isDenialReview }),
  reviewField: (id: string, body: FieldReviewInput) =>
    apiRequest<DenialReviewState>(denialPath(id, "/review/fields"), { method: "POST", body, validate: isDenialReview }),
  requestInformation: (id: string, body: { case_version: number; items: { kind: "DOCUMENT" | "INFORMATION"; description: string }[]; note?: string }) =>
    apiRequest<DenialReviewState>(denialPath(id, "/review/information-request"), { method: "POST", body, validate: isDenialReview }),
  writeExplanation: (id: string, body: { case_version: number; job_id: string; language: Language; text: string; values_confirmed: boolean }) =>
    apiRequest<DenialReviewState>(denialPath(id, "/review/explanation"), { method: "POST", body, validate: isDenialReview }),
};
