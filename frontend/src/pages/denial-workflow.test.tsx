// Denial Explanation Assistant, Phase 5: the way in, upload limits and cancelling, failures and what to do next, one
// language for every label, the history page, plan documents behind a citation, and asking for a person.
import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DENIAL_TEXT, ERROR_TEXT } from "../features/denials/denial-i18n";
import { apiError, authRoutes, json, ME, mockApi, type Handler } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";
import type { DenialDetail, DenialExplanation, DenialSummary, ExplanationSource, UploadOptions } from "../types/api";

const at = "2026-12-29T10:00:00Z";
const OPTIONS: UploadOptions = {
  accepted_types: [{ mime_type: "application/pdf", extensions: [".pdf"] }, { mime_type: "image/png", extensions: [".png"] }],
  max_bytes: 5 * 1024 * 1024, max_pdf_pages: 12, max_image_megapixels: 40, retention_days: 21, scans_readable: true,
};
const summary = (id: string, extra: Partial<DenialSummary> = {}): DenialSummary => ({
  denial_id: id, document_id: `d-${id}`, original_filename: `${id}.pdf`, chosen_type: "MEDICAL_CLAIM", notice_type: "CLAIM_DENIAL_NOTICE", status: "AWAITING_CONFIRMATION",
  stage: "COMPLETED", reference_number: "SYN-CLM-1", notice_date: "2026-12-18", support_case: null, explanation_state: null, created_at: at, updated_at: at, last_activity_at: at,
  data_environment: "SYNTHETIC_PROTOTYPE", ...extra,
});
const run = { job_id: "j-1", status: "COMPLETED" as const, stage: "COMPLETED" as const, error_code: null, error_detail: null, pages_text_layer: 1, pages_ocr: 0, created_at: at, completed_at: at };
const reason = { field_name: "denial_reason", group: "DENIAL" as const, required: true, status: "SATISFIED" as const, issue: null, message: null, extracted_value: "The service is not listed.", normalized_value: null, confidence: 0.9, source: null, conflicting_values: [], correction: null };
const notice = (extra: Partial<DenialDetail> = {}): DenialDetail => ({
  ...summary("n-1"), error_detail: null, confirmed_at: null, fields: [reason], warnings: [], unreadable_pages: [], related_documents: [], processing_history: [run], can_edit: true,
  classification: { status: "DETECTED", notice_type: "CLAIM_DENIAL_NOTICE", confidence: 0.9, evidence: [], confirmed_notice_type: null },
  statements: { reasons: [], unmatched_reason_codes: [], missing_documents: [], information_requests: [], appeal_instructions: [], contact: [] }, ...extra,
});
const failed = (status: "FAILED" | "UNREADABLE", code: string | null, detail: string) =>
  notice({ status, classification: null, fields: [], error_detail: detail, processing_history: [{ ...run, status: "FAILED", error_code: code, error_detail: detail }] });

/** Stands in for the browser's upload request, which can also be cancelled. */
class FakeXhr {
  static made: FakeXhr[] = [];
  upload: { onprogress?: (e: { lengthComputable: boolean; loaded: number; total: number }) => void; onload?: () => void } = {};
  onload?: () => void;
  onerror?: () => void;
  onabort?: () => void;
  status = 0;
  responseText = "";
  constructor() { FakeXhr.made.push(this); }
  open() {}
  setRequestHeader() {}
  getResponseHeader() { return null; }
  send() {}
  abort = vi.fn(() => this.onabort?.());
  answer(status: number, body: unknown) {
    this.status = status;
    this.responseText = JSON.stringify(body);
    act(() => this.onload?.());
  }
}
const DOC = { document_id: "d-n-1", original_filename: "n-1.pdf", mime_type: "application/pdf", size_bytes: 10, page_count: 1, declared_purpose: "DENIAL_NOTICE", created_at: at, expires_at: at, latest_job: null, data_environment: "SYNTHETIC_PROTOTYPE" };
const pdf = () => new File(["%PDF-1.7"], "n-1.pdf", { type: "application/pdf" });

async function open(path: string, more: Record<string, Handler> = {}, role: keyof typeof ME = "MEMBER") {
  const mock = mockApi({
    ...authRoutes(role), "GET /denials": () => json(200, { items: [], next_cursor: null }), "GET /documents": () => json(200, { items: [], next_cursor: null }),
    "GET /documents/upload-options": () => json(200, OPTIONS), "GET /denials/n-1": () => json(200, notice()), ...more,
  });
  const ctx = await renderSignedIn();
  ctx.navigate(path);
  return { ...ctx, ...mock };
}
const chooseLanguage = (user: { click: (e: Element) => Promise<void> }, name: string) => user.click(screen.getByRole("button", { name }));

beforeEach(() => {
  FakeXhr.made = [];
  vi.stubGlobal("XMLHttpRequest", FakeXhr);
});
afterEach(() => vi.unstubAllGlobals());

describe("The way in", () => {
  it("shows the card with the latest notice and its real status", async () => {
    const { user } = await open("/chat", { "GET /denials": ({ url }) => { expect(url.searchParams.get("limit")).not.toBeNull(); return json(200, { items: [summary("n-1", { status: "NEEDS_MANUAL_REVIEW" })], next_cursor: null }); } });
    const card = within(await screen.findByRole("region", { name: "Understand a Claim Denial" }));
    expect(card.getByText("Upload your insurance denial notice and receive a clear explanation of the recorded denial reason, relevant policy information, and possible next steps.")).toBeInTheDocument();
    expect(await card.findByText("Needs manual review")).toBeInTheDocument();
    await user.click(card.getByRole("link", { name: "n-1.pdf" }));
    expect(await screen.findByRole("heading", { name: "n-1.pdf" })).toBeInTheDocument();
  });

  it("works when the latest notice can't be loaded", async () => {
    await open("/chat", { "GET /denials": () => apiError(500, "INTERNAL_ERROR") });
    expect(await screen.findByRole("button", { name: "Understand a Claim Denial" })).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("is in the provider workspace", async () => {
    await open("/provider", {}, "PROVIDER");
    expect(await screen.findByRole("button", { name: "Understand a Claim Denial" })).toBeInTheDocument();
  });

  it("isn't in a support agent's assistant", async () => {
    await open("/chat", {}, "SUPPORT_AGENT");
    await screen.findByRole("button", { name: "Open Case Queue" });
    expect(screen.queryByRole("button", { name: "Understand a Claim Denial" })).not.toBeInTheDocument();
  });
});

describe("Uploading a notice", () => {
  it("states what this server accepts, how long files are kept, and promises nothing", async () => {
    await open("/denials");
    expect(await screen.findByText("PDF or PNG · up to 5.0 MB · PDF up to 12 pages")).toBeInTheDocument();
    expect(screen.getByText(/deleted after 21 days/)).toBeInTheDocument();
    expect(screen.getByText(/doesn't change the decision, start an appeal or promise an approval/)).toBeInTheDocument();
  });

  it("uses the server's limits to refuse a file before sending it", async () => {
    const { user } = await open("/denials");
    await screen.findByText(/up to 5\.0 MB/);
    const big = pdf();
    Object.defineProperty(big, "size", { value: OPTIONS.max_bytes + 1 });
    await user.upload(screen.getByLabelText("Choose file"), big);
    expect(screen.getByText("Files must be 5.0 MB or smaller.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload and read" })).toBeDisabled();
    expect(FakeXhr.made).toHaveLength(0);
  });

  it("says when scans can't be read", async () => {
    await open("/denials", { "GET /documents/upload-options": () => json(200, { ...OPTIONS, scans_readable: false }) });
    expect(await screen.findByText(/Scans and photos can't be read on this server/)).toBeInTheDocument();
  });

  it("shows a chosen picture", async () => {
    const { user } = await open("/denials");
    await screen.findByText(/up to 5\.0 MB/);
    await user.upload(screen.getByLabelText("Choose file"), new File(["x"], "scan.png", { type: "image/png" }));
    expect(await screen.findByRole("img", { name: "Preview of the selected image" })).toHaveAttribute("src", expect.stringMatching(/^data:image\/png/));
  });

  it("can be cancelled while it is being sent, and tried again", async () => {
    const { user, calls } = await open("/denials");
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    await user.click(screen.getByRole("button", { name: "Cancel upload" }));
    expect(FakeXhr.made[0]!.abort).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("Upload cancelled. The file wasn't saved.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/denials")).toBe(false);
    expect(screen.getByRole("button", { name: "Upload and read" })).toBeEnabled();
  });

  it("can't be cancelled once everything was sent", async () => {
    const { user } = await open("/denials");
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    act(() => FakeXhr.made[0]!.upload.onload?.());
    expect(screen.queryByRole("button", { name: "Cancel upload" })).not.toBeInTheDocument();
  });

  it("explains a lost connection and sends the file again on request", async () => {
    const { user } = await open("/denials", { "POST /denials": () => json(201, notice()) });
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    act(() => FakeXhr.made[0]!.onerror?.());
    expect(await screen.findByText("Can't reach the IHSA service")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    FakeXhr.made[1]!.answer(201, DOC);
    expect(await screen.findByText("We have processed your document")).toBeInTheDocument();
  });

  it("doesn't store the file twice when only the next step failed", async () => {
    let n = 0;
    const { user } = await open("/denials", { "POST /denials": () => (n++ ? json(201, notice()) : apiError(503, "SERVICE_UNAVAILABLE")) });
    await user.upload(screen.getByLabelText("Choose file"), pdf());
    await user.click(screen.getByRole("button", { name: "Upload and read" }));
    FakeXhr.made[0]!.answer(201, DOC);
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("We have processed your document")).toBeInTheDocument();
    expect(FakeXhr.made).toHaveLength(1);
  });
});

describe("When reading fails", () => {
  it("suggests a clearer copy when the file itself is the problem", async () => {
    await open("/denials?notice=n-1", { "GET /denials/n-1": () => json(200, failed("UNREADABLE", null, "No readable text was found.")) });
    expect(await screen.findByText("The document couldn't be read")).toBeInTheDocument();
    expect(screen.getByText(/Reading the same file again will probably give the same result/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload a clearer copy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Request Human Support" })).toBeInTheDocument();
  });

  it("suggests reading again after a time-out", async () => {
    await open("/denials?notice=n-1", { "GET /denials/n-1": () => json(200, failed("FAILED", "TIMEOUT", "Processing took longer than the time limit.")) });
    expect(await screen.findByText(/The problem may have been temporary/)).toBeInTheDocument();
    expect(screen.getByText(/Processing took longer than the time limit\./, { selector: ".alert-body" })).toBeInTheDocument();
  });

  it("keeps following the notice after a lost connection", async () => {
    let n = 0;
    const { user } = await open("/denials?notice=n-1", { "GET /denials/n-1": () => {
      n += 1;
      if (n === 1) return json(200, notice({ status: "PROCESSING", stage: "CLASSIFYING", classification: null, fields: [] }));
      return n === 2 ? apiError(503, "SERVICE_UNAVAILABLE") : json(200, notice());
    } });
    await user.click(await screen.findByRole("button", { name: "Try again" }, { timeout: 3000 }));
    expect(await screen.findByText("We have processed your document")).toBeInTheDocument();
  });

  it("shows no details of a notice that isn't the person's own", async () => {
    await open("/denials?notice=n-1", { "GET /denials/n-1": () => apiError(404, "RESOURCE_NOT_FOUND") });
    expect(await screen.findByText("Not found")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Denial notice" })).not.toBeInTheDocument();
  });
});

describe("Languages", () => {
  const shape = (v: unknown): unknown => (Array.isArray(v) ? v.length : v && typeof v === "object" ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, shape(x)])) : typeof v);
  it("has every label in Telugu and Hindi", () => {
    expect(shape({ ...DENIAL_TEXT.te, warnings: 0 })).toEqual(shape({ ...DENIAL_TEXT.en, warnings: 0 }));
    expect(shape({ ...DENIAL_TEXT.hi, warnings: 0 })).toEqual(shape({ ...DENIAL_TEXT.en, warnings: 0 }));
    expect(Object.keys(ERROR_TEXT.te)).toEqual(Object.keys(ERROR_TEXT.hi));
  });

  it.each(["te", "hi"] as const)("leaves no English label behind in %s", (lang) => {
    const flat = (v: unknown): string[] => (typeof v === "string" ? [v] : typeof v === "function" ? [String((v as (...a: unknown[]) => unknown)("1", "2", 3))] : v && typeof v === "object" ? Object.values(v).flatMap(flat) : []);
    const allowed = /\b(PDF|PNG|JPEG|OCR|Documents)\b/g;
    expect(flat(DENIAL_TEXT[lang]).filter((x) => /[A-Za-z]{2,}/.test(x.replace(allowed, "")))).toEqual([]);
  });

  it("changes the whole page, keeps the notice's own words, and says the labels weren't checked", async () => {
    const { user } = await open("/denials?notice=n-1");
    await screen.findByText("We have processed your document");
    await chooseLanguage(user, "తెలుగు");
    const t = DENIAL_TEXT.te;
    expect(screen.getByRole("heading", { name: t.pageTitle })).toBeInTheDocument();
    expect(screen.getByText(t.processedTitle)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: t.confirm })).toBeInTheDocument();
    expect(screen.getByText(t.translationNote)).toBeInTheDocument();
    expect(screen.getByText("The service is not listed.")).toBeInTheDocument();
    expect(screen.queryByText("Denial help", { selector: "h1" })).not.toBeInTheDocument();
  });

  it("explains errors in the chosen language", async () => {
    sessionStorage.setItem("ihsa.explanation-language", "hi");
    await open("/denials?notice=n-1", { "GET /denials/n-1": () => apiError(404, "RESOURCE_NOT_FOUND") });
    expect(await screen.findByText(ERROR_TEXT.hi["404"]!.message)).toBeInTheDocument();
  });

  it("follows the assistant's language", async () => {
    const { user } = await open("/chat");
    await user.selectOptions(await screen.findByRole("combobox", { name: "Language" }), "hi");
    await user.click(screen.getByRole("button", { name: DENIAL_TEXT.hi.cardTitle }));
    expect(await screen.findByRole("heading", { name: DENIAL_TEXT.hi.pageTitle })).toBeInTheDocument();
  });

  it("stays in the language it shows when the explanation exists in it", async () => {
    await open("/denials?notice=n-1&view=explanation", { ...explainedRoutes, [`GET ${X}`]: ({ url }) => json(200, explanation({ language: url.searchParams.get("language") === "en" ? "en" : "te" })) });
    expect(await screen.findByRole("region", { name: "What this notice means" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Denial help" })).toBeInTheDocument();
  });

  it("follows the explanation when it was only written in another language", async () => {
    const { calls } = await open("/denials?notice=n-1&view=explanation", { ...explainedRoutes, [`GET ${X}`]: ({ url }) => (url.searchParams.get("language") ? apiError(404, "EXPLANATION_NOT_PREPARED") : json(200, explanation({ language: "te" }))) });
    expect(await screen.findByRole("heading", { name: DENIAL_TEXT.te.pageTitle })).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === X)).toBe(false);
  });

  it("keeps only the language in browser storage", async () => {
    const { user } = await open("/denials?notice=n-1");
    await screen.findByText("We have processed your document");
    await chooseLanguage(user, "हिन्दी");
    expect(JSON.stringify({ ...sessionStorage, ...localStorage })).not.toMatch(/not listed|SYN-CLM|n-1\.pdf/);
  });
});

describe("History", () => {
  const explained = { status: "LIMITED" as const, language: "te" as const, languages: ["en" as const, "te" as const], human_review: "RECOMMENDED" as const, created_at: at };
  it("shows every column and what can be opened", async () => {
    await open("/denials/history", { "GET /denials": () => json(200, { items: [
      summary("a", { status: "DETAILS_CONFIRMED", explanation_state: explained }),
      summary("b", { status: "SUPPORT_REQUESTED", support_case: { case_id: "c-1", case_number: "CASE-7", status: "IN_PROGRESS" } }),
    ], next_cursor: null }) });
    const row = (await screen.findByRole("button", { name: "a.pdf" })).closest("tr")!;
    for (const text of ["SYN-CLM-1", "Claim denial notice", "Explanation ready", "Some evidence is missing", "English", "తెలుగు", "Review by a person recommended"]) expect(row).toHaveTextContent(text);
    expect(within(row).getByRole("link", { name: "Questions: a.pdf" })).toHaveAttribute("href", "/denials?notice=a&view=explanation&part=questions");
    const other = screen.getByRole("button", { name: "b.pdf" }).closest("tr")!;
    expect(other).toHaveTextContent("CASE-7 (in progress)");
    expect(other).toHaveTextContent("Not explained yet");
    expect(within(other).getByRole("link", { name: "Case: b.pdf" })).toHaveAttribute("href", "/cases?case=c-1");
    expect(within(other).queryByRole("link", { name: /Explanation/ })).not.toBeInTheDocument();
  });

  it("loads more, and keeps what is shown when that fails", async () => {
    let n = 0;
    const { user } = await open("/denials/history", { "GET /denials": ({ url }) => {
      if (!url.searchParams.get("cursor")) return json(200, { items: [summary("a")], next_cursor: "next" });
      return n++ ? json(200, { items: [summary("b")], next_cursor: null }) : apiError(500, "INTERNAL_ERROR");
    } });
    await user.click(await screen.findByRole("button", { name: "Load more" }));
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "b.pdf" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "a.pdf" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("says when there is nothing yet", async () => {
    await open("/denials/history");
    expect(await screen.findByText("No denial notices yet")).toBeInTheDocument();
    expect(await screen.findByText(/listed here for 21 days/)).toBeInTheDocument();
  });

  it("isn't available to an administrator", async () => {
    const { calls } = await open("/denials/history", { "GET /admin/metrics": () => apiError(500, "X") }, "ADMIN");
    await waitFor(() => expect(screen.queryByText("Your denial notices")).not.toBeInTheDocument());
    expect(calls.some((c) => c.path === "/denials")).toBe(false);
  });
});

const POLICY: ExplanationSource = {
  source_id: "E2", kind: "AUTHORIZATION_REQUIREMENT", title: "Synthetic Policy", document_id: "k-1", document_type: "AUTHORIZATION_POLICY", page_number: 3, section: "When it is needed", version: "2.0",
  policy_identifier: null, applicability_status: "APPLICABLE", traceability: "PAGE", supporting_text: "Imaging needs prior authorization.", opens_in: "PLAN_DOCUMENT",
};
const explanation = (extra: Partial<DenialExplanation> = {}): DenialExplanation => ({
  explanation_id: "x-1", denial_id: "n-1", denial_document_id: "d-n-1", package_id: "p", language: "en", status: "LIMITED", evidence_status: "PARTIAL", generation_method: "FIXED_TEXT",
  validation: { status: "PASSED", sentences_checked: 1, problems: [], sources: { in_file: 0, in_stored_text: 1, from_records: 0, not_found: 0 } }, human_review: "RECOMMENDED",
  summary: [{ sentence_id: "S", text: "A rule applies.", wording: "FIXED", basis: "POLICY", source_ids: ["E2"], original_text: null }], sections: [], sources: [POLICY],
  escalation: { recommended: true, reasons: ["EVIDENCE_CONFLICTS"], denial_document_id: "d-n-1", evidence_status: "PARTIAL", missing_information: [], source_ids: [], support_category: "CLAIM_INQUIRY", support_case: null },
  suggested_questions: [], is_current: true, records_withheld: false, created_at: at, data_environment: "SYNTHETIC_PROTOTYPE", ...extra,
});
const X = "/denials/n-1/explanation";
const explainedRoutes = { "GET /denials/n-1": () => json(200, notice({ status: "DETAILS_CONFIRMED", confirmed_at: at })), [`GET ${X}`]: () => json(200, explanation()), [`GET ${X}/questions`]: () => json(200, { items: [] }) };
const cited = { document_id: "k-1", title: "Synthetic Policy", version: "2.0", document_type: "AUTHORIZATION_POLICY", effective_date: "2026-01-01", expiration_date: null, policy_identifier: null, is_latest_version: false, data_environment: "SYNTHETIC_PROTOTYPE",
  sections: [{ heading: "Scope", page: 1, text: "This policy covers <b>imaging</b>.", chunk_ids: ["1"] }, { heading: "When it is needed", page: 3, text: "First.\nImaging needs prior\nauthorization. Last.", chunk_ids: ["2"] }] };

describe("Plan documents behind a citation", () => {
  it("opens the cited document at its section with the words marked", async () => {
    const { user } = await open("/denials?notice=n-1&view=explanation&part=sources", { ...explainedRoutes, "GET /denials/n-1/cited-documents/k-1": () => json(200, cited) });
    const source = (await screen.findByText("Synthetic Policy")).closest("details")!;
    await user.click(source.querySelector("summary")!);
    await user.click(within(source).getByRole("button", { name: "Show this in the plan document" }));
    await waitFor(() => expect(source.querySelector("mark")).toHaveTextContent("Imaging needs prior authorization."));
    expect(source.querySelector("mark")!.closest("[data-at]")).toHaveTextContent("When it is needed · page 3");
    expect(within(source).getByText(/A newer version of this document exists/)).toBeInTheDocument();
    expect(source.querySelector(".source-page b")).toBeNull();
  });

  it("still shows the quoted passage when the document can't be opened", async () => {
    const { user } = await open("/denials?notice=n-1&view=explanation&part=sources", { ...explainedRoutes, "GET /denials/n-1/cited-documents/k-1": () => apiError(404, "RESOURCE_NOT_FOUND") });
    const source = (await screen.findByText("Synthetic Policy")).closest("details")!;
    await user.click(source.querySelector("summary")!);
    await user.click(within(source).getByRole("button", { name: "Show this in the plan document" }));
    expect(await within(source).findByText("Not found")).toBeInTheDocument();
    expect(within(source).getByText("Imaging needs prior authorization.")).toBeInTheDocument();
    expect(source.querySelector("summary")).toHaveTextContent("page 3");
  });

  it("goes to the questions when asked to", async () => {
    await open("/denials?notice=n-1&view=explanation&part=questions", explainedRoutes);
    await waitFor(() => expect(screen.getByLabelText("Your question")).toHaveFocus());
  });
});

describe("After an explanation is written", () => {
  it("updates the list of notices", async () => {
    let written = false;
    const state = { status: "READY" as const, language: "en" as const, languages: ["en" as const], human_review: "NOT_NEEDED" as const, created_at: at };
    const { user } = await open("/denials?notice=n-1&view=explanation", {
      ...explainedRoutes, [`GET ${X}`]: () => apiError(404, "EXPLANATION_NOT_PREPARED"), [`POST ${X}`]: () => { written = true; return json(201, explanation()); },
      "GET /denials": () => json(200, { items: [summary("n-1", { status: "DETAILS_CONFIRMED", explanation_state: written ? state : null })], next_cursor: null }),
    });
    await user.click(await screen.findByRole("button", { name: "Explain this notice" }));
    expect(await within(screen.getByRole("table")).findByText("Explanation ready")).toBeInTheDocument();
  });
});

describe("Asking for a person", () => {
  const link = (already_open = false) => ({ case: { case_id: "c-1", case_number: "CASE-2026-000009", status: "OPEN" }, already_open });

  it("offers the reasons, starts from the likely one, and confirms only after the case exists", async () => {
    let asked = false;
    const { user, calls } = await open("/denials?notice=n-1", {
      "GET /denials/n-1": () => json(200, notice({ fields: [{ ...reason, status: "NEEDS_MANUAL_REVIEW", issue: "CONFLICTING_VALUES" }], support_case: asked ? { case_id: "c-1", case_number: "CASE-2026-000009", status: "OPEN" } : null })),
      "POST /denials/n-1/support-case": () => { asked = true; return json(201, link()); },
    });
    await user.click(await screen.findByRole("button", { name: "Request Human Support" }));
    const dialog = within(screen.getByRole("dialog"));
    const choice = dialog.getByLabelText("Why do you need a person?");
    expect(within(choice).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "The denial reason is unclear", "Policy information is missing", "The evidence conflicts", "The document is unreadable", "I disagree with the reason or the explanation", "I need more help"]);
    expect(choice).toHaveValue("EVIDENCE_CONFLICTS");
    expect(dialog.getByText(/no appeal is filed/)).toBeInTheDocument();
    expect(screen.queryByText(/CASE-2026-000009/)).not.toBeInTheDocument();
    await user.click(dialog.getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Support case CASE-2026-000009 was created.")).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/support-case"))?.body).toEqual({ reason: "EVIDENCE_CONFLICTS" });
    expect(await screen.findByRole("link", { name: "See this case" })).toHaveAttribute("href", "/cases?case=c-1");
    expect(screen.queryByRole("button", { name: "Request Human Support" })).not.toBeInTheDocument();
  });

  it("sends one request however often the button is pressed, and says when a case was already open", async () => {
    let release: (r: Response) => void = () => undefined;
    const { user, calls } = await open("/denials?notice=n-1", { "POST /denials/n-1/support-case": () => new Promise<Response>((r) => (release = r)) });
    await user.click(await screen.findByRole("button", { name: "Request Human Support" }));
    const send = within(screen.getByRole("dialog")).getByRole("button", { name: "Send request" });
    await user.dblClick(send);
    await user.click(send);
    expect(calls.filter((c) => c.path.endsWith("/support-case"))).toHaveLength(1);
    act(() => release(json(200, link(true))));
    expect(await screen.findByText("Support case CASE-2026-000009 is already open for this notice.")).toBeInTheDocument();
  });

  it("claims no case when the request fails", async () => {
    const { user } = await open("/denials?notice=n-1", { "POST /denials/n-1/support-case": () => apiError(500, "INTERNAL_ERROR") });
    await user.click(await screen.findByRole("button", { name: "Request Human Support" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Send request" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText(/Support case CASE/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Request Human Support" })).toBeInTheDocument();
  });

  it("says why a person is suggested for an explanation", async () => {
    const { user } = await open("/denials?notice=n-1&view=explanation", explainedRoutes);
    await user.click(await screen.findByRole("button", { name: "Request Human Support" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText("Review by a person recommended: The evidence conflicts.")).toBeInTheDocument();
    expect(dialog.getByLabelText("Why do you need a person?")).toHaveValue("EVIDENCE_CONFLICTS");
  });
});
