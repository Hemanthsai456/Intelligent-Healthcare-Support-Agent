// The explanation of a denial notice: parts and sources, languages, questions, hand-off, and what happens on errors.
import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { DenialExplanation } from "../features/denials/DenialExplanation";
import { DENIAL_TEXT } from "../features/denials/denial-i18n";
import { EXPLANATION_TEXT } from "../features/denials/explanation-i18n";
import { apiError, authRoutes, json, mockApi, type Handler } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";
import type { DenialDetail, DenialExplanation as Explanation, ExplanationSentence, NoticeAnswer } from "../types/api";

const at = "2026-12-30T10:00:00Z";
const field = { field_name: "denial_reason", group: "DENIAL", required: true, status: "SATISFIED", issue: null, message: null, extracted_value: "No authorization.", normalized_value: null, confidence: 0.9, source: null, conflicting_values: [], correction: null };
const notice = (extra: Partial<DenialDetail> = {}) => ({
  denial_id: "n-1", document_id: "d-1", original_filename: "notice.pdf", chosen_type: "MEDICAL_CLAIM", notice_type: "CLAIM_DENIAL_NOTICE", status: "DETAILS_CONFIRMED", stage: "COMPLETED",
  reference_number: null, notice_date: null, support_case: null, created_at: at, updated_at: at, data_environment: "SYNTHETIC_PROTOTYPE", error_detail: null,
  classification: { status: "DETECTED", notice_type: "CLAIM_DENIAL_NOTICE", confidence: 0.9, evidence: [], confirmed_notice_type: null }, confirmed_at: at, fields: [field],
  statements: { reasons: [], unmatched_reason_codes: [], missing_documents: [], information_requests: [], appeal_instructions: [], contact: [] },
  warnings: [], unreadable_pages: [], related_documents: [], can_edit: true,
  processing_history: [{ job_id: "j", status: "COMPLETED", stage: "COMPLETED", error_code: null, error_detail: null, pages_text_layer: 1, pages_ocr: 0, created_at: at, completed_at: at }], ...extra,
});
const line = (sentence_id: string, text: string, extra: Partial<ExplanationSentence> = {}): ExplanationSentence => ({ sentence_id, text, basis: "GUIDANCE", source_ids: [], original_text: null, wording: "FIXED", ...extra });
const E1 = { source_id: "E1", kind: "DENIAL_NOTICE", title: "notice.pdf", document_id: "d-1", document_type: "DENIAL_NOTICE", page_number: 1, section: null, version: null, policy_identifier: null, applicability_status: null, traceability: "PAGE" as const, supporting_text: "Prior authorization was not obtained.", opens_in: "UPLOADED_DOCUMENT" as const };
const E2 = { ...E1, source_id: "E2", kind: "AUTHORIZATION_REQUIREMENT", title: "Synthetic Authorization Policy", document_id: "k-1", document_type: "AUTHORIZATION_POLICY", version: "2.0", page_number: 3, section: "When it is needed", applicability_status: "APPLICABLE", supporting_text: "Imaging needs prior authorization.", opens_in: null };
const explanation = (extra: Partial<Explanation> = {}): Explanation => ({
  explanation_id: "x-1", denial_id: "n-1", denial_document_id: "d-1", package_id: "p-1", language: "en", status: "READY", evidence_status: "SUFFICIENT_EVIDENCE", generation_method: "FIXED_TEXT",
  validation: { status: "PASSED", sentences_checked: 9, problems: [], sources: { in_file: 2, in_stored_text: 0, from_records: 0, not_found: 0 } }, human_review: "NOT_NEEDED",
  summary: [line("F0", "The plan says permission was missing.", { basis: "NOTICE", source_ids: ["E1"] })],
  sections: [
    { key: "happened", title: "What happened?", sentences: [line("F1", "A claim was denied.", { basis: "NOTICE", source_ids: ["E1"] })] },
    { key: "why", title: "Why was it denied?", sentences: [
      line("F2", "The notice points to a problem with prior authorization.", { basis: "NOTICE", source_ids: ["E1"], original_text: "Prior authorization was not obtained." }),
      line("F3", "A plan document has a rule about this.", { basis: "POLICY", source_ids: ["E2"], original_text: "Imaging needs prior authorization." })] },
    { key: "means", title: "What does this mean for you?", sentences: [line("F4", "We can't tell you whether you have to pay anything.")] },
    { key: "missing", title: "What information is missing?", sentences: [line("F5", "We didn't notice any missing information.")] },
    { key: "next", title: "What can you do next?", sentences: [line("F6", "Ask your provider's office.")] },
    { key: "important", title: "Important information", sentences: [line("F7", "We didn't find an appeal deadline.", { basis: "UNAVAILABLE" })] }],
  sources: [E1, E2],
  escalation: { recommended: false, reasons: [], denial_document_id: "d-1", evidence_status: "SUFFICIENT_EVIDENCE", missing_information: [], source_ids: ["E1", "E2"], support_category: "CLAIM_INQUIRY", support_case: null },
  suggested_questions: ["Why was this denied?"], is_current: true, records_withheld: false, created_at: at, data_environment: "SYNTHETIC_PROTOTYPE", ...extra,
});
const answer = (extra: Partial<NoticeAnswer> = {}): NoticeAnswer => ({
  message_id: "m-1", question: "Why was this denied?", topic: "WHY", answer_type: "DOCUMENT_GROUNDED", language: "en",
  sentences: [line("A1", "Permission was missing.", { basis: "NOTICE", source_ids: ["E1"], original_text: "Prior authorization was not obtained." })],
  sources: [E1], generation_method: "FIXED_TEXT", escalation_reason: null, suggested_questions: ["What is missing?"], created_at: at, data_environment: "SYNTHETIC_PROTOTYPE", ...extra,
});
const PATH = "/denials/n-1/explanation";
const routes = (more: Record<string, Handler> = {}): Record<string, Handler> => ({
  ...authRoutes("MEMBER"), "GET /denials": () => json(200, { items: [] }), "GET /documents": () => json(200, { items: [], next_cursor: null }),
  "GET /denials/n-1": () => json(200, notice()), [`GET ${PATH}`]: () => json(200, explanation()), [`GET ${PATH}/questions`]: () => json(200, { items: [] }), ...more,
});
async function open(more: Record<string, Handler> = {}) {
  const mock = mockApi(routes(more));
  const ctx = await renderSignedIn();
  ctx.navigate("/denials?notice=n-1&view=explanation");
  return { ...ctx, ...mock };
}
const posts = (calls: { method: string; path: string; body?: unknown }[]) => calls.filter((c) => c.method === "POST" && c.path.startsWith("/denials/"));
const region = () => screen.findByRole("region", { name: "What this notice means" });

describe("Denial explanation", () => {
  it("has the same labels in every language", () => {
    const shape = (v: object): unknown => Object.entries(v).map(([k, x]) => [k, typeof x === "object" ? shape(x as object) : typeof x]);
    expect(shape(EXPLANATION_TEXT.te)).toEqual(shape(EXPLANATION_TEXT.en));
    expect(shape(EXPLANATION_TEXT.hi)).toEqual(shape(EXPLANATION_TEXT.en));
  });

  it("starts on request and shows every part with the original wording apart", async () => {
    const { user, calls } = await open({ [`GET ${PATH}`]: () => apiError(404, "EXPLANATION_NOT_PREPARED"), [`POST ${PATH}`]: () => json(201, explanation()) });
    await user.click(await screen.findByRole("button", { name: "Explain this notice" }));
    for (const name of ["What happened?", "Why was it denied?", "What does this mean for you?", "What information is missing?", "What can you do next?", "Important information"])
      expect(await screen.findByRole("region", { name })).toBeInTheDocument();
    const why = screen.getByRole("region", { name: "Why was it denied?" });
    expect(within(why).getByText("Prior authorization was not obtained.").tagName).toBe("BLOCKQUOTE");
    expect(within(why).getByText("Stated in the notice")).toBeInTheDocument();
    expect(within(why).getByText("Stated in a plan document")).toBeInTheDocument();
    expect(posts(calls)[0]?.body).toEqual({ language: "en", regenerate: false });
  });

  it("opens the source behind a sentence and marks the words on the page", async () => {
    const { user } = await open({ "GET /documents/d-1/text": () => json(200, { document_id: "d-1", pages: [{ page_number: 1, text: "Notice\nPrior authorization was\nnot obtained. <b>x</b>", readable: true, handwritten: false, unclear_words: [] }] }) });
    const why = within(await screen.findByRole("region", { name: "Why was it denied?" }));
    await user.click(why.getByRole("button", { name: /Sources 2: Synthetic Authorization Policy, version 2.0 · page 3/ }));
    const policy = screen.getByText("Synthetic Authorization Policy").closest("details")!;
    expect(policy).toHaveAttribute("open");
    expect(policy.querySelector("summary")).toHaveFocus();
    expect(within(policy).queryByRole("button", { name: "Show this page of the document" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show this page of the document" }));
    await waitFor(() => expect(document.querySelector("mark")).toHaveTextContent("Prior authorization was not obtained."));
    expect(document.querySelector(".source-page b")).toBeNull();
  });

  it("changes the language but never the quoted words", async () => {
    const { user, calls } = await open({ [`POST ${PATH}`]: () => json(201, explanation({ language: "te", explanation_id: "x-2", summary: [line("F0", "అనుమతి లేదు.", { basis: "NOTICE", source_ids: ["E1"] })] })) });
    await region();
    await user.click(screen.getByRole("button", { name: "తెలుగు" }));
    expect(await screen.findByText("అనుమతి లేదు.")).toBeInTheDocument();
    expect(posts(calls)[0]?.body).toEqual({ language: "te", regenerate: false });
    expect(screen.getByRole("button", { name: "తెలుగు" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getAllByText("Prior authorization was not obtained.").length).toBeGreaterThan(0);
  });

  it("keeps the old text and language when a language fails", async () => {
    const { user } = await open({ [`POST ${PATH}`]: () => apiError(429, "RATE_LIMITED") });
    await region();
    await user.click(screen.getByRole("button", { name: "हिन्दी" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("The plan says permission was missing.")).toBeInTheDocument();
  });

  it("says when something changed and when a person should look", async () => {
    const { user, calls } = await open({
      [`GET ${PATH}`]: () => json(200, explanation({ is_current: false, status: "NEEDS_REVIEW", human_review: "RECOMMENDED", validation: { ...explanation().validation, status: "PASSED_WITH_REMOVALS" } })),
      [`POST ${PATH}`]: () => json(201, explanation()),
    });
    expect(await screen.findByText("Review by a person recommended")).toBeInTheDocument();
    expect(screen.getByText(/didn't pass and were left out/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Update the explanation" }));
    await waitFor(() => expect(screen.queryByText(/Something changed/)).not.toBeInTheDocument());
    expect(posts(calls)).toHaveLength(1);
  });

  it("answers questions with sources and keeps earlier ones", async () => {
    const { user, calls } = await open({ [`GET ${PATH}/questions`]: () => json(200, { items: [answer({ message_id: "m-0", question: "Earlier question" })] }), [`POST ${PATH}/questions`]: () => json(200, answer({ message_id: "m-2", question: "Tell me more" })) });
    const box = within(await screen.findByRole("region", { name: "Ask about this notice" }));
    expect(await box.findByText("Earlier question")).toBeInTheDocument();
    await user.type(box.getByLabelText("Your question"), "Tell me more{Enter}");
    expect(await box.findByText("Tell me more")).toBeInTheDocument();
    expect(box.getAllByText("Permission was missing.")).toHaveLength(2);
    expect(box.getByLabelText("Your question")).toHaveValue("");
    await user.click(box.getByRole("button", { name: "What is missing?" }));
    await waitFor(() => expect(posts(calls)).toHaveLength(2));
    expect(posts(calls)[1]!.body).toMatchObject({ message: "What is missing?", language: "en" });
  });

  it("keeps a failed question and sends it again under the same id", async () => {
    let n = 0;
    const { user, calls } = await open({ [`POST ${PATH}/questions`]: () => (n++ ? json(200, answer()) : apiError(500, "INTERNAL_ERROR")) });
    const input = await screen.findByLabelText("Your question");
    await user.type(input, "Why?{Enter}");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(input).toHaveValue("Why?");
    await user.click(screen.getByRole("button", { name: "Ask" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    const ids = posts(calls).map((c) => (c.body as { client_message_id: string }).client_message_id);
    expect(ids).toHaveLength(2);
    expect(ids[0]).toBe(ids[1]);
  });

  it("offers a person and reports a case only after it exists", async () => {
    const { user, calls } = await open({
      [`POST ${PATH}/questions`]: () => json(200, answer({ topic: "DISPUTE", answer_type: "UNSUPPORTED_REQUEST", escalation_reason: "CUSTOMER_DISPUTES_REASON" })),
      [`POST ${PATH}/escalate`]: () => json(201, { case: { case_id: "c-1", case_number: "CASE-2026-000007", status: "OPEN" }, already_open: false, conversation_shared: false }),
    });
    await user.click(await screen.findByRole("button", { name: "Why was this denied?" }));
    const answered = within(await screen.findByRole("group", { name: "Answer" }));
    await user.click(answered.getByRole("button", { name: "Request Human Support" }));
    const dialog = within(screen.getByRole("dialog"));
    expect(dialog.getByText(/Nothing is sent to the insurer/)).toBeInTheDocument();
    expect(screen.queryByText(/CASE-2026-000007/)).not.toBeInTheDocument();
    await user.click(dialog.getByRole("checkbox"));
    await user.type(dialog.getByRole("textbox"), "I had approval");
    await user.click(dialog.getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Support case CASE-2026-000007 was created.")).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/escalate"))?.body).toEqual({ reason: "CUSTOMER_DISPUTES_REASON", include_conversation: false, note: "I had approval" });
    expect(screen.queryByRole("button", { name: "Request Human Support" })).not.toBeInTheDocument();
  });

  it("switches between the details and the explanation, also with the keyboard", async () => {
    const { user } = await open();
    await region();
    screen.getByRole("tab", { name: "Explanation" }).focus();
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Check the details" })).toHaveFocus();
    expect(screen.queryByRole("region", { name: "What this notice means" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "See the explanation" }));
    expect(await region()).toBeInTheDocument();
  });

  it("shows an agent the English version without questions or buttons, and the latest one when there is none", async () => {
    const seen: string[] = [];
    mockApi({ [`GET ${PATH}`]: ({ url }) => {
      seen.push(url.search);
      return url.search ? apiError(404, "EXPLANATION_NOT_PREPARED") : json(200, explanation({ language: "hi" }));
    } });
    render(<MemoryRouter><DenialExplanation denialId="n-1" readOnly /></MemoryRouter>);
    expect(await screen.findByRole("region", { name: EXPLANATION_TEXT.hi.title })).toBeInTheDocument();
    expect(seen).toEqual(["?language=en", ""]);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: DENIAL_TEXT.hi.askPerson })).not.toBeInTheDocument();
  });

  it("opens again in the language that was chosen, not the one written last", async () => {
    sessionStorage.setItem("ihsa.explanation-language", "en");
    mockApi({
      [`GET ${PATH}`]: ({ url }) => json(200, explanation({ language: url.searchParams.get("language") === "en" ? "en" : "hi" })),
      [`GET ${PATH}/questions`]: () => json(200, { items: [] }),
    });
    render(<MemoryRouter><DenialExplanation denialId="n-1" /></MemoryRouter>);
    expect(await screen.findByRole("region", { name: EXPLANATION_TEXT.en.title })).toBeInTheDocument();
  });

  it("tells an agent when statements from the member's records are left out, without an empty part", async () => {
    const e = explanation({ records_withheld: true });
    e.sections = e.sections.map((x) => (x.key === "missing" ? { ...x, sentences: [] } : x));
    mockApi({ [`GET ${PATH}`]: () => json(200, e) });
    render(<MemoryRouter><DenialExplanation denialId="n-1" readOnly /></MemoryRouter>);
    expect(await screen.findByText(/doesn't give access to those records/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "What information is missing?" })).not.toBeInTheDocument();
  });
});
