import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiError, authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const NUMBER = "SYN-CLM-2027-100020";
const outcome = (...issue: unknown[]) => ({ resourceType: "OperationOutcome", issue });
const READY = { severity: "information", code: "informational", details: { text: "Office visit on 2026-12-10, 135.00 USD, for member SYN-M-000001." } };
const WARNING = { severity: "warning", code: "not-supported", details: { text: '"diagnosis" has no place in IHSA and isn\'t taken over.' }, expression: ["Claim"] };
const WRONG = { severity: "error", code: "value", details: { text: "The amount must be in USD." }, expression: ["Claim.total"] };
const detail = {
  claim_number: NUMBER, member_number: "SYN-M-000001", provider_name: "Maplestone Family Clinic", filed_by: "PROVIDER", service_name: "Office visit",
  service_date: "2026-12-10", submission_date: "2027-01-01", billed_amount: "135.00", prior_auth_number: null, status: "RECEIVED", status_reason_code: null,
  status_description: "Claim received and awaiting processing.", version: 1, last_status_change_at: "2027-01-01T09:00:00Z", plan_code: "SYN-PLAN-GOLD-01",
  amounts: { billed: "135.00", allowed: null, plan_paid: null, member_responsibility: null }, documents: [], events: [], checks: [], allowed_actions: [],
  data_environment: "SYNTHETIC_PROTOTYPE",
};
const file = (text: string) => new File([text], "claim.json", { type: "application/json" });
const saved: { name: string; blob: Blob }[] = [];

beforeEach(() => {
  saved.length = 0;
  let last: Blob;
  URL.createObjectURL = vi.fn((b: Blob) => { last = b; return "blob:test"; }) as typeof URL.createObjectURL;
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { saved.push({ name: this.download, blob: last }); });
});
afterEach(() => vi.restoreAllMocks());

async function openImport(routes: Parameters<typeof mockApi>[0]) {
  const { calls } = mockApi({ ...authRoutes("PROVIDER"), "GET /provider/claims": () => json(200, { items: [], has_more: false }), ...routes });
  const { user, navigate } = await renderSignedIn();
  navigate("/provider-claims");
  await user.click(await screen.findByRole("button", { name: "Import FHIR file" }));
  return { calls, user, card: within(await screen.findByRole("region", { name: "Import a claim file" })) };
}

describe("a claim file in the health standard format", () => {
  it("is checked first, then sent and opened", async () => {
    const { calls, user, card } = await openImport({
      "POST /fhir/Claim/$validate": () => json(200, outcome(READY, WARNING)),
      "POST /fhir/Claim": () => json(201, { resourceType: "Claim", id: NUMBER }),
      [`GET /provider/claims/${NUMBER}`]: () => json(200, detail),
    });
    await user.upload(card.getByLabelText("FHIR claim file"), file('{"resourceType":"Claim"}'));
    expect(await card.findByText(/135.00 USD/)).toBeInTheDocument();
    expect(card.getByText(/"diagnosis" has no place/)).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/fhir/Claim")).toBe(false);
    await user.click(card.getByRole("button", { name: "Send claim" }));
    expect(await screen.findByRole("heading", { name: NUMBER })).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/fhir/Claim")?.body).toEqual({ resourceType: "Claim" });
  });

  it("can't be sent with a problem, which is named with its place", async () => {
    const { calls, user, card } = await openImport({ "POST /fhir/Claim/$validate": () => json(200, outcome(WRONG)) });
    await user.upload(card.getByLabelText("FHIR claim file"), file('{"resourceType":"Claim"}'));
    expect(await card.findByText("The amount must be in USD.")).toBeInTheDocument();
    expect(card.getByText("Claim.total")).toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Send claim" })).not.toBeInTheDocument();
    const before = calls.length;
    await user.upload(card.getByLabelText("FHIR claim file"), file("not json"));
    expect(await card.findByText("This isn't a JSON file.")).toBeInTheDocument();
    expect(calls).toHaveLength(before);
  });

  it("shows the server's own words when sending is refused", async () => {
    const { user, card } = await openImport({
      "POST /fhir/Claim/$validate": () => json(200, outcome(READY)),
      "POST /fhir/Claim": () => json(409, outcome({ severity: "error", code: "conflict", details: { text: "This claim was already submitted.", coding: [{ code: "DUPLICATE_CLAIM" }] } })),
    });
    await user.upload(card.getByLabelText("FHIR claim file"), file('{"resourceType":"Claim"}'));
    await user.click(await card.findByRole("button", { name: "Send claim" }));
    expect(await card.findByText("This claim was already submitted.")).toBeInTheDocument();
  });

  it("has an example to start from", async () => {
    const { user, card } = await openImport({});
    await user.click(card.getByRole("button", { name: "Download an example file" }));
    expect(saved[0]?.name).toBe("example-claim.fhir.json");
  });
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
