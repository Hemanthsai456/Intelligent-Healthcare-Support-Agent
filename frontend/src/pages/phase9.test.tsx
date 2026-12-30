// IHSA 2.0 Phase 9 UI: the source-linked handoff summary, possibly related cases and support operations.
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

afterEach(() => vi.unstubAllGlobals());

const SUMMARY = {
  case_id: "c-1", case_number: "CASE-2026-000007", category: "CLAIM_INQUIRY", status: "IN_PROGRESS",
  escalation_reason: "USER_REQUESTED_HUMAN", summary_preview: "Member asks about a pending claim…",
  assigned_to: { id: "u-agent", display_name: "Sam Reviewer" }, created_at: "2026-10-25T10:00:00Z",
  updated_at: "2026-10-25T10:00:00Z",
};
const DETAIL = {
  ...SUMMARY, summary: "Member asks about a pending claim (synthetic).", related_session_id: "s-1",
  related_claim_number: "SYN-CLM-2026-000101", related_claim_status: "PENDING_INFORMATION", resolution_note: null,
  version: 3, events: [], data_environment: "SYNTHETIC_PROTOTYPE", view: "full",
  created_by: { display_name: "Priya Synthetic", role: "MEMBER" }, documents: [], conversation_excerpt: [],
  allowed_actions: ["add_note", "resolve"],
};
const HANDOFF = {
  case_id: "c-1", case_number: "CASE-2026-000007", generated_at: "2026-10-26T09:00:00Z",
  method: "TEMPLATE_FROM_RECORDS", data_environment: "SYNTHETIC_PROTOTYPE",
  disclaimer: "Built only from stored records: every statement links to its source.",
  sections: [
    { key: "request", heading: "Why they asked for help", statements: [
      { text: "They asked: \"Why is my claim still pending?\"", sources: [
        { kind: "MESSAGE", ref: "m-1", label: "Member message", at: "2026-10-25T09:58:00Z", page: null, quote: null }] }] },
    { key: "claims", heading: "Claim records", statements: [
      { text: "Claim SYN-CLM-2026-000101 (linked to this case): pending information.", sources: [
        { kind: "CLAIM", ref: "SYN-CLM-2026-000101", label: "Claim SYN-CLM-2026-000101", at: null, page: null, quote: null }] }] },
    { key: "assistant", heading: "What the assistant already did", statements: [
      { text: "Cited Synthetic Claims Status Guide v1.1.", sources: [
        { kind: "CITATION", ref: "m-2:C1", label: "[C1] Synthetic Claims Status Guide", at: null, page: 2,
          quote: "Send the requested document within 45 days." }] }] },
  ],
};
const SIMILAR = {
  case_number: "CASE-2026-000007", method: "summary embeddings + keyword overlap", candidates_considered: 12,
  note: "Possibly related cases, for review only. They are not merged, linked or decided automatically.",
  data_environment: "SYNTHETIC_PROTOTYPE",
  items: [{ case_number: "CASE-2026-000003", category: "CLAIM_INQUIRY", status: "RESOLVED",
    summary_preview: "Itemized bill missing on a pending claim", score: 0.91, created_at: "2026-10-20T10:00:00Z",
    reasons: ["similar wording (0.84)", "same claim SYN-CLM-2026-000101", "same category (claim inquiry)"] }],
};

describe("staff aids in the case panel", () => {
  it("shows the handoff summary with its sources and the related cases only when opened", async () => {
    const { calls } = mockApi({
      ...authRoutes("SUPPORT_AGENT"),
      "GET /support-cases": () => json(200, { items: [SUMMARY], next_cursor: null }),
      "GET /support-cases/c-1": () => json(200, DETAIL),
      "GET /support-cases/c-1/handoff": () => json(200, HANDOFF),
      "GET /support-cases/c-1/similar": () => json(200, SIMILAR),
    });
    const { user } = await renderSignedIn();
    await user.click(await screen.findByRole("tab", { name: "Assigned to me" }));
    await user.click(await screen.findByRole("button", { name: "CASE-2026-000007" }));
    const panel = await screen.findByRole("region", { name: "Case details" });
    expect(calls.some((c) => c.path.endsWith("/handoff"))).toBe(false); // nothing loaded until opened

    await user.click(within(panel).getByText("Handoff summary (from records, with sources)"));
    const summary = await within(panel).findByRole("generic", { name: "Handoff summary" });
    expect(within(summary).getByText(/Why is my claim still pending/)).toBeInTheDocument();
    expect(within(summary).getByText("Built only from stored records: every statement links to its source.")).toBeInTheDocument();
    expect(within(summary).getByText("Send the requested document within 45 days.")).toBeInTheDocument();
    expect(within(summary).getByText(/page 2/)).toBeInTheDocument();

    await user.click(within(panel).getByText("Possibly related cases"));
    expect(await within(panel).findByText("CASE-2026-000003")).toBeInTheDocument();
    expect(within(panel).getByText("For review only")).toBeInTheDocument();
    expect(within(panel).getByText(/same claim SYN-CLM-2026-000101/)).toBeInTheDocument();
  });

  it("does not offer the handoff summary to an agent who is not assigned", async () => {
    const queued = { ...DETAIL, status: "OPEN", view: "summary", assigned_to: null, allowed_actions: ["assign_to_me"] };
    mockApi({
      ...authRoutes("SUPPORT_AGENT"),
      "GET /support-cases": () => json(200, { items: [{ ...SUMMARY, status: "OPEN", assigned_to: null }], next_cursor: null }),
      "GET /support-cases/c-1": () => json(200, queued),
    });
    const { user } = await renderSignedIn();
    await user.click(await screen.findByRole("button", { name: "CASE-2026-000007" }));
    const panel = await screen.findByRole("region", { name: "Case details" });
    expect(within(panel).queryByText(/Handoff summary/)).not.toBeInTheDocument();
    expect(within(panel).getByText("Possibly related cases")).toBeInTheDocument();
  });
});

const P = (n: number, p50: number | null = null, p90: number | null = null) => ({ sample_size: n, p50, p90 });
const OPS = {
  data_environment: "SYNTHETIC_PROTOTYPE", period: { from: "2026-10-01", to: "2026-10-30", timezone: "UTC" },
  generated_at: "2026-10-30T12:00:00Z",
  backlog: { open_work: 5, unassigned: 2, by_age: { under_1_day: 1, "1_to_3_days": 2, "3_to_7_days": 0, "7_to_14_days": 1, over_14_days: 1 },
    age_hours_by_status: {}, oldest_open_hours: 400.5, idle_over_days: 3, idle: 2 },
  workload: [{ agent: "Sam Reviewer", total: 3, by_status: { IN_PROGRESS: 2, AWAITING_USER: 1 }, oldest_hours: 120 }],
  timing: { hours_to_first_assignment: P(4, 2.5, 6), hours_to_resolution: P(2), hours_to_resolution_by_category: {}, reopened: 1 },
  documents: { finished_jobs: 10, failed: 1, failure_rate_pct: 10, analysed: 9, unreadable: 1, unreadable_rate_pct: 11.1,
    poor_quality: 0, poor_quality_rate_pct: 0, duplicate_text: 2, duplicate_text_rate_pct: 22.2, used_ocr: 3,
    processing_ms_text_layer: P(6, 20, 40), processing_ms_ocr: P(3, 2500, 4000), review_items: { open: 2, resolved: 1 },
    checklist_items_for_manual_review: 4 },
  denial_notices: { notices: 9, reading: { read_as_denial: 5, type_uncertain: 1, not_a_denial: 1, failed: 2, not_finished: 0 }, confirmed_by_requester: 4,
    explained: 3, explained_by_language: { en: 3, te: 1 }, sent_to_a_person: 2 },
  rework: { uploads: 12, same_file_uploaded_again: 2, same_file_uploaders: 1, same_file_rate_pct: 16.7, repeated_questions: 3,
    repeated_question_users: 2, requesters_with_several_cases_same_category: 1, cases_from_those_requesters: 2, claims_with_several_cases: 1 },
  limitations: ["Synthetic prototype data: the volumes are small."],
};

describe("support operations tab", () => {
  it("shows ageing, workload and rates with sample sizes, and withholds small medians", async () => {
    mockApi({
      ...authRoutes("ADMIN"),
      "GET /admin/metrics": () => json(500, { error: { code: "X", message: "not needed" } }),
      "GET /admin/support-operations": () => json(200, OPS),
      "GET /chat/sessions": () => json(200, { items: [], next_cursor: null }),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/admin");
    await user.click(await screen.findByRole("tab", { name: "Support operations" }));
    const ageing = await screen.findByRole("region", { name: "Backlog ageing" });
    expect(within(ageing).getByText("Over 14 days").closest("tr")).toHaveTextContent("1");
    expect(within(screen.getByRole("region", { name: "Workload by agent" })).getByText("Sam Reviewer")).toBeInTheDocument();
    const timing = screen.getByRole("region", { name: "Timing" });
    expect(timing).toHaveTextContent("2.5 h / 6 h (n = 4)");
    expect(timing).toHaveTextContent("— / — (n = 2)"); // fewer than 3 resolved: withheld, not 0
    expect(screen.getByRole("region", { name: "Document processing" })).toHaveTextContent("1 of 10 (10%)");
    expect(screen.getByRole("region", { name: "Avoidable rework" })).toHaveTextContent("2 of 12 (16.7%)");
    const denials = screen.getByRole("region", { name: "Denial notices" });
    expect(denials).toHaveTextContent("5 read as a denial, 1 of uncertain type, 1 not a denial notice, 2 failed, 0 not finished");
    expect(denials).toHaveTextContent("3 (English 3, Telugu 1, Hindi 0)");
    expect(screen.getByText("Synthetic prototype data: the volumes are small.")).toBeInTheDocument();
  });
});
