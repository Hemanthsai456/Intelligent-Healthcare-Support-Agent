import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiError, authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const NUMBER = "SYN-CLM-2027-100001";
const AMOUNTS = { billed: "150.00", allowed: null, plan_paid: null, member_responsibility: null };
const SUBMITTED = { event_type: "SUBMITTED", to_status: "RECEIVED", actor: "PROVIDER", note: null, created_at: "2027-01-01T09:00:00Z" };
const claim = (over: Record<string, unknown> = {}) => ({
  ...CLAIM_101, claim_number: NUMBER, status: "RECEIVED", status_reason_code: null, status_description: "Claim received and awaiting processing.",
  member_number: "SYN-M-000001", service_name: "Office visit", billed_amount: "150.00", version: 1, prior_auth_number: null,
  amounts: AMOUNTS, events: [SUBMITTED], checks: [], documents: [], allowed_actions: [], data_environment: "SYNTHETIC_PROTOTYPE", ...over,
});
const without = (value: Record<string, unknown>, ...keys: string[]) => Object.fromEntries(Object.entries(value).filter(([k]) => !keys.includes(k)));
const row = (c: Record<string, unknown>) => without(c, "status_description", "prior_auth_number", "amounts", "events", "checks", "documents", "allowed_actions");
const page = (...claims: ReturnType<typeof claim>[]) => ({ items: claims.map(row), has_more: false, data_environment: "SYNTHETIC_PROTOTYPE" });

describe("provider claims", () => {
  it("checks coverage, warns about prior authorization and submits the claim", async () => {
    const { calls } = mockApi({
      ...authRoutes("PROVIDER"),
      "GET /provider/claims": () => json(200, page()),
      "POST /provider/eligibility": () => json(200, {
        member_number: "SYN-M-000001", service_date: "2026-12-10", covered: true, reason: null, plan_code: "SYN-PLAN-GOLD-01", plan_name: "Gold Plan",
        services: [
          { service_name: "Office visit", benefit_category: "PRIMARY_CARE", prior_auth_required: false, in_network_cost_share: "$20 copay" },
          { service_name: "MRI (outpatient)", benefit_category: "IMAGING", prior_auth_required: true, in_network_cost_share: "20% coinsurance" },
        ],
        authorizations: [{ auth_number: "SYN-AUTH-2026-100001", service_name: "MRI (outpatient)" }],
      }),
      "POST /provider/claims": () => json(201, claim({ service_name: "MRI (outpatient)" })),
      [`GET /provider/claims/${NUMBER}`]: () => json(200, claim({ service_name: "MRI (outpatient)" })),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/provider-claims");
    await user.click(await screen.findByRole("button", { name: "New claim" }));
    await user.type(screen.getByLabelText("Member number"), "syn-m-000001");
    await user.type(screen.getByLabelText("Service date"), "2026-12-10");
    await user.click(screen.getByRole("button", { name: "Check coverage" }));
    expect(await screen.findByText("Covered on this date")).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Service"), "MRI (outpatient)");
    expect(screen.getByLabelText("Prior authorization number")).toHaveValue("SYN-AUTH-2026-100001"); // the approval on file
    expect(screen.getByText("Approved for this service and date.")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Prior authorization number"));
    await user.type(screen.getByLabelText("Billed amount (USD)"), "150");
    await user.click(screen.getByRole("button", { name: "Submit claim" }));

    expect(await screen.findByRole("heading", { name: NUMBER })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/provider/claims")?.body).toEqual({
      member_number: "SYN-M-000001", service_date: "2026-12-10", service_name: "MRI (outpatient)", billed_amount: "150", prior_auth_number: null, document_ids: [],
    });
    expect(screen.queryByText("Your decision")).not.toBeInTheDocument();
  });
});

describe("claim processing", () => {
  const signIn = async (over: Record<string, unknown>, decision: () => Response) => {
    const api = mockApi({
      ...authRoutes("CLAIMS_PROCESSOR"),
      "GET /claim-processing": () => json(200, page(claim(over))),
      [`GET /claim-processing/${NUMBER}`]: () => json(200, claim(over)),
      [`POST /claim-processing/${NUMBER}/decision`]: decision,
    });
    const ctx = await renderSignedIn();
    await ctx.user.click(await screen.findByRole("button", { name: new RegExp(NUMBER) }));
    await screen.findByRole("heading", { name: "Your decision" });
    return { ...ctx, ...api };
  };
  const open = { status: "UNDER_PROCESSING", version: 2, allowed_actions: ["REQUEST_INFORMATION", "PAY", "DENY"], checks: [{ label: "Prior authorization", passed: false, detail: "Required, but no number was given." }] };

  it("shows the checks as facts and pays with both amounts", async () => {
    const { user, calls } = await signIn(open, () => json(200, claim({ ...open, status: "PROCESSED_PAID", version: 3 })));
    expect(screen.getByText(/They don't decide the claim; you do/)).toBeInTheDocument();
    expect(screen.getByText("Required, but no number was given.", { exact: false })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Pay" }));
    await user.clear(screen.getByLabelText("Member's share (USD)"));
    await user.type(screen.getByLabelText("Member's share (USD)"), "20");
    expect(screen.getByText("$130.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Confirm payment" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/decision"))?.body).toEqual({
      version: 2, action: "PAY", allowed_amount: "150.00", member_responsibility: "20",
    }));
  });

  it("sends a denial with a reason and keeps the form when the server refuses", async () => {
    const { user, calls } = await signIn(open, () => apiError(409, "CLAIM_CONFLICT", "This claim was changed by someone else."));
    await user.click(screen.getByRole("button", { name: "Deny" }));
    await user.selectOptions(screen.getByLabelText("Reason"), "DN-02");
    await user.type(screen.getByLabelText("Message to the provider and the member"), "No authorization on file.");
    await user.click(screen.getByRole("button", { name: "Confirm denial" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/decision"))?.body).toEqual({
      version: 2, action: "DENY", reason_code: "DN-02", message: "No authorization on file.",
    });
    expect(screen.getByLabelText("Message to the provider and the member")).toHaveValue("No authorization on file.");
  });
});

describe("member claims", () => {
  it("shows a new status, the payment and the steps without a reload", async () => {
    let paid = false;
    const now = () => (paid ? { status: "PROCESSED_PAID", last_status_change_at: "2027-01-01T10:00:00Z" } : {});
    const summary = () => without(row(claim(now())), "member_number", "service_name", "billed_amount", "version");
    mockApi({
      ...authRoutes("MEMBER"),
      "GET /claims": () => json(200, { items: [summary()], next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
      [`GET /claims/${NUMBER}`]: () => json(200, { ...summary(), member_number: "SYN-M-000001", status_description: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
      [`GET /claims/${NUMBER}/history`]: () => json(200, { filed_by: "PROVIDER", version: 1, prior_auth_number: null, documents: [], allowed_actions: [],
        claim_number: NUMBER, status: paid ? "PROCESSED_PAID" : "RECEIVED", service_name: "Office visit",
        amounts: paid ? { billed: "150.00", allowed: "120.00", plan_paid: "100.00", member_responsibility: "20.00" } : AMOUNTS,
        events: paid ? [SUBMITTED, { ...SUBMITTED, event_type: "PAID", created_at: "2027-01-01T10:00:00Z" }] : [SUBMITTED],
      }),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/claims");
    await user.click(await screen.findByRole("button", { name: /^View/ }));
    const card = await screen.findByRole("article");
    expect(await within(card).findByText("Provider submitted the claim")).toBeInTheDocument();
    paid = true;
    document.dispatchEvent(new Event("visibilitychange")); // the same refresh the timer runs
    expect(await within(card).findByText("Insurer paid the claim")).toBeInTheDocument();
    expect(within(card).getByText("$100.00")).toBeInTheDocument();
    expect(within(card).getByText("Processed – paid")).toBeInTheDocument();
  });
});
