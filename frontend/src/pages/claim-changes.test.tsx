import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiError, authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const NUMBER = "SYN-CLM-2027-100009";
const PLAN = {
  member_number: "SYN-M-000001", service_date: "2026-12-10", covered: true, reason: null, plan_code: "SYN-PLAN-GOLD-01", plan_name: "Gold Plan",
  services: [
    { service_name: "Office visit", benefit_category: "PRIMARY_CARE", prior_auth_required: false, in_network_cost_share: "$20 copay" },
    { service_name: "MRI (outpatient)", benefit_category: "IMAGING", prior_auth_required: true, in_network_cost_share: "20% coinsurance" },
  ],
  authorizations: [{ auth_number: "SYN-AUTH-2026-100001", service_name: "MRI (outpatient)" }],
};
const detail = (over: Record<string, unknown> = {}) => ({
  ...CLAIM_101, claim_number: NUMBER, status: "RECEIVED", status_reason_code: null, status_description: "Claim received and awaiting processing.",
  provider_name: "Dr. Example", filed_by: "MEMBER", service_date: "2026-12-10", member_number: "SYN-M-000001", data_environment: "SYNTHETIC_PROTOTYPE", ...over,
});
const history = (over: Record<string, unknown> = {}) => ({
  claim_number: NUMBER, status: "RECEIVED", filed_by: "MEMBER", version: 1, service_name: "Office visit", prior_auth_number: null, documents: [],
  allowed_actions: ["CORRECT", "CANCEL"], amounts: { billed: "90.00", allowed: null, plan_paid: null, member_responsibility: null },
  events: [{ event_type: "SUBMITTED", to_status: "RECEIVED", actor: "MEMBER", note: null, changes: [], created_at: "2027-01-01T09:00:00Z" }], ...over,
});
const list = (...items: unknown[]) => ({ items, next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" });

describe("a member's own claim", () => {
  it("is submitted from My claims, with the approval on file added", async () => {
    let sent = false;
    const { calls } = mockApi({
      ...authRoutes("MEMBER"),
      "GET /claims": () => json(200, list(...(sent ? [detail()] : []))),
      "GET /member/eligibility": () => json(200, PLAN),
      "POST /member/claims": () => {
        sent = true;
        return json(201, history());
      },
      [`GET /claims/${NUMBER}`]: () => json(200, detail()),
      [`GET /claims/${NUMBER}/history`]: () => json(200, history()),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/claims");
    await user.click(await screen.findByRole("button", { name: "Submit a claim" }));
    const form = within(await screen.findByRole("region", { name: "Submit a claim" }));
    await user.type(form.getByLabelText("Date of the visit"), "2026-12-10");
    expect(await form.findByText("Covered on this date")).toBeInTheDocument();
    await user.type(form.getByLabelText("Doctor or clinic"), "Dr. Example");
    await user.selectOptions(form.getByLabelText("Service"), "MRI (outpatient)");
    expect(form.getByText("SYN-AUTH-2026-100001")).toBeInTheDocument();
    await user.type(form.getByLabelText("Amount on the bill (USD)"), "90");
    await user.click(form.getByRole("button", { name: "Submit claim" }));

    const card = within(await screen.findByRole("article"));
    expect(await card.findByText("You submitted the claim")).toBeInTheDocument();
    expect(card.getByText("You")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: new RegExp(NUMBER) })).toBeInTheDocument(); // the list knows it at once
    expect(calls.find((c) => c.method === "POST" && c.path === "/member/claims")?.body).toEqual({
      service_date: "2026-12-10", service_name: "MRI (outpatient)", care_provider_name: "Dr. Example", billed_amount: "90",
      prior_auth_number: "SYN-AUTH-2026-100001", document_ids: [],
    });
  });

  const open = async (extra: Parameters<typeof mockApi>[0]) => {
    const api = mockApi({
      ...authRoutes("MEMBER"), "GET /claims": () => json(200, list(detail())), "GET /member/eligibility": () => json(200, PLAN),
      [`GET /claims/${NUMBER}`]: () => json(200, detail()), [`GET /claims/${NUMBER}/history`]: () => json(200, history()), ...extra,
    });
    const ctx = await renderSignedIn();
    ctx.navigate(`/claims?open=${NUMBER}`);
    return { ...ctx, ...api, card: within(await screen.findByRole("article")) };
  };

  it("is corrected, and the history shows the old and the new value", async () => {
    let fixed = false;
    const after = () => history({ version: 2, amounts: { billed: "95.00", allowed: null, plan_paid: null, member_responsibility: null }, events: [
      ...history().events,
      { event_type: "CORRECTED", to_status: "RECEIVED", actor: "MEMBER", note: "Read it wrong.", created_at: "2027-01-01T10:00:00Z", changes: [{ field: "billed_amount", before: "90.00", after: "95.00" }] },
    ] });
    const { user, card, calls } = await open({
      [`GET /claims/${NUMBER}`]: () => json(200, detail(fixed ? { last_status_change_at: "2027-01-01T10:00:00Z" } : {})),
      [`GET /claims/${NUMBER}/history`]: () => json(200, fixed ? after() : history()),
      [`POST /member/claims/${NUMBER}/correction`]: () => {
        fixed = true;
        return json(200, after());
      },
    });
    await user.click(await card.findByRole("button", { name: "Correct this claim" }));
    const amount = await card.findByLabelText("Correct amount (USD)");
    expect(amount).toHaveValue(90);
    expect(card.getByLabelText("Correct provider")).toHaveValue("Dr. Example");
    await user.clear(amount);
    await user.type(amount, "95");
    await user.type(card.getByLabelText("Why are you correcting it?"), "Read it wrong.");
    await user.click(card.getByRole("button", { name: "Send correction" }));
    expect(await card.findByText("Amount: $90.00 → $95.00")).toBeInTheDocument();
    expect(card.queryByRole("button", { name: "Send correction" })).not.toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/correction"))?.body).toEqual({
      version: 1, service_date: "2026-12-10", service_name: "Office visit", care_provider_name: "Dr. Example", billed_amount: "95",
      prior_auth_number: null, reason: "Read it wrong.", document_ids: [],
    });
  });

  it("is cancelled only after a question, and an outdated page is told so", async () => {
    let tries = 0;
    const { user, card, calls } = await open({
      [`POST /member/claims/${NUMBER}/cancellation`]: () => {
        tries += 1;
        return tries === 1 ? apiError(409, "CLAIM_CONFLICT") : json(200, history({ status: "CANCELLED", version: 2, allowed_actions: [] }));
      },
    });
    await user.click(await card.findByRole("button", { name: "Cancel this claim" }));
    expect(calls.some((c) => c.path.endsWith("/cancellation"))).toBe(false);
    await user.click(card.getByRole("button", { name: "Yes, cancel the claim" }));
    expect(await card.findByRole("alert")).toBeInTheDocument();
    await user.click(card.getByRole("button", { name: "Yes, cancel the claim" }));
    await waitFor(() => expect(tries).toBe(2));
  });

  it("offers nothing on a claim the clinic sent", async () => {
    const { card } = await open({
      [`GET /claims/${NUMBER}`]: () => json(200, detail({ filed_by: "PROVIDER" })),
      [`GET /claims/${NUMBER}/history`]: () => json(200, history({ filed_by: "PROVIDER", allowed_actions: [], events: [{ ...history().events[0], actor: "PROVIDER" }] })),
    });
    expect(await card.findByText("Provider submitted the claim")).toBeInTheDocument();
    expect(card.queryByRole("button", { name: /this claim$/ })).not.toBeInTheDocument();
  });
});
