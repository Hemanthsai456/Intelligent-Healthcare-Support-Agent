// The health standard format (HL7 FHIR R4): downloads for any reader, and a claim file sent by a clinic.
import { apiRequest } from "../lib/api-client";

export interface FhirResource {
  resourceType: string;
  id?: string;
  [key: string]: unknown;
}
export interface FhirIssue {
  severity: "fatal" | "error" | "warning" | "information";
  details: { text: string };
  expression?: string[];
}
interface OperationOutcome extends FhirResource {
  issue: FhirIssue[];
}

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
const isResource = (v: unknown): v is FhirResource => isRecord(v) && typeof v.resourceType === "string";
const isOutcome = (v: unknown): v is OperationOutcome =>
  isResource(v) && v.resourceType === "OperationOutcome" && Array.isArray(v.issue) &&
  v.issue.every((i) => isRecord(i) && typeof i.severity === "string" && isRecord(i.details) && typeof i.details.text === "string");

export const fhirService = {
  everything: (memberNumber: string) =>
    apiRequest<FhirResource>(`/fhir/Patient/${encodeURIComponent(memberNumber)}/$everything`, { validate: isResource }),
  /** A claim or an authorization request together with the insurer's answer. */
  record: (number: string) =>
    apiRequest<FhirResource>("/fhir/Claim", { query: { _id: number, _revinclude: "ClaimResponse:request" }, validate: isResource }),
  check: (claim: unknown) => apiRequest<OperationOutcome>("/fhir/Claim/$validate", { method: "POST", body: claim, validate: isOutcome }),
  send: (claim: unknown) => apiRequest<FhirResource>("/fhir/Claim", { method: "POST", body: claim, validate: isResource }),
};

/** A made-up claim, as a clinic's own system would write it. */
export function exampleClaim(day: string): FhirResource {
  const system = "http://terminology.hl7.org/CodeSystem";
  return {
    resourceType: "Claim", status: "active", use: "claim", created: day,
    type: { coding: [{ system: `${system}/claim-type`, code: "professional" }] },
    patient: { reference: "Patient/SYN-M-000001" },
    provider: { display: "Our clinic" },
    priority: { coding: [{ system: `${system}/processpriority`, code: "normal" }] },
    insurance: [{ sequence: 1, focal: true, coverage: { reference: "Coverage/SYN-M-000001" } }],
    item: [{ sequence: 1, productOrService: { text: "Office visit" }, servicedDate: day, net: { value: 135, currency: "USD" } }],
    total: { value: 135, currency: "USD" },
  };
}

export function saveJson(resource: FhirResource, name: string): void {
  const url = URL.createObjectURL(new Blob([JSON.stringify(resource, null, 2)], { type: "application/fhir+json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
