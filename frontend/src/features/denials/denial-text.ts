// Wording for denial notices. The backend decides every status; this file only names it.
import type { BadgeTone } from "../../components/ui";
import type { DenialChosenType, DenialDetail, DenialFieldGroup, DenialIssue, DenialNoticeType, DenialStatus, JobStage } from "../../types/api";

export const CHOSEN_TYPE_TEXT: Record<DenialChosenType, string> = {
  MEDICAL_CLAIM: "A medical claim",
  PRIOR_AUTHORIZATION: "A prior authorization request",
  MEDICATION: "A medication",
  TREATMENT_PROCEDURE: "A treatment or procedure",
  SERVICE_BENEFIT: "A service or benefit",
  NOT_SURE: "I'm not sure",
};

export const NOTICE_TYPE_TEXT: Record<DenialNoticeType, string> = {
  CLAIM_DENIAL_NOTICE: "Claim denial notice",
  PRIOR_AUTHORIZATION_DENIAL: "Prior authorization denial",
  MEDICATION_DENIAL: "Medication denial",
  SERVICE_DENIAL: "Service denial",
  OTHER_INSURANCE_DOCUMENT: "Another insurance document",
  UNKNOWN_DOCUMENT_TYPE: "Type not recognised",
};
export const CONFIRMABLE_TYPES = ["CLAIM_DENIAL_NOTICE", "PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL"] as const;

type Meta = { label: string; tone: BadgeTone; icon: string };
export const DENIAL_STATUS_META: Record<DenialStatus, Meta> = {
  UPLOADED: { label: "Uploaded", tone: "info", icon: "●" },
  PROCESSING: { label: "Being read", tone: "info", icon: "◐" },
  FAILED: { label: "Reading failed", tone: "danger", icon: "✖" },
  UNREADABLE: { label: "Unreadable", tone: "warning", icon: "?" },
  NOT_A_DENIAL_NOTICE: { label: "Not a denial notice", tone: "neutral", icon: "–" },
  AWAITING_CONFIRMATION: { label: "Waiting for your check", tone: "warning", icon: "⚠" },
  MORE_INFORMATION_REQUIRED: { label: "More information needed", tone: "warning", icon: "⚠" },
  NEEDS_MANUAL_REVIEW: { label: "Needs manual review", tone: "info", icon: "👤" },
  DETAILS_CONFIRMED: { label: "Details confirmed", tone: "success", icon: "✔" },
  SUPPORT_REQUESTED: { label: "Support requested", tone: "info", icon: "👤" },
};

/** The four item statuses. "Extracted" means it was found in the document, not that it is right. */
export const ITEM_STATUS_META: Record<"SATISFIED" | "MISSING" | "UNREADABLE" | "NEEDS_MANUAL_REVIEW", Meta> = {
  SATISFIED: { label: "Extracted", tone: "success", icon: "✔" },
  MISSING: { label: "Missing", tone: "danger", icon: "✖" },
  UNREADABLE: { label: "Unreadable", tone: "warning", icon: "?" },
  NEEDS_MANUAL_REVIEW: { label: "Needs manual review", tone: "info", icon: "👤" },
};

export const ISSUE_TEXT: Record<DenialIssue, string> = {
  ABSENT: "Not found in the document",
  UNREADABLE: "Couldn't be read reliably",
  CONFLICTING_VALUES: "Different values were found",
  INVALID_FORMAT: "The value doesn't look right",
  LOW_CONFIDENCE: "Read, but please check it",
};

export const GROUP_TEXT: Record<DenialFieldGroup, string> = {
  MEMBER_AND_CLAIM: "Member and claim details",
  DENIAL: "Denial information",
  POLICY: "Policy references",
  REVIEW: "Review instructions",
};

const FIELD_TEXT: Record<string, string> = {
  claim_number: "Claim reference",
  authorization_number: "Authorization reference",
  plan_name: "Insurance plan",
  plan_identifier: "Plan identifier",
  insurer_name: "Insurance organization",
  requested_service: "Treatment or service",
  denial_reason: "Reason stated in the notice",
  appeal_deadline: "Appeal deadline (only if stated)",
  appeal_window: "Appeal period, as written",
};
export function fieldLabel(name: string): string {
  return FIELD_TEXT[name] ?? name.charAt(0).toUpperCase() + name.slice(1).replace(/_/g, " ");
}

export const DATE_FIELDS = new Set(["notice_date", "date_of_service", "appeal_deadline"]);

export const STAGES = [
  "Uploading document",
  "Validating file",
  "Extracting information",
  "Checking extracted fields",
  "Preparing information for review",
] as const;

/** Which of STAGES a running analysis is in. */
export function stageIndex(stage: JobStage | null): number {
  if (stage === "VALIDATING_FIELDS") return 3;
  if (stage === "COMPLETED") return 4;
  return 2;
}

export function notFoundFields(d: DenialDetail): string[] {
  return d.fields.filter((f) => f.issue === "ABSENT" && !f.correction).map((f) => fieldLabel(f.field_name));
}
