// IHSA 2.0 Phase 3 UI: classification confidence, quality checks, field provenance and confidence,
// review status for the uploader, and the support agent's review queue (decision stored next to the AI value).
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

afterEach(() => {
  vi.unstubAllGlobals();
});

const DOC = {
  document_id: "d-1",
  original_filename: "office-bill.pdf",
  mime_type: "application/pdf",
  size_bytes: 3200,
  page_count: 1,
  declared_purpose: null,
  created_at: "2026-12-16T12:00:00Z",
  expires_at: "2027-01-15T12:00:00Z",
  data_environment: "SYNTHETIC_PROTOTYPE",
};
const REVIEW = {
  item_id: "r-1",
  document_id: "d-1",
  item_type: "FIELD",
  field_name: "total_amount",
  reason: "LOW_FIELD_CONFIDENCE",
  ai_value: "$1,240.00",
  ai_confidence: 0.52,
  source_page: 1,
  status: "OPEN",
  decision: null,
  reviewer_value: null,
  reviewer_note: null,
  reviewed_at: null,
  created_at: "2026-12-16T12:00:02Z",
};
const JOB = {
  job_id: "j-1",
  status: "COMPLETED_WITH_WARNINGS",
  detected_document_type: "ITEMIZED_BILL",
  classification_confidence: 0.82,
  quality_status: "NEEDS_ATTENTION",
  open_review_items: 1,
  pages_text_layer: 1,
  pages_ocr: 0,
  ocr_mean_confidence: null,
  warning_count: 1,
  error_code: null,
  error_detail: null,
  created_at: "2026-12-16T12:00:01Z",
  started_at: "2026-12-16T12:00:01Z",
  completed_at: "2026-12-16T12:00:02Z",
  extraction_schema_version: "2.0",
  pipeline_version: "7.0.0",
  warnings: ["QUALITY_DUPLICATE_CONTENT"],
  pages: [{ page_number: 1, method: "TEXT_LAYER", status: "OK", char_count: 400, ocr_confidence: null, warning: null }],
  classification_signals: ["title: itemized bill", "label: amount due"],
  quality_checks: [
    { code: "FILE_READABLE", status: "PASS", detail: "1 page(s) opened" },
    { code: "DUPLICATE_CONTENT", status: "WARN", detail: "Same text as your upload bill-copy.pdf" },
  ],
  fields: [
    { field_id: "f1", field_name: "service_date", raw_value: "11/04/2026", normalized_value: "2026-11-04", validation_status: "VALID", validation_message: null, source_page: 1, extraction_method: "TEXT_LAYER", confidence: null, engine: "LABEL_RULE", span_start: 40, span_end: 50, field_confidence: 0.95 },
    { field_id: "f2", field_name: "total_amount", raw_value: "$1,240.00", normalized_value: "1240.00", validation_status: "VALID", validation_message: null, source_page: 1, extraction_method: "TEXT_LAYER", confidence: null, engine: "PATTERN_RULE", span_start: 90, span_end: 99, field_confidence: 0.52 },
  ],
  review_items: [REVIEW],
};

describe("Document AI results", () => {
  it("shows type confidence, quality checks, field confidence and the open review", async () => {
    mockApi({
      ...authRoutes("MEMBER"),
      "GET /documents": () => json(200, { items: [{ ...DOC, latest_job: JOB }], next_cursor: null }),
      "GET /documents/d-1": () => json(200, { ...DOC, latest_job: JOB }),
      "GET /documents/d-1/text": () => json(200, { document_id: "d-1", pages: [] }),
    });
    const { navigate } = await renderSignedIn();
    navigate("/documents?doc=d-1");

    expect(await screen.findByText(/Detected type: Itemized bill/)).toHaveTextContent("confidence medium (82%)");
    expect(screen.getByText("Quality: check")).toBeInTheDocument();
    expect(screen.getByText(/Same text as your upload bill-copy\.pdf/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Extracted fields" });
    const amountRow = within(table).getByText(/^total amount$/i).closest("tr")!;
    expect(amountRow).toHaveTextContent("low (52%)");
    expect(amountRow).toHaveTextContent("Waiting for staff review");
    expect(amountRow).toHaveTextContent("found by its format");
    expect(screen.getByText(/isn't an approval or a denial/)).toBeInTheDocument();
  });
});

describe("Document review queue", () => {
  it("shows the page next to the AI value and saves a correction without replacing it", async () => {
    const { calls } = mockApi({
      ...authRoutes("SUPPORT_AGENT"),
      "GET /document-reviews": () =>
        json(200, { items: [{ ...REVIEW, filename: "office-bill.pdf", detected_document_type: "ITEMIZED_BILL", case_numbers: ["SYN-CASE-000123"] }], open_count: 1 }),
      "GET /documents/d-1/text": () =>
        json(200, { document_id: "d-1", pages: [{ page_number: 1, readable: true, text: "Itemized Bill\nAmount due: $1,240.00", handwritten: false, unclear_words: [] }] }),
      "POST /document-reviews/r-1/decision": ({ body }) =>
        json(200, { ...REVIEW, status: "RESOLVED", decision: "CORRECTED", reviewer_value: (body as { reviewer_value: string }).reviewer_value, reviewed_at: "2026-12-16T13:00:00Z", filename: "office-bill.pdf", detected_document_type: "ITEMIZED_BILL", case_numbers: ["SYN-CASE-000123"] }),
    });
    const { navigate, user } = await renderSignedIn();
    navigate("/document-reviews");

    await user.click(await screen.findByRole("button", { name: "office-bill.pdf" }));
    expect((await screen.findAllByText("$1,240.00", { selector: "mark" }))).toHaveLength(1);
    expect(screen.getByText(/not an\s+approval or a denial/)).toBeInTheDocument();

    await user.click(screen.getByLabelText("The page shows a different value"));
    const input = screen.getByLabelText("Value on the page");
    await user.clear(input);
    expect(screen.getByRole("button", { name: "Save check" })).toBeDisabled();
    await user.type(input, "$1,420.00");
    await user.click(screen.getByRole("button", { name: "Save check" }));

    expect(await screen.findByText(/Your check of total amount in office-bill\.pdf was saved/i)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST" && c.path.startsWith("/document-reviews"));
    expect(post?.body).toEqual({ decision: "CORRECTED", reviewer_value: "$1,420.00", note: null });
  });
});
