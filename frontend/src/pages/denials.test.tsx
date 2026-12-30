// Denial help: upload with real progress, processing stages, review by section, corrections, confirmation, errors.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DenialDetail, DenialField } from "../types/api";
import { apiError, authRoutes, json, mockApi, type Handler } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const source = { document_id: "d-1", filename: "notice.pdf", page: 1, span_start: 0, span_end: 5, method: "TEXT_LAYER" as const };
const field = (field_name: string, group: DenialField["group"], extra: Partial<DenialField> = {}): DenialField => ({
  field_name, group, required: false, status: "SATISFIED", issue: null, message: null, extracted_value: "x", normalized_value: "x",
  confidence: 0.95, source, conflicting_values: [], correction: null, ...extra,
});
const absent = { status: "MISSING", issue: "ABSENT", extracted_value: null, normalized_value: null, source: null } as const;
const run = { job_id: "j-1", status: "COMPLETED" as const, stage: "COMPLETED" as const, error_code: null, error_detail: null, pages_text_layer: 1, pages_ocr: 0, created_at: "2026-12-29T10:00:00Z", completed_at: "2026-12-29T10:00:02Z" };

const notice = (extra: Partial<DenialDetail> = {}): DenialDetail => ({
  denial_id: "n-1", document_id: "d-1", original_filename: "notice.pdf", chosen_type: "MEDICAL_CLAIM", notice_type: "CLAIM_DENIAL_NOTICE",
  status: "AWAITING_CONFIRMATION", stage: "COMPLETED", reference_number: "SYN-CLM-2026-000105", notice_date: "2026-12-18", support_case: null, explanation_state: null, last_activity_at: "2026-12-29T10:00:00Z",
  created_at: "2026-12-29T10:00:00Z", updated_at: "2026-12-29T10:00:00Z", data_environment: "SYNTHETIC_PROTOTYPE", error_detail: null,
  classification: { status: "DETECTED", notice_type: "CLAIM_DENIAL_NOTICE", confidence: 0.95, evidence: ["The decision is stated as denied"], confirmed_notice_type: null },
  confirmed_at: null,
  fields: [
    field("claim_number", "MEMBER_AND_CLAIM", { extracted_value: "SYN-CLM-2026-000105", required: true }),
    field("member_name", "MEMBER_AND_CLAIM", { ...absent, required: true }),
    field("plan_name", "MEMBER_AND_CLAIM", absent),
    field("date_of_service", "DENIAL", { extracted_value: "December 2, 2026", normalized_value: "2026-12-02" }),
    field("denial_reason", "DENIAL", { required: true, extracted_value: "The service is not listed." }),
    field("policy_reference", "POLICY", { status: "UNREADABLE", issue: "UNREADABLE", extracted_value: null, normalized_value: null }),
  ],
  statements: {
    reasons: [{ quote: "The service is not listed.", code: "DN-04", status: "SATISFIED", issue: null, confidence: 0.95, source }],
    unmatched_reason_codes: [], missing_documents: [{ quote: "Referral letter", code: null, status: "SATISFIED", issue: null, confidence: 0.95, source }],
    information_requests: [], appeal_instructions: [], contact: [],
  },
  warnings: [], unreadable_pages: [], related_documents: [], processing_history: [run], can_edit: true, ...extra,
});

/** Stands in for the browser's upload request; each test decides what is sent and answered. */
class FakeXhr {
  static last: FakeXhr;
  upload: { onprogress?: (e: { lengthComputable: boolean; loaded: number; total: number }) => void; onload?: () => void } = {};
  onload?: () => void;
  onerror?: () => void;
  status = 0;
  responseText = "";
  headers: Record<string, string> = {};
  body?: FormData;
  constructor() { FakeXhr.last = this; }
  open = vi.fn();
  setRequestHeader(k: string, v: string) { this.headers[k] = v; }
  getResponseHeader() { return null; }
  send(body: FormData) { this.body = body; }
  answer(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    act(() => this.onload?.());
  }
}

const DOC = { document_id: "d-1", original_filename: "notice.pdf", mime_type: "application/pdf", size_bytes: 10, page_count: 1, declared_purpose: "DENIAL_NOTICE", created_at: "2026-12-29T10:00:00Z", expires_at: "2027-01-28T10:00:00Z", latest_job: null, data_environment: "SYNTHETIC_PROTOTYPE" };
const routes = (more: Record<string, Handler> = {}): Record<string, Handler> => ({
  ...authRoutes("MEMBER"),
  "GET /denials": () => json(200, { items: [] }),
  "GET /documents": () => json(200, { items: [DOC], next_cursor: null }),
  "GET /denials/n-1": () => json(200, notice()),
  ...more,
});
async function openPage(path: string) {
  const ctx = await renderSignedIn();
  ctx.navigate(path);
  return ctx;
}
const pdf = (name = "notice.pdf", type = "application/pdf", content = "%PDF-1.7") => new File([content], name, { type });

beforeEach(() => vi.stubGlobal("XMLHttpRequest", FakeXhr));
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("Denial help", () => {
  it("uploads with real progress, then shows the notice", async () => {
    const { calls } = mockApi(routes({ "POST /denials": () => json(201, notice()) }));
    const { user } = await openPage("/denials");
    await user.selectOptions(screen.getByLabelText("What was denied?"), "MEDICAL_CLAIM");
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    const xhr = FakeXhr.last;
    expect(xhr.body?.get("declared_purpose")).toBe("DENIAL_NOTICE");
    expect(xhr.headers.Authorization).toBe("Bearer token-MEMBER");
    act(() => xhr.upload.onprogress?.({ lengthComputable: true, loaded: 40, total: 100 }));
    expect(screen.getByText(/40% sent/)).toBeInTheDocument();
    act(() => xhr.upload.onload?.());
    expect(screen.getByText("Validating file").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.queryByText(/% sent/)).not.toBeInTheDocument();
    xhr.answer(201, DOC);
    expect(await screen.findByText("We have processed your document")).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/denials")?.body).toEqual({ document_id: "d-1", denial_type: "MEDICAL_CLAIM" });
  });

  it.each([
    [413, "FILE_TOO_LARGE", "This file is too large"],
    [415, "UNSUPPORTED_FILE_TYPE", "File type not supported"],
    [422, "MALFORMED_FILE", "This file can't be opened"],
    [403, "FORBIDDEN", "Not permitted"],
  ])("explains a refused upload (%s %s)", async (status, code, title) => {
    mockApi(routes());
    const { user } = await openPage("/denials");
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    FakeXhr.last.answer(status, { error: { code, message: "m", details: [] } });
    expect(await screen.findByText(title)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload and read" })).toBeEnabled();
  });

  it("refuses an empty file before sending it", async () => {
    mockApi(routes());
    const { user } = await openPage("/denials");
    await user.upload(screen.getByLabelText("Choose file"), pdf("notice.pdf", "application/pdf", ""));
    expect(screen.getByText("This file is empty.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload and read" })).toBeDisabled();
  });

  it("can start from a document that is already uploaded", async () => {
    const { calls } = mockApi(routes({ "POST /denials": () => json(200, notice()) }));
    const { user } = await openPage("/denials");
    await user.selectOptions(await screen.findByLabelText("Or use a document you already uploaded"), "d-1");
    await user.click(screen.getByRole("button", { name: "Use this document" }));
    await screen.findByText("We have processed your document");
    expect(calls.some((c) => c.method === "POST" && c.path === "/documents")).toBe(false);
  });

  it("follows the stages without a percentage and stops when the result arrives", async () => {
    let n = 0;
    const stages = ["OCR", "VALIDATING_FIELDS"] as const;
    mockApi(routes({ "GET /denials/n-1": () => { const s = stages[n++]; return json(200, s ? notice({ status: "PROCESSING", stage: s, classification: null, fields: [] }) : notice()); } }));
    await openPage("/denials?notice=n-1");
    expect(await screen.findByText(/This page is a scan/)).toBeInTheDocument();
    expect(screen.getByText("Extracting text").closest("li")).toHaveAttribute("aria-current", "step");
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByText("Checking extracted fields").closest("li")).toHaveAttribute("aria-current", "step"), { timeout: 3000 });
    expect(await screen.findByText("We have processed your document", {}, { timeout: 3000 })).toBeInTheDocument();
  });

  it("shows sections, sources and the difference between missing and unreadable", async () => {
    mockApi(routes());
    await openPage("/denials?notice=n-1");
    const member = await screen.findByRole("region", { name: "Member and claim details" });
    expect(within(member).getByRole("listitem", { name: "Claim reference" })).toHaveTextContent("Extracted");
    expect(within(member).getByRole("listitem", { name: "Member name" })).toHaveTextContent("Missing");
    expect(within(member).queryByRole("listitem", { name: "Insurance plan" })).not.toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Policy references" })).getByRole("listitem", { name: "Policy reference" })).toHaveTextContent("Unreadable");
    const denial = screen.getByRole("region", { name: "Denial information" });
    expect(denial).toHaveTextContent("The service is not listed.");
    expect(denial).toHaveTextContent("DN-04");
    const missing = screen.getByRole("region", { name: "Missing information" });
    expect(missing).toHaveTextContent("Referral letter");
    expect(missing).toHaveTextContent("Not found in the document: Member name, Insurance plan.");
    expect(screen.getByText(/No review or appeal instructions were found/)).toBeInTheDocument();
  });

  it("saves a correction next to the extracted value, then confirms", async () => {
    const correction = { value: "2026-12-03", corrected_at: "2026-12-29T11:00:00Z", corrected_by: "Priya Synthetic" };
    const bodies: unknown[] = [];
    const corrected = notice({ fields: notice().fields.map((f) => (f.field_name === "date_of_service" ? { ...f, correction } : f)) });
    mockApi(routes({ "POST /denials/n-1/details": ({ body }) => { bodies.push(body); return json(200, bodies.length === 1 ? corrected : { ...corrected, status: "DETAILS_CONFIRMED", confirmed_at: "2026-12-29T11:01:00Z" }); } }));
    const { user } = await openPage("/denials?notice=n-1");
    await user.click(await screen.findByRole("button", { name: "Edit date of service" }));
    const input = screen.getByLabelText("Correct value for date of service");
    expect(input).toHaveValue("2026-12-02");
    await user.clear(input);
    await user.type(input, "2026-12-03");
    await user.click(screen.getByRole("button", { name: "Save correction" }));
    const row = await screen.findByRole("listitem", { name: "Date of service" });
    await waitFor(() => expect(row).toHaveTextContent("Your correction: 2026-12-03"));
    expect(row).toHaveTextContent("December 2, 2026");
    expect(row).toHaveTextContent("not checked with the insurer");
    await user.click(screen.getByRole("button", { name: "Confirm these details" }));
    expect(await screen.findByText(/You confirmed these details/)).toBeInTheDocument();
    expect(bodies).toEqual([
      { job_id: "j-1", corrections: [{ field_name: "date_of_service", value: "2026-12-03" }] },
      { job_id: "j-1", confirm: true },
    ]);
  });

  it("shows both values of a conflict", async () => {
    const other = { ...source, document_id: "d-2", filename: "referral.pdf" };
    mockApi(routes({ "GET /denials/n-1": () => json(200, notice({ fields: [field("date_of_service", "DENIAL", { status: "NEEDS_MANUAL_REVIEW", issue: "CONFLICTING_VALUES", conflicting_values: [{ value: "2026-12-02", source }, { value: "2026-12-10", source: other }] })] })) }));
    await openPage("/denials?notice=n-1");
    const row = await screen.findByRole("listitem", { name: "Date of service" });
    expect(row).toHaveTextContent(/2026-12-02 notice\.pdf, page 1/);
    expect(row).toHaveTextContent(/2026-12-10 referral\.pdf, page 1/);
    expect(screen.getByText("Some details disagree")).toBeInTheDocument();
  });

  it("asks for the type before an uncertain notice can be confirmed", async () => {
    const c = { ...notice().classification!, status: "NEEDS_CONFIRMATION" as const, notice_type: "UNKNOWN_DOCUMENT_TYPE" as const };
    const { calls } = mockApi(routes({ "GET /denials/n-1": () => json(200, notice({ classification: c })), "POST /denials/n-1/details": () => json(200, notice()) }));
    const { user } = await openPage("/denials?notice=n-1");
    const confirm = await screen.findByRole("button", { name: "Confirm these details" });
    expect(confirm).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("What kind of notice is this?"), "SERVICE_DENIAL");
    await user.click(confirm);
    await waitFor(() => expect(calls.at(-1)?.path).toBe("/denials"));
    expect(calls.find((x) => x.path.endsWith("/details"))?.body).toEqual({ job_id: "j-1", confirm: true, notice_type: "SERVICE_DENIAL" });
  });

  it("says when OCR isn't available and claims nothing", async () => {
    mockApi(routes({ "GET /denials/n-1": () => json(200, notice({ status: "UNREADABLE", classification: null, fields: [], error_detail: "OCR isn't available on this server." })) }));
    await openPage("/denials?notice=n-1");
    expect(await screen.findByText("The document couldn't be read")).toBeInTheDocument();
    expect(screen.getByText(/OCR isn't available on this server\. Nothing was extracted/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm these details" })).not.toBeInTheDocument();
  });

  it("asks before replacing, and keeps the notice if removal is refused", async () => {
    const { calls } = mockApi(routes({ "DELETE /denials/n-1": () => apiError(409, "DOCUMENT_IN_USE") }));
    const { user } = await openPage("/denials?notice=n-1");
    await user.click(await screen.findByRole("button", { name: "Replace document" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Remove and replace" }));
    expect(await screen.findByText("This document is in use")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "notice.pdf" })).toBeInTheDocument();
  });

  it("renders document text as text, never as markup", async () => {
    const evil = '<img src=x onerror="alert(1)">';
    mockApi(routes({ "GET /denials/n-1": () => json(200, notice({ fields: [field("denial_reason", "DENIAL", { extracted_value: evil })] })) }));
    await openPage("/denials?notice=n-1");
    expect(await screen.findByText(evil)).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("is reachable from the assistant for members", async () => {
    mockApi(routes());
    const { user } = await openPage("/chat");
    await user.click(await screen.findByRole("button", { name: "Understand a Claim Denial" }));
    expect(await screen.findByRole("heading", { name: "Denial help" })).toBeInTheDocument();
  });

  it("is not offered to support agents", async () => {
    mockApi({ ...authRoutes("SUPPORT_AGENT") });
    await openPage("/denials");
    expect(screen.queryByRole("link", { name: "Denial help" })).not.toBeInTheDocument();
    expect(screen.queryByText("Add a denial notice")).not.toBeInTheDocument();
  });
});
