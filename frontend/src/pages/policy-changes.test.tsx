// IHSA 2.0 Phase 5 UI: filtered plan-document search and policy version comparison.
import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

afterEach(() => {
  vi.unstubAllGlobals();
});

const v = (version: string, effective: string, status: string) => ({
  document_id: `doc-${version}`, version, effective_date: effective, lifecycle_status: status,
});

const COMPARISON = {
  document_key: "pa-imaging-guide",
  title: "Synthetic Imaging Prior Authorization Guide",
  from_version: v("1.0", "2025-01-01", "SUPERSEDED"),
  to_version: v("2.0", "2026-01-01", "ACTIVE"),
  sections: [
    {
      heading: "Lumbar spine MRI",
      status: "CHANGED",
      changes: [
        { op: "REWORDED", before: "At least four weeks of therapy.", after: "At least six weeks of therapy." },
        { op: "ADDED", before: null, after: "A referral letter from the referring provider." },
      ],
    },
    { heading: "Contacts", status: "UNCHANGED", changes: [] },
  ],
  requirements: [
    { requirement_code: "REQ-MRI-01", procedure_code: "SYN-PROC-MRI-LUMBAR", description: "Signed order", status: "IN_CHANGED_SECTION", section: "Lumbar spine MRI" },
    { requirement_code: "REQ-MRI-05", procedure_code: "SYN-PROC-MRI-LUMBAR", description: "Referral letter", status: "NEW_IN_VERSION", section: "Lumbar spine MRI" },
    { requirement_code: "REQ-MRI-09", procedure_code: "SYN-PROC-MRI-LUMBAR", description: "Contact", status: "UNCHANGED", section: "Contacts" },
  ],
  checklists_on_from_version: 2,
  checklist_items_to_review: 4,
  note: "A lexical comparison for a person to review. It lists what changed; it does not decide what a change means, and it never changes a checklist.",
};

describe("policy changes", () => {
  it("compares the two latest versions and lists requirements to re-check", async () => {
    const { calls } = mockApi({
      ...authRoutes("SUPPORT_AGENT"),
      "GET /agent/queue": () => json(200, { items: [], next_cursor: null }),
      "GET /support-cases": () => json(200, { items: [], next_cursor: null }),
      "GET /knowledge/versions": () => json(200, [{ document_key: "pa-imaging-guide", title: COMPARISON.title, versions: [COMPARISON.from_version, COMPARISON.to_version] }]),
      "GET /knowledge/versions/pa-imaging-guide/compare": () => json(200, COMPARISON),
    });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("link", { name: "Policy changes" }));
    await user.click(await screen.findByRole("button", { name: /Imaging Prior Authorization/ }));

    expect(await screen.findByText(/2 of 3 requirements are in new or changed text/)).toBeInTheDocument();
    expect(screen.getByText(/4 checklist item\(s\) to look at again/)).toBeInTheDocument();
    expect(screen.getByText("New in this version")).toBeInTheDocument();
    expect(screen.getByText("At least four weeks of therapy.").tagName).toBe("DEL");
    expect(screen.getByText("At least six weeks of therapy.").tagName).toBe("INS");
    expect(screen.getByText(/does not decide what a change means/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Contacts/ })).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Show unchanged sections"));
    expect(screen.getByRole("heading", { name: /Contacts/ })).toBeInTheDocument();

    const compare = calls.find((c) => c.path.endsWith("/compare"));
    expect(compare).toBeTruthy();
  });

  it("is not offered to members", async () => {
    mockApi({ ...authRoutes("MEMBER") });
    await renderSignedIn();
    expect(screen.queryByRole("link", { name: "Policy changes" })).not.toBeInTheDocument();
  });
});

describe("plan document search", () => {
  it("sends the filters and labels versions, dates and weak matches", async () => {
    const seen: URL[] = [];
    mockApi({
      ...authRoutes("PROVIDER"),
      "GET /documents": () => json(200, { items: [], next_cursor: null }),
      "GET /authorization/checklists": () => json(200, { items: [], next_cursor: null }),
      "GET /support-cases": () => json(200, { items: [], next_cursor: null }),
      "GET /knowledge/documents": () => json(200, []),
      "GET /knowledge/search": ({ url }) => {
        seen.push(url);
        return json(200, {
          query: "mri therapy",
          search_wording_changes: ["apeal → appeal"],
          as_of: "2025-06-01",
          document_type: "PA_REQUIREMENTS",
          hits: [
            { document_id: "doc-1.0", title: "Synthetic Imaging Prior Authorization Guide", version: "1.0", document_type: "PA_REQUIREMENTS", effective_date: "2025-01-01", in_effect: true, superseded: true, plan_name: null, section_heading: "Lumbar spine MRI", page: null, excerpt: "At least four weeks of conservative therapy.", relevance: 0.81, weak_match: false },
            { document_id: "doc-x", title: "Provider FAQ", version: "1.0", document_type: "FAQ", effective_date: null, in_effect: true, superseded: false, plan_name: null, section_heading: null, page: 2, excerpt: "Something loosely related.", relevance: 0.6, weak_match: true },
          ],
        });
      },
    });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("link", { name: "Plan documents" }));
    const form = await screen.findByRole("search");
    await user.type(within(form).getByLabelText("Search all documents"), "mri therapy");
    await user.selectOptions(within(form).getByLabelText("Document type"), "PA_REQUIREMENTS");
    await user.type(within(form).getByLabelText(/Rules in effect on/), "2025-06-01");
    await user.click(within(form).getByRole("button", { name: "Search" }));

    const results = await screen.findByRole("region", { name: "Search results" });
    expect(seen[0]?.searchParams.get("document_type")).toBe("PA_REQUIREMENTS");
    expect(seen[0]?.searchParams.get("as_of")).toBe("2025-06-01");
    expect(within(results).getByText("Older version")).toBeInTheDocument();
    expect(within(results).getByText("Weak match")).toBeInTheDocument();
    expect(within(results).getByText(/Also searched for: apeal → appeal/)).toBeInTheDocument();
    expect(within(results).getByText(/Effective date not stated/)).toBeInTheDocument();
    // An older version can't be opened from the current-documents reader; the current one can.
    expect(within(results).getAllByRole("button", { name: "Open document" })).toHaveLength(1);
  });
});
