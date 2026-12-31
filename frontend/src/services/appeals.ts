// Appeals against a denied claim: the member or the clinic files, another claims processor decides.
import { apiRequest } from "../lib/api-client";
import { isAppealDetail, isAppealPage, isMyAppeals } from "../lib/validators";
import type { AppealDecision, AppealDetail, AppealPage, AppealStatus } from "../types/api";

const post = (path: string, body: unknown) => apiRequest<AppealDetail>(path, { method: "POST", body, validate: isAppealDetail });
const mine = (number: string) => `/appeals/${encodeURIComponent(number)}`;
const review = (number: string) => `/appeal-reviews/${encodeURIComponent(number)}`;

export const appealsService = {
  forClaim: (claim_number: string, signal?: AbortSignal) =>
    apiRequest<{ items: AppealDetail[] }>("/appeals", { query: { claim_number }, signal, validate: isMyAppeals }),
  file: (body: { claim_number: string; reason: string; document_ids: string[] }) => post("/appeals", body),
  provideInformation: (number: string, body: { version: number; message: string; document_ids: string[] }) => post(`${mine(number)}/information`, body),
  withdraw: (number: string, version: number) => post(`${mine(number)}/withdraw`, { version }),
  reviews: (status: AppealStatus[], signal?: AbortSignal) =>
    apiRequest<AppealPage>("/appeal-reviews", { query: { status }, signal, validate: isAppealPage }),
  review: (number: string, signal?: AbortSignal) => apiRequest<AppealDetail>(review(number), { signal, validate: isAppealDetail }),
  decide: (number: string, body: AppealDecision) => post(`${review(number)}/decision`, body),
};
