// Names and looks for what the backend decided about a notice. The words are in denial-i18n.ts.
import type { BadgeTone } from "../../components/ui";
import type { ChecklistItemStatus, DenialDetail, DenialStatus, DenialSummary, JobStage, Language } from "../../types/api";
import { DENIAL_TEXT } from "./denial-i18n";

export const CHOSEN_TYPES = ["MEDICAL_CLAIM", "PRIOR_AUTHORIZATION", "MEDICATION", "TREATMENT_PROCEDURE", "SERVICE_BENEFIT", "NOT_SURE"] as const;
export const CONFIRMABLE_TYPES = ["CLAIM_DENIAL_NOTICE", "PRIOR_AUTHORIZATION_DENIAL", "MEDICATION_DENIAL", "SERVICE_DENIAL"] as const;
/** Why someone asks for a person, in the order shown. The other two reasons are only offered after such a question. */
export const SUPPORT_REASONS = ["REASON_UNCLEAR", "POLICY_NOT_IDENTIFIED", "EVIDENCE_CONFLICTS", "DOCUMENT_UNREADABLE", "CUSTOMER_DISPUTES_REASON", "PERSON_REQUESTED"] as const;
export const DATE_FIELDS = new Set(["notice_date", "date_of_service", "appeal_deadline"]);

type Look = { tone: BadgeTone; icon: string };
export type Meta = Look & { label: string };
const STATUS_LOOK: Record<DenialStatus, Look> = {
  UPLOADED: { tone: "info", icon: "●" },
  PROCESSING: { tone: "info", icon: "◐" },
  FAILED: { tone: "danger", icon: "✖" },
  UNREADABLE: { tone: "warning", icon: "?" },
  NOT_A_DENIAL_NOTICE: { tone: "neutral", icon: "–" },
  AWAITING_CONFIRMATION: { tone: "warning", icon: "⚠" },
  MORE_INFORMATION_REQUIRED: { tone: "warning", icon: "⚠" },
  NEEDS_MANUAL_REVIEW: { tone: "info", icon: "👤" },
  DETAILS_CONFIRMED: { tone: "success", icon: "✔" },
  SUPPORT_REQUESTED: { tone: "info", icon: "👤" },
};
const ITEM_LOOK: Record<ChecklistItemStatus, Look> = {
  SATISFIED: { tone: "success", icon: "✔" }, // found in the document, which doesn't mean it is right
  MISSING: { tone: "danger", icon: "✖" },
  UNREADABLE: { tone: "warning", icon: "?" },
  NEEDS_MANUAL_REVIEW: { tone: "info", icon: "👤" },
};

export const itemMeta = (s: ChecklistItemStatus, lang: Language): Meta => ({ label: DENIAL_TEXT[lang].item[s], ...ITEM_LOOK[s] });

/** One status for lists. A confirmed notice that was explained says so; anything that still needs attention wins. */
export function noticeMeta(n: Pick<DenialSummary, "status" | "explanation_state">, lang: Language): Meta {
  const t = DENIAL_TEXT[lang];
  const label = n.status === "DETAILS_CONFIRMED" && n.explanation_state ? t.explanationReady : t.status[n.status];
  return { label, ...STATUS_LOOK[n.status] };
}

export const fieldLabel = (name: string, lang: Language): string => DENIAL_TEXT[lang].field[name] ?? name.replace(/_/g, " ");

const STAGE_AT: Record<JobStage, number> = { EXTRACTING_TEXT: 2, OCR: 2, CLASSIFYING: 3, EXTRACTING_FIELDS: 4, VALIDATING_FIELDS: 5, COMPLETED: 6 };
/** Which of the page's stages a running analysis is in. A job that is still waiting is about to read the text. */
export const stageIndex = (stage: JobStage | null): number => (stage ? STAGE_AT[stage] : 2);

export function notFoundFields(d: DenialDetail, lang: Language): string[] {
  return d.fields.filter((f) => f.issue === "ABSENT" && !f.correction).map((f) => fieldLabel(f.field_name, lang));
}
