import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiError, authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const NUMBER = "SYN-CLM-2027-100020";
const detail = {
  claim_number: NUMBER, member_number: "SYN-M-000001", provider_name: "Maplestone Family Clinic", filed_by: "PROVIDER", service_name: "Office visit",
  service_date: "2026-12-10", submission_date: "2027-01-01", billed_amount: "135.00", prior_auth_number: null, status: "RECEIVED", status_reason_code: null,
  status_description: "Claim received and awaiting processing.", version: 1, last_status_change_at: "2027-01-01T09:00:00Z", plan_code: "SYN-PLAN-GOLD-01",
  amounts: { billed: "135.00", allowed: null, plan_paid: null, member_responsibility: null }, documents: [], events: [], checks: [], allowed_actions: [],
  data_environment: "SYNTHETIC_PROTOTYPE",
};
const PDF = () => new Response("%PDF-1.7", { status: 200, headers: { "Content-Type": "application/pdf" } });
const FACTS = { member_number: "SYN-M-000001", service_date: "2026-12-22", service_name: "MRI (outpatient)", billed_amount: "900.00", prior_auth_number: null, readable: true, data_environment: "SYNTHETIC_PROTOTYPE" };
const COVERAGE = {
  member_number: "SYN-M-000001", service_date: "2026-12-22", covered: true, reason: null, plan_code: "SYN-PLAN-GOLD-01", plan_name: "Gold Plan",
  services: [{ service_name: "Office visit", benefit_category: "PRIMARY_CARE", prior_auth_required: false, in_network_cost_share: null },
    { service_name: "MRI (outpatient)", benefit_category: "IMAGING", prior_auth_required: true, in_network_cost_share: null }],
  authorizations: [{ auth_number: "SYN-AUTH-2027-100001", service_name: "MRI (outpatient)" }], data_environment: "SYNTHETIC_PROTOTYPE",
};
const DOCUMENT = {
  document_id: "d1", original_filename: "bill.pdf", mime_type: "application/pdf", size_bytes: 9, page_count: 1, declared_purpose: "SUPPORTING_DOCUMENT",
  created_at: "2027-01-02T09:00:00Z", expires_at: "2027-02-02T09:00:00Z", latest_job: null, scan_status: "CLEAN", data_environment: "SYNTHETIC_PROTOTYPE",
};
const bill = (name = "bill.pdf", type = "application/pdf") => new File(["%PDF-1.7"], name, { type });
const saved: { name: string; blob: Blob }[] = [];

beforeEach(() => {
  saved.length = 0;
  let last: Blob;
  URL.createObjectURL = vi.fn((b: Blob) => { last = b; return "blob:test"; }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, blob: last }); });
});
afterEach(() => vi.restoreAllMocks());

async function openImport(facts: object, routes: Parameters<typeof mockApi>[0] = {}) {
  const { calls } = mockApi({
    ...authRoutes("PROVIDER"), "GET /provider/claims": () => json(200, { items: [], has_more: false }), "GET /documents": () => json(200, { items: [], next_cursor: null }),
    "POST /documents": () => json(201, DOCUMENT), "POST /provider/bill-reading": () => json(200, { ...FACTS, ...facts }),
    "POST /provider/eligibility": () => json(200, COVERAGE), ...routes,
  });
  const { user, navigate } = await renderSignedIn();
  navigate("/provider-claims");
  await user.click(await screen.findByRole("button", { name: "Import a bill (PDF)" }));
  const card = within(await screen.findByRole("region", { name: "Import a bill" }));
  return { calls, user, card };
}
const form = async () => within(await screen.findByRole("region", { name: "Submit a claim" }));

describe("a bill that a clinic imports", () => {
  it("fills in the claim form, and is sent only when the person submits it", async () => {
    const { calls, user, card } = await openImport({}, { "POST /provider/claims": () => json(201, detail), [`GET /provider/claims/${NUMBER}`]: () => json(200, detail) });
    await user.upload(card.getByLabelText("Bill"), bill());
    const claim = await form();
    expect(claim.getByText("Filled in from bill.pdf")).toBeInTheDocument();
    expect(claim.getByLabelText("Member number")).toHaveValue("SYN-M-000001");
    expect(claim.getByLabelText("Service date")).toHaveValue("2026-12-22");
    expect(claim.getByLabelText("Service")).toHaveValue("MRI (outpatient)");
    expect(claim.getByLabelText("Billed amount (USD)")).toHaveValue(900);
    expect(claim.getByLabelText("Prior authorization number")).toHaveValue("SYN-AUTH-2027-100001");
    expect(calls.some((c) => c.path === "/provider/claims" && c.method === "POST")).toBe(false);
    await user.click(claim.getByRole("button", { name: "Submit claim" }));
    expect(await screen.findByRole("heading", { name: NUMBER })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/provider/claims" && c.method === "POST")?.body).toEqual({
      member_number: "SYN-M-000001", service_date: "2026-12-22", service_name: "MRI (outpatient)", billed_amount: "900.00",
      prior_auth_number: "SYN-AUTH-2027-100001", document_ids: ["d1"],
    });
  });

  it("names what it couldn't find, and leaves those fields empty", async () => {
    const { calls, user, card } = await openImport({ service_date: null, service_name: null, billed_amount: null });
    await user.upload(card.getByLabelText("Bill"), bill());
    const claim = await form();
    expect(claim.getByText(/Not found in the bill: service date, service, amount\./)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/provider/eligibility")).toBe(false);
    await user.type(claim.getByLabelText("Service date"), "2026-12-22");
    await user.click(claim.getByRole("button", { name: "Check coverage" }));
    expect(await claim.findByLabelText("Name of the service")).toHaveValue(""); // no service is chosen for the person
    expect(claim.getByLabelText("Billed amount (USD)")).toHaveValue(null);
  });

  it("keeps a service that isn't in the plan in the bill's own words", async () => {
    const { user, card } = await openImport({ service_name: "Foot scan" });
    await user.upload(card.getByLabelText("Bill"), bill());
    expect(await (await form()).findByLabelText("Name of the service")).toHaveValue("Foot scan");
  });

  it("says when no text could be read, and keeps the form usable for an unknown member", async () => {
    const { user, card } = await openImport({ readable: false, service_name: null }, { "POST /provider/eligibility": () => apiError(404, "RESOURCE_NOT_FOUND") });
    await user.upload(card.getByLabelText("Bill"), bill());
    const claim = await form();
    expect(claim.getByText("No text could be read from this bill")).toBeInTheDocument();
    expect(claim.getByRole("button", { name: "Check coverage" })).toBeInTheDocument();
  });

  it("shows a refused upload and stays open", async () => {
    const { calls, user, card } = await openImport({}, { "POST /documents": () => apiError(429, "RATE_LIMITED") });
    await user.upload(card.getByLabelText("Bill"), bill());
    expect(await card.findByRole("alert")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/provider/bill-reading")).toBe(false);
  });
});

it.each([["PROVIDER", "/provider-claims", "/provider/claims"], ["CLAIMS_PROCESSOR", "/claim-processing", "/claim-processing"]] as const)(
  "staff save a claim as a PDF, and no screen offers a file for computers: %s", async (role, page, base) => {
    mockApi({
      ...authRoutes(role), [`GET ${base}`]: () => json(200, { items: [detail], has_more: false }),
      [`GET ${base}/${NUMBER}`]: () => json(200, detail), [`GET ${base}/${NUMBER}/record.pdf`]: PDF,
    });
    const { user, navigate } = await renderSignedIn();
    navigate(page);
    await user.click(await screen.findByRole("button", { name: new RegExp(NUMBER) }));
    await user.click(await screen.findByRole("button", { name: "Download this claim (PDF)" }));
    await waitFor(() => expect(saved.map((s) => s.name)).toEqual([`${NUMBER}.pdf`]));
    expect(screen.queryByText(/FHIR|JSON/)).not.toBeInTheDocument();
  });

it("a member downloads all own records as a PDF, and a problem is shown instead of a broken file", async () => {
  let answer = () => new Response("%PDF-1.7", { status: 200, headers: { "Content-Type": "application/pdf" } });
  const { calls } = mockApi({
    ...authRoutes("MEMBER"),
    "GET /claims": () => json(200, { items: [CLAIM_101], next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
    "GET /claims/records.pdf": () => answer(),
  });
  const { user, navigate } = await renderSignedIn();
  navigate("/claims");
  await user.click(await screen.findByRole("button", { name: "Download my records (PDF)" }));
  await waitFor(() => expect(saved.map((s) => s.name)).toEqual(["my-records-SYN-M-000001.pdf"]));
  expect(saved[0]?.blob.type).toBe("application/pdf");
  expect(calls.find((c) => c.path === "/claims/records.pdf")?.headers.get("Authorization")).toMatch(/^Bearer /);
  answer = () => apiError(500, "INTERNAL_ERROR");
  await user.click(screen.getByRole("button", { name: "Download my records (PDF)" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(saved).toHaveLength(1);
});

it.each([["PENDING_INFORMATION", "Download this claim (PDF)", ""], ["PROCESSED_DENIED", "Download the denial notice (PDF)", "denial-notice-"]])("a member saves one claim as a PDF, never as a file for computers: %s", async (status, label, prefix) => {
  const number = CLAIM_101.claim_number;
  const { calls } = mockApi({
    ...authRoutes("MEMBER"),
    "GET /claims": () => json(200, { items: [CLAIM_101], next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
    [`GET /claims/${number}`]: () => json(200, { ...CLAIM_101, status, member_number: "SYN-M-000001", status_description: "Additional itemized bill requested.", data_environment: "SYNTHETIC_PROTOTYPE" }),
    [`GET /claims/${number}/history`]: () => json(200, {
      claim_number: number, status, filed_by: "PROVIDER", version: 1, service_name: null, prior_auth_number: null, documents: [],
      allowed_actions: [], events: [], amounts: { billed: "412.50", allowed: null, plan_paid: null, member_responsibility: null }, data_environment: "SYNTHETIC_PROTOTYPE",
    }),
    "GET /appeals": () => json(200, { items: [], data_environment: "SYNTHETIC_PROTOTYPE" }),
    [`GET /claims/${number}/record.pdf`]: () => new Response("%PDF-1.7", { status: 200, headers: { "Content-Type": "application/pdf" } }),
  });
  const { user, navigate } = await renderSignedIn();
  navigate(`/claims?open=${number}`);
  await user.click(await screen.findByRole("button", { name: label }));
  await waitFor(() => expect(saved.map((s) => s.name)).toEqual([`${prefix}${number}.pdf`]));
  expect(screen.queryByRole("button", { name: "Download as FHIR" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path.startsWith("/fhir"))).toBe(false);
});
