// Domain status → badge mappings (values from doc 02 §3).
import type { AppealStatus, AuthorizationStatus, ChecklistItemStatus, EvidenceLinkRole, ItemReviewDecision, QualityStatus, ClaimStatus, EvidenceStatus, FieldValidationStatus, JobStatus, ReadinessStatus, ScanStatus } from "../types/api";
import { StatusBadge, type BadgeTone } from "./ui";

type Meta = { label: string; tone: BadgeTone; icon: string; help?: string };

export const CLAIM_STATUS_META: Record<ClaimStatus, Meta> = {
  RECEIVED: { label: "Received", tone: "info", icon: "●", help: "The claim was received and is waiting to be processed." },
  UNDER_PROCESSING: { label: "Under processing", tone: "info", icon: "◐", help: "The claim is being processed." },
  PENDING_INFORMATION: { label: "Pending information", tone: "warning", icon: "⚠", help: "More information is needed before processing can continue." },
  PROCESSED_PAID: { label: "Processed – paid", tone: "success", icon: "✔", help: "Processing finished and payment was issued." },
  PROCESSED_DENIED: { label: "Processed – denied", tone: "danger", icon: "✖", help: "Processing finished and the claim was not paid." },
  CANCELLED: { label: "Cancelled", tone: "neutral", icon: "–", help: "The claim was cancelled before a decision. Nothing was paid or denied." },
};

export const AUTHORIZATION_STATUS_META: Record<AuthorizationStatus, Meta> = {
  SUBMITTED: { label: "Submitted", tone: "info", icon: "●", help: "The request was received and is waiting for review." },
  IN_REVIEW: { label: "In review", tone: "info", icon: "◐", help: "The insurer is reviewing the request." },
  PENDING_INFORMATION: { label: "Pending information", tone: "warning", icon: "⚠", help: "The insurer needs more information." },
  APPROVED: { label: "Approved", tone: "success", icon: "✔", help: "The insurer approved the service for the dates shown." },
  DENIED: { label: "Denied", tone: "danger", icon: "✖", help: "The insurer did not approve the service." },
  CANCELLED: { label: "Cancelled", tone: "neutral", icon: "–", help: "The provider cancelled the request." },
};

export const APPEAL_STATUS_META: Record<AppealStatus, Meta> = {
  SUBMITTED: { label: "Appeal submitted", tone: "info", icon: "●", help: "The appeal was received and is waiting for review." },
  IN_REVIEW: { label: "Appeal in review", tone: "info", icon: "◐", help: "The insurer is looking at the claim again." },
  PENDING_INFORMATION: { label: "Appeal needs information", tone: "warning", icon: "⚠", help: "The insurer needs more information." },
  OVERTURNED: { label: "Denial overturned", tone: "success", icon: "✔", help: "The insurer changed its decision and paid the claim." },
  UPHELD: { label: "Denial kept", tone: "danger", icon: "✖", help: "The insurer kept its decision." },
  WITHDRAWN: { label: "Appeal withdrawn", tone: "neutral", icon: "–", help: "The appeal was taken back." },
};

export const CHECKLIST_STATUS_META: Record<ChecklistItemStatus, Meta> = {
  SATISFIED: { label: "Satisfied", tone: "success", icon: "✔", help: "The rule passed using valid evidence from your documents." },
  MISSING: { label: "Missing", tone: "danger", icon: "✖", help: "No evidence for this requirement was found." },
  UNREADABLE: { label: "Unreadable", tone: "warning", icon: "?", help: "Evidence exists but couldn't be read reliably." },
  NEEDS_MANUAL_REVIEW: { label: "Needs manual review", tone: "info", icon: "👤", help: "A person must check this item (manual rule or conflicting values)." },
};

// IHSA 2.0 Phase 4
export const LINK_ROLE_TEXT: Record<EvidenceLinkRole, string> = {
  SUPPORTS: "Supports this item",
  CONFLICTS: "Conflicts",
  UNREADABLE: "Couldn't be read reliably",
  NOT_MATCHING: "Doesn't match the required format",
  DOCUMENT: "Document found",
  UNCLASSIFIED: "Type not recognised",
};

export const ITEM_REVIEW_META: Record<ItemReviewDecision, Meta> = {
  EVIDENCE_CONFIRMED: { label: "Evidence confirmed by staff", tone: "success", icon: "✔" },
  EVIDENCE_INSUFFICIENT: { label: "Evidence not sufficient (staff)", tone: "warning", icon: "!" },
  MORE_INFORMATION_NEEDED: { label: "More information needed (staff)", tone: "info", icon: "?" },
};

export const FIELD_STATUS_META: Record<FieldValidationStatus, Meta> = {
  VALID: { label: "Valid", tone: "success", icon: "✔" },
  ABSENT: { label: "Absent", tone: "danger", icon: "✖" },
  ILLEGIBLE: { label: "Illegible", tone: "warning", icon: "?" },
  INVALID_FORMAT: { label: "Invalid format", tone: "warning", icon: "⚠" },
  INCONSISTENT: { label: "Inconsistent", tone: "warning", icon: "≠" },
  LOW_CONFIDENCE: { label: "Low confidence", tone: "warning", icon: "~" },
};

export const EVIDENCE_STATUS_META: Record<EvidenceStatus, Meta> = {
  SUPPORTED: { label: "Supported by sources", tone: "success", icon: "✔" },
  VERIFIED_RECORD: { label: "From your record", tone: "success", icon: "✔" },
  INSUFFICIENT: { label: "Couldn't verify", tone: "warning", icon: "⚠" },
  CONFLICTING: { label: "Sources disagree", tone: "warning", icon: "≠" },
  NOT_APPLICABLE: { label: "General information", tone: "neutral", icon: "ⓘ" },
};

export const JOB_STATUS_META: Record<JobStatus, Meta> = {
  QUEUED: { label: "Queued", tone: "info", icon: "◷", help: "Waiting to be analyzed." },
  RUNNING: { label: "Analyzing", tone: "info", icon: "◐", help: "Text extraction and field checks are running." },
  COMPLETED: { label: "Analyzed", tone: "success", icon: "✔", help: "Finished; every field passed its checks." },
  COMPLETED_WITH_WARNINGS: { label: "Analyzed with warnings", tone: "warning", icon: "⚠", help: "Finished; some fields need your attention." },
  FAILED: { label: "Analysis failed", tone: "danger", icon: "✖", help: "The document could not be analyzed." },
};

// IHSA 2.0 Phase 6 upload scanning.
export const SCAN_STATUS_META: Record<ScanStatus, Meta> = {
  CLEAN: { label: "Scanned clean", tone: "success", icon: "✔", help: "The upload scanner found nothing." },
  NOT_SCANNED: { label: "Not scanned", tone: "neutral", icon: "–", help: "No anti-virus engine checked this file." },
  QUARANTINED: { label: "Quarantined", tone: "danger", icon: "⛔", help: "The upload scanner flagged this file; it can't be opened or analyzed." },
};

export const READINESS_STATUS_META: Record<ReadinessStatus, Meta> = {
  DOCUMENTATION_APPEARS_COMPLETE: { label: "Documentation appears complete", tone: "success", icon: "✔" },
  DOCUMENTATION_INCOMPLETE: { label: "Documentation incomplete", tone: "danger", icon: "✖" },
  MANUAL_REVIEW_REQUIRED: { label: "Manual review required", tone: "info", icon: "👤" },
};

export function MetaBadge({ meta }: { meta: Meta }) {
  return <StatusBadge label={meta.label} tone={meta.tone} icon={meta.icon} />;
}

// IHSA 2.0 Phase 3 document AI.
export const QUALITY_STATUS_META: Record<QualityStatus, Meta> = {
  GOOD: { label: "Quality: good", tone: "success", icon: "✔", help: "Every quality check passed." },
  NEEDS_ATTENTION: { label: "Quality: check", tone: "warning", icon: "⚠", help: "Some checks found something to look at. A clearer copy may help." },
  POOR: { label: "Quality: poor", tone: "danger", icon: "✖", help: "The file couldn't be read well. Please upload a clearer copy." },
};

export const QUALITY_CHECK_META: Record<"PASS" | "WARN" | "FAIL", Meta> = {
  PASS: { label: "OK", tone: "success", icon: "✔" },
  WARN: { label: "Check", tone: "warning", icon: "⚠" },
  FAIL: { label: "Problem", tone: "danger", icon: "✖" },
};

export const REVIEW_DECISION_META: Record<"OPEN" | "CONFIRMED" | "CORRECTED" | "REJECTED", Meta> = {
  OPEN: { label: "Waiting for staff review", tone: "warning", icon: "👤" },
  CONFIRMED: { label: "Confirmed by staff", tone: "success", icon: "✔" },
  CORRECTED: { label: "Corrected by staff", tone: "info", icon: "✎" },
  REJECTED: { label: "Rejected by staff", tone: "danger", icon: "✖" },
};
