// Denial Explanation Assistant, Phase 6: the review queue, the agent's workspace on a case, and what the customer sees.
import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { REVIEW_TEXT } from "../features/denials/review-i18n";
import { apiError, authRoutes, json, ME, mockApi, type Handler } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";
import type { CaseDetail, DenialDetail, DenialField, DenialReviewState, ReviewQueueRow } from "../types/api";

const at = "2026-12-30T10:00:00Z";
const src = (page: number) => ({ document_id: "d-1", filename: "n.pdf", page, span_start: null, span_end: null, method: "TEXT_LAYER" as const });
const field = (extra: Partial<DenialField>): DenialField => ({
  field_name: "denial_reason", group: "DENIAL", required: true, status: "SATISFIED", issue: null, message: null, extracted_value: "The service is not listed.",
  normalized_value: null, confidence: 0.9, source: src(1), conflicting_values: [], correction: null, ...extra,
});
const DATE = field({
  field_name: "date_of_service", group: "MEMBER_AND_CLAIM", status: "NEEDS_MANUAL_REVIEW", issue: "CONFLICTING_VALUES", extracted_value: null,
  conflicting_values: [{ value: "2026-12-10", source: src(1) }, { value: "2026-12-12", source: src(2) }],
});
const NOTICE: DenialDetail = {
  denial_id: "n-1", document_id: "d-1", original_filename: "n.pdf", chosen_type: "MEDICAL_CLAIM", notice_type: "CLAIM_DENIAL_NOTICE", status: "SUPPORT_REQUESTED", stage: "COMPLETED",
  reference_number: null, notice_date: null, support_case: { case_id: "c-1", case_number: "CASE-2026-000009", status: "IN_PROGRESS" }, explanation_state: null, created_at: at, updated_at: at,
  last_activity_at: at, data_environment: "SYNTHETIC_PROTOTYPE", error_detail: null, confirmed_at: null, fields: [field({}), DATE], warnings: [], unreadable_pages: [], related_documents: [], can_edit: false,
  processing_history: [{ job_id: "j-1", status: "COMPLETED", stage: "COMPLETED", error_code: null, error_detail: null, pages_text_layer: 2, pages_ocr: 0, created_at: at, completed_at: at }],
  classification: { status: "DETECTED", notice_type: "CLAIM_DENIAL_NOTICE", confidence: 0.9, evidence: [], confirmed_notice_type: null },
  statements: { reasons: [], unmatched_reason_codes: [], missing_documents: [], information_requests: [], appeal_instructions: [], contact: [] },
};
const CASE: CaseDetail = {
  case_id: "c-1", case_number: "CASE-2026-000009", category: "DOCUMENT_ISSUE", status: "IN_PROGRESS", escalation_reason: "USER_REQUESTED", summary: "Please look at this notice.", related_session_id: null,
  related_claim_number: null, resolution_note: null, version: 3, events: [], created_at: at, updated_at: at, data_environment: "SYNTHETIC_PROTOTYPE", view: "full",
  created_by: { display_name: "Priya Synthetic", role: "MEMBER" }, assigned_to: { id: ME.SUPPORT_AGENT.id, display_name: "Sam Reviewer" }, related_denial_id: "n-1", allowed_actions: ["add_note", "resolve", "escalate"],
};
const review = (extra: Partial<DenialReviewState> = {}): DenialReviewState => ({
  denial_id: "n-1", case: NOTICE.support_case, case_version: 3, can_review: true, triggers: ["FIELDS_CONFLICT", "PERSON_REQUESTED"],
  open_points: [{ field: "date_of_service", issue: "NEEDS_REVIEW" }, { field: "explanation", issue: "MISSING" }], findings: [], information_requests: [], explanations: [],
  data_environment: "SYNTHETIC_PROTOTYPE", ...extra,
});
const FINDING: DenialReviewState["findings"][number] = {
  entry_id: "e-1", field_name: "date_of_service", kind: "FIELD_CORRECTED", original_value: "2026-12-10 | 2026-12-12", reviewed_value: "2026-12-10", reason: "The claim line shows it.",
  source_page: 1, source_quote: "Date of service: 10 December 2026", evidence_check: "FOUND_ON_PAGE", reviewed_by: "Sam Reviewer", reviewed_at: at, is_current: true,
};
const HUMAN: DenialReviewState["explanations"][number] = {
  entry_id: "e-2", language: "en", text: "The notice says the service isn't on the plan's list.", value_check: "VALUES_IN_SOURCES", written_by: "Sam Reviewer", written_at: at, is_current: true,
};
const queueRow = (extra: Partial<ReviewQueueRow> = {}): ReviewQueueRow => ({
  case_id: "c-1", case_number: "CASE-2026-000009", case_status: "OPEN", denial_id: "abcdef12-0000", member_reference: "•••0001", notice_type: "CLAIM_DENIAL_NOTICE", reason_category: "NOT_COVERED",
  original_reason: null, appeal_deadline: null, content_withheld: true, extraction_status: "CONFLICTING_VALUES", evidence_status: null, explanation_status: "NEEDS_REVIEW", triggers: ["FIELDS_CONFLICT"],
  assigned_to: null, created_at: at, updated_at: at, ...extra,
});
const queue = (items: ReviewQueueRow[], total = items.length) => json(200, { items, total, data_environment: "SYNTHETIC_PROTOTYPE" });

async function open(path: string, role: keyof typeof ME, more: Record<string, Handler> = {}) {
  const mock = mockApi({
    ...authRoutes(role), "GET /denial-reviews": () => queue([queueRow()]), "GET /support-cases": () => json(200, { items: [], next_cursor: null }), "GET /support-cases/c-1": () => json(200, CASE),
    "GET /denials/n-1": () => json(200, NOTICE), "GET /denials/n-1/review": () => json(200, review()), "GET /denials": () => json(200, { items: [], next_cursor: null }),
    "GET /documents": () => json(200, { items: [], next_cursor: null }),
    "GET /documents/d-1/text": () => json(200, { document_id: "d-1", filename: "n.pdf", pages: [{ page_number: 1, text: "Page one <b>words</b>" }, { page_number: 2, text: "Page two words" }] }), ...more,
  });
  const ctx = await renderSignedIn();
  ctx.navigate(path);
  return { ...ctx, ...mock };
}
/** Pastes instead of typing key by key, which re-renders the whole case for every letter. */
const fill = async (user: { click: (e: Element) => Promise<void>; paste: (s: string) => Promise<void> }, box: HTMLElement, text: string) => {
  await user.click(box);
  await user.paste(text);
};
const workspace = () => screen.findByRole("region", { name: "Human review" });
const sent = (calls: { method: string; path: string; body: unknown }[], part: string) => calls.filter((c) => c.method === "POST" && c.path === `/denials/n-1/review/${part}`).map((c) => c.body);

afterEach(() => vi.unstubAllGlobals());

describe("review queue", () => {
  it("lists what the server returned, says what is withheld, and switches lists", async () => {
    const { user, fetchMock } = await open("/denial-reviews", "SUPPORT_AGENT", {
      "GET /denial-reviews": ({ url }) => url.searchParams.get("scope") === "queue" ? queue([queueRow()]) : queue([queueRow({ case_status: "IN_PROGRESS", assigned_to: "Sam Reviewer", content_withheld: false, original_reason: "The service is not listed." })]),
    });
    const waiting = await screen.findByRole("table", { name: "Waiting for an agent" });
    expect(within(waiting).getByText("Shown to the assigned agent")).toBeInTheDocument();
    expect(within(waiting).getByText("Details contradict each other")).toBeInTheDocument();
    expect(within(waiting).getByText("Conflicts")).toBeInTheDocument();
    expect(within(waiting).getByText("•••0001")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Assigned to me" }));
    expect(await screen.findByText("The service is not listed.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("scope=assigned"))).toBe(true);
  });

  it("pages through long lists", async () => {
    const { user, fetchMock } = await open("/denial-reviews", "SUPPORT_AGENT", { "GET /denial-reviews": () => queue([queueRow()], 45) });
    await user.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).includes("offset=20"))).toBe(true));
  });

  it("gives an administrator one list of everything open", async () => {
    const admin = await open("/denial-reviews", "ADMIN");
    expect(await screen.findByRole("table", { name: "Not closed yet" })).toBeInTheDocument();
    expect(admin.fetchMock.mock.calls.some(([u]) => String(u).includes("scope=all"))).toBe(true);
  });

  it("is not a page for a member", async () => {
    const member = await open("/denial-reviews", "MEMBER");
    expect(screen.queryByRole("heading", { name: "Denial reviews" })).not.toBeInTheDocument();
    expect(member.calls.some((c) => c.path === "/denial-reviews")).toBe(false);
  });
});

describe("review workspace", () => {
  it("shows the original page as plain text beside the details, with the points still open", async () => {
    const { user } = await open("/agent?case=c-1", "SUPPORT_AGENT");
    const box = await workspace();
    expect(within(box).getByText("Check: Date of service")).toBeInTheDocument();
    expect(await within(box).findByText("Page one <b>words</b>")).toBeInTheDocument();
    await user.click(within(box).getByRole("button", { name: "page 2" }));
    expect(within(box).getByText("Page two words")).toBeInTheDocument();
  });

  it("saves a correction with its evidence and the versions it was based on", async () => {
    const { user, calls } = await open("/agent?case=c-1", "SUPPORT_AGENT", {
      "POST /denials/n-1/review/fields": () => json(201, review({ findings: [FINDING], open_points: [{ field: "explanation", issue: "MISSING" }] })),
    });
    const box = await workspace();
    await user.click(within(box).getByRole("button", { name: "Correct: Date of service" }));
    const save = within(box).getByRole("button", { name: "Save correction" });
    expect(save).toBeDisabled();
    await fill(user, within(box).getByLabelText("Correct value"), "2026-12-10");
    await fill(user, within(box).getByLabelText(/Words in the notice/), "Date of service: 10 December 2026");
    await fill(user, within(box).getByLabelText(/Why it is corrected/), "The claim line shows it.");
    await user.click(save);
    expect(await within(box).findByText(/saved next to the original value/)).toBeInTheDocument();
    expect(sent(calls, "fields")).toEqual([{
      case_version: 3, job_id: "j-1", field_name: "date_of_service", kind: "FIELD_CORRECTED", value: "2026-12-10", source_page: 1, source_quote: "Date of service: 10 December 2026", reason: "The claim line shows it.",
    }]);
    expect(within(box).queryByText("Check: Date of service")).not.toBeInTheDocument();
  });

  it("asks for a reason before conflicting values are confirmed", async () => {
    const { user, calls } = await open("/agent?case=c-1", "SUPPORT_AGENT", { "POST /denials/n-1/review/fields": () => json(201, review()) });
    const box = await workspace();
    await user.click(within(box).getByRole("button", { name: "Confirm: Date of service" }));
    expect(sent(calls, "fields")).toEqual([]);
    await fill(user, within(box).getByLabelText(/What did you find/), "Two visits, both dates are right.");
    await user.click(within(box).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent(calls, "fields")).toEqual([expect.objectContaining({ kind: "FIELD_CONFIRMED", reason: "Two visits, both dates are right." })]));
  });

  it("names values that aren't in the sources and sends them only after the agent confirms", async () => {
    let tries = 0;
    const { user, calls } = await open("/agent?case=c-1", "SUPPORT_AGENT", {
      "POST /denials/n-1/review/explanation": () => tries++ === 0
        ? json(422, { error: { code: "VALUES_NOT_IN_SOURCES", message: "Check these.", details: [{ field: "text", issue: "$950" }], request_id: "r" } })
        : json(201, review({ explanations: [{ ...HUMAN, value_check: "VALUES_CONFIRMED_BY_REVIEWER" }] })),
    });
    const box = await workspace();
    await user.click(within(box).getByText("Write an explanation for the customer"));
    await fill(user, within(box).getByLabelText("Explanation for the customer"), "The notice shows an amount of $950 for this.");
    await user.click(within(box).getByRole("button", { name: "Add explanation" }));
    expect(await within(box).findByText("$950")).toBeInTheDocument();
    expect(within(box).getByRole("button", { name: "Add explanation" })).toBeDisabled();
    await user.click(within(box).getByRole("checkbox"));
    await user.click(within(box).getByRole("button", { name: "Add explanation" }));
    expect(await within(box).findByRole("article", { name: "Written by a person" })).toBeInTheDocument();
    expect(sent(calls, "explanation").map((b) => (b as { values_confirmed: boolean }).values_confirmed)).toEqual([false, true]);
  });

  it("keeps what was typed when the server refuses the wording", async () => {
    const { user } = await open("/agent?case=c-1", "SUPPORT_AGENT", { "POST /denials/n-1/review/explanation": () => apiError(422, "EXPLANATION_NOT_ALLOWED", "It promises a result.") });
    const box = await workspace();
    await user.click(within(box).getByText("Write an explanation for the customer"));
    await fill(user, within(box).getByLabelText("Explanation for the customer"), "Your appeal will succeed for certain.");
    await user.click(within(box).getByRole("button", { name: "Add explanation" }));
    expect(await within(box).findByRole("alert")).toBeInTheDocument();
    expect(within(box).getByLabelText("Explanation for the customer")).toHaveValue("Your appeal will succeed for certain.");
  });

  it("sends a request with every item", async () => {
    const { user, calls } = await open("/agent?case=c-1", "SUPPORT_AGENT", { "POST /denials/n-1/review/information-request": () => json(201, review({ can_review: false })) });
    const box = await workspace();
    await user.click(within(box).getByText("Ask the customer for documents or information"));
    await fill(user, within(box).getByLabelText("Item 1"), "The referral letter");
    await user.click(within(box).getByRole("button", { name: "Add another item" }));
    expect(within(box).getByRole("button", { name: "Send request to the customer" })).toBeDisabled();
    await user.selectOptions(within(box).getByLabelText("Kind of item 2"), "INFORMATION");
    await fill(user, within(box).getByLabelText("Item 2"), "The visit date");
    await user.click(within(box).getByRole("button", { name: "Send request to the customer" }));
    await waitFor(() => expect(sent(calls, "information-request")).toEqual([{ case_version: 3, items: [{ kind: "DOCUMENT", description: "The referral letter" }, { kind: "INFORMATION", description: "The visit date" }] }]));
  });

  it("says so when someone else changed the case, and offers the latest state", async () => {
    const { user } = await open("/agent?case=c-1", "SUPPORT_AGENT", { "POST /denials/n-1/review/fields": () => apiError(409, "VERSION_CONFLICT") });
    const box = await workspace();
    await user.click(within(box).getByRole("button", { name: "Confirm: Reason stated in the notice" }));
    expect(await within(box).findByText("This case changed")).toBeInTheDocument();
    await user.click(within(box).getByRole("button", { name: "Load latest" }));
    await waitFor(() => expect(within(box).queryByText("This case changed")).not.toBeInTheDocument());
  });

  it("offers no review actions before work has started", async () => {
    await open("/agent?case=c-1", "SUPPORT_AGENT", {
      "GET /support-cases/c-1": () => json(200, { ...CASE, status: "ASSIGNED" }), "GET /denials/n-1/review": () => json(200, review({ can_review: false, case: { ...NOTICE.support_case!, status: "ASSIGNED" } })),
    });
    const box = await workspace();
    expect(within(box).getByText(/Choose “Start work” above/)).toBeInTheDocument();
    expect(within(box).queryByRole("button", { name: /^Correct:/ })).not.toBeInTheDocument();
  });

  it("escalates only with a reason, and can keep a note among staff", async () => {
    const patches: unknown[] = [];
    const { user } = await open("/agent?case=c-1", "SUPPORT_AGENT", { "PATCH /support-cases/c-1": ({ body }) => { patches.push(body); return json(200, CASE); } });
    await workspace();
    await user.click(screen.getByRole("button", { name: "Add note" }));
    await fill(user, within(screen.getByRole("dialog")).getByLabelText("Note"), "Check with the plan team.");
    await user.click(within(screen.getByRole("dialog")).getByRole("checkbox", { name: /Only for staff/ }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Add note" }));
    await waitFor(() => expect(patches).toEqual([{ version: 3, note: "Check with the plan team.", internal: true }]));
    await user.click(await screen.findByRole("button", { name: "Escalate" }));
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Escalate" }));
    expect(patches).toHaveLength(1);
    await fill(user, within(screen.getByRole("dialog")).getByLabelText(/someone else/), "Two policies apply.");
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Escalate" }));
    await waitFor(() => expect(patches[1]).toEqual({ version: 3, status: "ESCALATED", note: "Two policies apply." }));
  });
});

describe("what the customer sees", () => {
  const mine = (r: DenialReviewState): Record<string, Handler> => ({ "GET /denials/n-1/review": () => json(200, r) });

  it("shows nothing until a person has reviewed the notice", async () => {
    const { calls } = await open("/denials?notice=n-1", "MEMBER", mine(review({ can_review: false })));
    await screen.findByRole("region", { name: "Your denial notice" }).catch(() => screen.findByText("n.pdf"));
    await waitFor(() => expect(calls.some((c) => c.path === "/denials/n-1/review")).toBe(true));
    expect(screen.queryByRole("region", { name: REVIEW_TEXT.en.title })).not.toBeInTheDocument();
  });

  it("labels a person's explanation, keeps the original value, and shows what is asked", async () => {
    await open("/denials?notice=n-1", "MEMBER", mine(review({
      can_review: false, case: { ...NOTICE.support_case!, status: "AWAITING_USER" }, findings: [FINDING], explanations: [HUMAN],
      information_requests: [{ entry_id: "e-3", items: [{ kind: "DOCUMENT", description: "The referral letter" }], note: null, requested_by: "Sam Reviewer", requested_at: at }],
    })));
    const box = await screen.findByRole("region", { name: REVIEW_TEXT.en.title });
    expect(within(box).getByRole("article", { name: "Written by a person" })).toHaveTextContent(HUMAN.text);
    expect(within(box).getByText("2026-12-10 | 2026-12-12")).toBeInTheDocument();
    expect(within(box).getByText(/The referral letter/)).toBeInTheDocument();
    expect(within(box).getByText(/can't change the insurer's decision/)).toBeInTheDocument();
    expect(within(box).queryByRole("button")).not.toBeInTheDocument();
  });

  it("has every label in all three languages", () => {
    const keys = Object.keys(REVIEW_TEXT.en).sort();
    for (const lang of ["te", "hi"] as const) expect(Object.keys(REVIEW_TEXT[lang]).sort()).toEqual(keys);
  });
});
