// IHSA 2.0 Phase 10 UI: "Why this answer?" and "Why this status?" load on demand and show stored provenance.
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json, mockApi } from "../test/fetch-mock";
import { AnswerWhy, ItemWhy } from "./Explanations";

afterEach(() => vi.unstubAllGlobals());

const PASSAGE = {
  title: "Synthetic Gold PPO Benefits Summary", version: "2026.1", document_type: "BENEFIT_SUMMARY",
  lifecycle_status: "ACTIVE", effective_date: "2026-01-01", section_heading: "Physical therapy", page: 3,
  similarity: 0.71, keyword_rank: 0.2,
};
const EXPLANATION = {
  message_id: "m-2", question: "How many PT visits are covered?", answered_at: "2026-11-01T10:00:00Z",
  answer_type: "ANSWER", evidence_status: "SUPPORTED", citation_check: "PASSED",
  interpretation: { intent: "BENEFIT_QUESTION", route: "policy", handled_by: ["Policy specialist"], confidence: 0.82,
    confidence_level: "HIGH", signals: ["benefit words: visits, covered"], topics: ["physical therapy"] },
  steps: [{ step: 1, specialist: "policy", action: "Searched the plan documents and cited 1 passage(s)", status: "COMPLETED",
    tools: [], evidence: 1, duration_ms: 40 }],
  searches: [{
    question_searched: "physical therapy visits covered", wording_changes: ["PT → physical therapy"], min_relevance: 0.55, top_k: 4,
    best_similarity: 0.71, decision: "SUPPORTED", decision_text: "At least one current passage scored at or above the relevance threshold.",
    candidates_found: 9,
    passages: [
      { ...PASSAGE, outcome: "CITED", cited_as: "C1", outcome_text: "Used and cited in the answer." },
      { ...PASSAGE, version: "2025.1", lifecycle_status: "SUPERSEDED", similarity: 0.69, outcome: "SUPERSEDED_VERSION", cited_as: null,
        outcome_text: "A superseded version: never used for answers." },
      { ...PASSAGE, title: "Synthetic Appeals Guide", similarity: 0.31, outcome: "BELOW_THRESHOLD", cited_as: null,
        outcome_text: "Scored below the relevance threshold." },
    ],
  }],
  search_recorded: true,
  records_used: [{ kind: "CLAIM", label: "Claim SYN-CLM-2026-000101", detail: "PENDING_INFORMATION" }],
  citations: [{ marker: "C1", title: PASSAGE.title, version: "2026.1", section_heading: "Physical therapy", page: 3, excerpt: "20 visits" }],
  missing_information: [],
  limits: ["Routing confidence is a rule-based score for choosing the specialist, not the probability that the answer is correct."],
};

describe("Why this answer?", () => {
  it("loads only when opened and shows the route, the passages considered and why each was used or not", async () => {
    const { calls } = mockApi({ "GET /chat/messages/m-2/explanation": () => json(200, EXPLANATION) });
    const user = userEvent.setup();
    render(<AnswerWhy messageId="m-2" />);
    expect(calls).toHaveLength(0);
    await user.click(screen.getByText("Why this answer?"));
    const panel = await screen.findByLabelText("Answer explanation");
    expect(within(panel).getByText(/handled by Policy specialist/)).toBeInTheDocument();
    expect(within(panel).getByText(/Search wording adjusted: PT → physical therapy/)).toBeInTheDocument();
    const passages = within(panel).getByRole("list", { name: "Passages considered" });
    expect(within(passages).getByText("Cited [C1]")).toBeInTheDocument();
    expect(within(passages).getByText("Old version")).toBeInTheDocument();
    expect(within(passages).getByText("Below threshold")).toBeInTheDocument();
    expect(within(panel).getByText("Claim SYN-CLM-2026-000101")).toBeInTheDocument();
    expect(within(panel).getByText(/not the probability that the answer is correct/)).toBeInTheDocument();
    expect(calls).toHaveLength(1);
  });

  it("says when an older answer has no recorded search", async () => {
    mockApi({ "GET /chat/messages/m-3/explanation": () => json(200, { ...EXPLANATION, message_id: "m-3", searches: [], search_recorded: false }) });
    const user = userEvent.setup();
    render(<AnswerWhy messageId="m-3" />);
    await user.click(screen.getByText("Why this answer?"));
    expect(await screen.findByText("Search details weren't recorded for this older answer.")).toBeInTheDocument();
  });
});

describe("Why this status?", () => {
  it("shows the rule, the condition that applied and what each document had", async () => {
    mockApi({
      "GET /authorization/checklists/c-1/items/REQ-MRI-04/explanation": () => json(200, {
        checklist_id: "c-1", requirement_code: "REQ-MRI-04", description: "Member ID", is_mandatory: true,
        rule_type: "FIELD_PRESENT", rule_text: "Needs a valid member id in at least one submitted document.",
        item_status: "SATISFIED", decision_text: "member_id = SYN-M-000001 (VALID) in form.pdf p.1",
        status_conditions: { SATISFIED: "A valid value is found.", MISSING: "No submitted document contains the value." },
        findings: [
          { document_id: "d-1", original_filename: "form.pdf", detected_document_type: "PRIOR_AUTH_FORM", field_name: "member_id",
            found: true, validation_status: "VALID", value: "SYN-M-000001", page: 1, note: "Valid." },
          { document_id: "d-2", original_filename: "notes.pdf", detected_document_type: "CLINICAL_NOTE", field_name: "member_id",
            found: false, validation_status: null, value: null, page: null, note: "No member id found in this document." },
        ],
        links: [], requirement_source: null, next_step: null, review: null, rules_version: "2.0", created_at: "2026-11-01T10:00:00Z",
        limits: ["Readiness checks documentation completeness only. It is not an approval, a denial or a medical-necessity decision."],
      }),
    });
    const user = userEvent.setup();
    render(<ItemWhy checklistId="c-1" requirementCode="REQ-MRI-04" />);
    await user.click(screen.getByText("Why this status?"));
    const panel = await screen.findByLabelText("Explanation for REQ-MRI-04");
    expect(within(panel).getByText(/Needs a valid member id/)).toBeInTheDocument();
    const findings = within(panel).getByRole("list", { name: "Findings per document" });
    expect(within(findings).getByText("Found")).toBeInTheDocument();
    expect(within(findings).getByText("Not found")).toBeInTheDocument();
    expect(within(findings).getByText(/= SYN-M-000001/)).toBeInTheDocument();
    expect(within(panel).getByText(/not an approval/)).toBeInTheDocument();
  });
});
