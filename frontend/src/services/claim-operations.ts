// Claim operations: a provider submits claims, the insurer's claims processor decides them.
import { apiRequest, pdfRequest } from "../lib/api-client";
import { isBillReading, isClaimHistory, isEligibility, isStaffClaimDetail, isStaffClaimPage } from "../lib/validators";
import type { BillReading, ClaimCorrection, ClaimDecision, ClaimHistory, ClaimStatus, Eligibility, NewClaim, NewMemberClaim, StaffClaimDetail, StaffClaimPage } from "../types/api";

export type ClaimDesk = "provider" | "insurer";
const BASE: Record<ClaimDesk, string> = { provider: "/provider/claims", insurer: "/claim-processing" };
const one = (desk: ClaimDesk, claimNumber: string) => `${BASE[desk]}/${encodeURIComponent(claimNumber)}`;

export const claimOperationsService = {
  list: (desk: ClaimDesk, status: ClaimStatus[], signal?: AbortSignal) =>
    apiRequest<StaffClaimPage>(BASE[desk], { query: { status }, signal, validate: isStaffClaimPage }),
  get: (desk: ClaimDesk, claimNumber: string, signal?: AbortSignal) =>
    apiRequest<StaffClaimDetail>(one(desk, claimNumber), { signal, validate: isStaffClaimDetail }),
  eligibility: (body: { member_number: string; service_date: string }, signal?: AbortSignal) =>
    apiRequest<Eligibility>("/provider/eligibility", { method: "POST", body, signal, validate: isEligibility }),
  /** A scanned bill is read on the server's CPU, which can take a while. */
  readBill: (document_id: string) =>
    apiRequest<BillReading>("/provider/bill-reading", { method: "POST", body: { document_id }, validate: isBillReading, timeoutMs: 150_000 }),
  submit: (body: NewClaim) =>
    apiRequest<StaffClaimDetail>(BASE.provider, { method: "POST", body, validate: isStaffClaimDetail }),
  provideInformation: (claimNumber: string, body: { version: number; message: string; document_ids: string[] }) =>
    apiRequest<StaffClaimDetail>(`${one("provider", claimNumber)}/information`, { method: "POST", body, validate: isStaffClaimDetail }),
  correct: (claimNumber: string, body: ClaimCorrection) =>
    apiRequest<StaffClaimDetail>(`${one("provider", claimNumber)}/correction`, { method: "POST", body, validate: isStaffClaimDetail }),
  cancel: (claimNumber: string, version: number) =>
    apiRequest<StaffClaimDetail>(`${one("provider", claimNumber)}/cancellation`, { method: "POST", body: { version }, validate: isStaffClaimDetail }),
  decide: (claimNumber: string, body: ClaimDecision) =>
    apiRequest<StaffClaimDetail>(`${one("insurer", claimNumber)}/decision`, { method: "POST", body, validate: isStaffClaimDetail }),
  history: (claimNumber: string, signal?: AbortSignal) =>
    apiRequest<ClaimHistory>(`/claims/${encodeURIComponent(claimNumber)}/history`, { signal, validate: isClaimHistory }),
  deskPdf: (desk: ClaimDesk, claimNumber: string) => pdfRequest(`${one(desk, claimNumber)}/record.pdf`),
  recordsPdf: () => pdfRequest("/claims/records.pdf"),
  claimPdf: (claimNumber: string) => pdfRequest(`/claims/${encodeURIComponent(claimNumber)}/record.pdf`),
};

const own = (claimNumber: string, action: string) => `/member/claims/${encodeURIComponent(claimNumber)}/${action}`;

/** Bills a member paid and sends to the insurer themselves. */
export const memberClaimsService = {
  eligibility: (service_date: string, signal?: AbortSignal) =>
    apiRequest<Eligibility>("/member/eligibility", { query: { service_date }, signal, validate: isEligibility }),
  submit: (body: NewMemberClaim) => apiRequest<ClaimHistory>("/member/claims", { method: "POST", body, validate: isClaimHistory }),
  provideInformation: (claimNumber: string, body: { version: number; message: string; document_ids: string[] }) =>
    apiRequest<ClaimHistory>(own(claimNumber, "information"), { method: "POST", body, validate: isClaimHistory }),
  correct: (claimNumber: string, body: ClaimCorrection) =>
    apiRequest<ClaimHistory>(own(claimNumber, "correction"), { method: "POST", body, validate: isClaimHistory }),
  cancel: (claimNumber: string, version: number) =>
    apiRequest<ClaimHistory>(own(claimNumber, "cancellation"), { method: "POST", body: { version }, validate: isClaimHistory }),
};
