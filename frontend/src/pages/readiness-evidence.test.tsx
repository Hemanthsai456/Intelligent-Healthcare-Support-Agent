// IHSA 2.0 Phase 4 UI: evidence links (document, page, quoted value), packet contradictions, next steps,
// and the support agent's item check, saved next to the computed status.
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

afterEach(() => {
  vi.unstubAllGlobals();
});

const SOURCE = null;
const item = (code: string, status: string, extra: Record<string, unknown> = {}) => ({
  requirement_code: code,
  description: `Requirement ${code}`,
  rule_type: "FIELD_PRESENT",
  is_mandatory: true,
  item_status: status,
  explanation: `Explanation for ${code}`,
  evidence: [],
  requirement_source: SOURCE,
  next_step: null,
  links: [],
  review: null,
  ...extra,
});

const CHECKLIST = {
  checklist_id: "c-1",
  procedure_code: "SYN-PROC-MRI-LUMBAR",
  readiness_status: "MANUAL_REVIEW_REQUIRED",
  review_state: "UNDER_REVIEW",
  counts: { SATISFIED: 1, MISSING: 0, UNREADABLE: 0, NEEDS_MANUAL_REVIEW: 1 },
  created_at: "2026-12-17T10:00:00Z",
  display_name: "Lumbar spine MRI (fictional requirement set)",
  requirement_set_version: "2.0",
  requirement_source_document: "PA imaging guide",
  rules_version: "2.0",
  documents: [
    { document_id: "d-1", original_filename: "form.pdf", job_id: "j-1", detected_document_type: "PA_REQUEST_FORM" },
    { document_id: "d-2", original_filename: "referral.pdf", job_id: "j-2", detected_document_type: "REFERRAL_LETTER" },
  ],
  items: [
    item("REQ-MRI-01", "SATISFIED", {
      links: [{ document_id: "d-1", original_filename: "form.pdf", role: "SUPPORTS", page: 1, field_name: "requested_service_date", quote: "2026-11-04", span_start: 120, span_end: 130, basis: null, field_review: { decision: "CONFIRMED", reviewer_value: null } }],
    }),
    item("REQ-MRI-04", "NEEDS_MANUAL_REVIEW", {
      next_step: "Check which member number is correct ('SYN-M-000001' in form.pdf p.1 or 'SYN-M-000099' in referral.pdf p.1), correct the wrong document and upload it again.",
      links: [
        { document_id: "d-1", original_filename: "form.pdf", role: "CONFLICTS", page: 1, field_name: "member_number", quote: "SYN-M-000001", span_start: 60, span_end: 72, basis: null },
        { document_id: "d-2", original_filename: "referral.pdf", role: "CONFLICTS", page: 1, field_name: "member_number", quote: "SYN-M-000099", span_start: 40, span_end: 52, basis: null },
      ],
    }),
  ],
  warnings: [],
  provider_note: null,
  reviewer_summary: "Draft summary",
  consistency_findings: [
    {
      kind: "VALUES_DIFFER",
      field_name: "member_number",
      statements: [],
      detail: "member number differs: 'SYN-M-000001' in form.pdf p.1; 'SYN-M-000099' in referral.pdf p.1",
    },
  ],
  escalation_offer: null,
  disclaimer: "This is not an authorization decision.",
  data_environment: "SYNTHETIC_PROTOTYPE",
};

describe("evidence-linked readiness", () => {
  it("shows contradictions, quoted evidence and next steps, and saves the agent's item check", async () => {
    const { calls } = mockApi({
      ...authRoutes("SUPPORT_AGENT"),
      "GET /document-reviews": () => json(200, { items: [], open_count: 0 }),
      "GET /authorization/review-queue": () =>
        json(200, {
          items: [{ checklist_id: "c-1", procedure_code: "SYN-PROC-MRI-LUMBAR", case_numbers: ["CASE-2026-000007"], requirement_code: "REQ-MRI-04", description: "Member number present", item_status: "NEEDS_MANUAL_REVIEW", next_step: CHECKLIST.items[1]!.next_step, contradiction_count: 1, created_at: CHECKLIST.created_at }],
        }),
      "GET /authorization/checklists/c-1": () => json(200, CHECKLIST),
      "POST /authorization/checklists/c-1/items/REQ-MRI-04/review": ({ body }) =>
        json(200, {
          ...CHECKLIST,
          items: [CHECKLIST.items[0], { ...CHECKLIST.items[1]!, review: { ...(body as object), reviewed_at: "2026-12-17T11:00:00Z" } }],
        }),
    });
    const { navigate, user } = await renderSignedIn();
    navigate("/document-reviews");

    const queue = await screen.findByRole("table", { name: "Checklist items to check" });
    expect(within(queue).getByText("CASE-2026-000007")).toBeInTheDocument();
    expect(within(queue).getByText(/1 contradiction\(s\) in the packet/)).toBeInTheDocument();
    await user.click(within(queue).getByRole("button", { name: "REQ-MRI-04" }));

    expect(await screen.findByText("The documents don't agree")).toBeInTheDocument();
    expect(screen.getByText(/member number differs/)).toBeInTheDocument();
    const [first, second] = screen.getAllByRole("list", { name: "Evidence" }) as [HTMLElement, HTMLElement];
    expect(within(first).getByText("2026-11-04")).toBeInTheDocument();
    expect(first).toHaveTextContent("form.pdf, page 1, characters 121–130");
    expect(first).toHaveTextContent("staff: confirmed");
    expect(within(second).getAllByText("Conflicts")).toHaveLength(2);
    expect(screen.getAllByText(/Check which member number is correct/).length).toBeGreaterThan(0);

    // Only the open item gets a form; the satisfied one doesn't.
    const form = screen.getByRole("form", { name: "Check REQ-MRI-04" });
    expect(screen.queryByRole("form", { name: "Check REQ-MRI-01" })).not.toBeInTheDocument();
    const save = within(form).getByRole("button", { name: "Save check" });
    expect(save).toBeDisabled();
    await user.click(within(form).getByLabelText("More information is needed from the member or provider"));
    await user.type(within(form).getByLabelText("Note (optional)"), "Ask which member number is right.");
    await user.click(save);

    expect(await screen.findByText("More information needed (staff)")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Check REQ-MRI-04" })).not.toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path.includes("/review"));
    expect(post?.body).toEqual({ decision: "MORE_INFORMATION_NEEDED", note: "Ask which member number is right." });
  });
});
