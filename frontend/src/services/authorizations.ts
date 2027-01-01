// Prior authorization: a provider requests it, the insurer's staff decide, the member follows the result.
import { apiRequest, pdfRequest } from "../lib/api-client";
import { isAuthorizationDetail, isAuthorizationPage, isMemberAuthorizations } from "../lib/validators";
import type {
  AuthorizationDecision, AuthorizationDetail, AuthorizationPage, AuthorizationStatus, MemberAuthorization, NewAuthorization,
} from "../types/api";
import type { ClaimDesk } from "./claim-operations";

const BASE: Record<ClaimDesk, string> = { provider: "/provider/authorizations", insurer: "/authorization-reviews" };
const one = (desk: ClaimDesk, number: string) => `${BASE[desk]}/${encodeURIComponent(number)}`;
const post = (path: string, body: unknown) =>
  apiRequest<AuthorizationDetail>(path, { method: "POST", body, validate: isAuthorizationDetail });

export const authorizationsService = {
  list: (desk: ClaimDesk, status: AuthorizationStatus[], signal?: AbortSignal) =>
    apiRequest<AuthorizationPage>(BASE[desk], { query: { status }, signal, validate: isAuthorizationPage }),
  get: (desk: ClaimDesk, number: string, signal?: AbortSignal) =>
    apiRequest<AuthorizationDetail>(one(desk, number), { signal, validate: isAuthorizationDetail }),
  submit: (body: NewAuthorization) => post(BASE.provider, body),
  provideInformation: (number: string, body: { version: number; message: string; document_ids: string[] }) =>
    post(`${one("provider", number)}/information`, body),
  cancel: (number: string, version: number) => post(`${one("provider", number)}/cancel`, { version }),
  decide: (number: string, body: AuthorizationDecision) => post(`${one("insurer", number)}/decision`, body),
  mine: (signal?: AbortSignal) =>
    apiRequest<{ items: MemberAuthorization[] }>("/my-authorizations", { signal, validate: isMemberAuthorizations }),
  deskPdf: (desk: ClaimDesk, number: string) => pdfRequest(`${one(desk, number)}/record.pdf`),
  pdf: (number: string) => pdfRequest(`/my-authorizations/${encodeURIComponent(number)}/record.pdf`),
};
