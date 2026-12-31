import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { authRoutes, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const NUMBER = "SYN-AUTH-2027-100001";
const event = (event_type: string, to_status: string, note: string | null = null) =>
  ({ event_type, to_status, actor: "PROVIDER", note, created_at: `2027-01-01T09:00:00Z` });
const base = {
  auth_number: NUMBER, provider_name: "Maplestone Family Clinic", service_name: "MRI (outpatient)", service_date: "2027-02-01",
  status: "SUBMITTED", status_description: "Request received and awaiting review.", valid_from: null, valid_to: null,
  last_status_change_at: "2027-01-01T09:00:00Z",
};
const row = (over: Record<string, unknown> = {}) => ({
  ...base, member_number: "SYN-M-000001", plan_code: "SYN-PLAN-GOLD-01", urgency: "STANDARD", created_at: "2027-01-01T09:00:00Z", version: 1, ...over,
});
const attached = { document_id: "d-1", original_filename: "referral.pdf", mime_type: "application/pdf", size_bytes: 2048, attached_at: "2027-01-01T09:00:00Z", available: true };
const detail = (over: Record<string, unknown> = {}) => ({
  ...row(over), justification: "Six weeks of therapy without improvement.", documents: [attached], events: [event("SUBMITTED", "SUBMITTED")],
  checks: [], allowed_actions: [], ...over,
});
const page = (...items: unknown[]) => ({ items, has_more: false });
const uploaded = {
  document_id: "d-1", original_filename: "referral.pdf", mime_type: "application/pdf", size_bytes: 2048, page_count: 1, declared_purpose: "PA_REQUEST",
  created_at: "2027-01-01T09:00:00Z", expires_at: "2027-02-01T09:00:00Z", latest_job: null, scan_status: "CLEAN", data_environment: "SYNTHETIC_PROTOTYPE",
};

describe("provider requests", () => {
  it("needs a document, then sends the request with it", async () => {
    const { calls } = mockApi({
      ...authRoutes("PROVIDER"),
      "GET /provider/authorizations": () => json(200, page()),
      "GET /documents": () => json(200, { items: [], next_cursor: null }),
      "POST /documents": () => json(201, uploaded),
      "POST /provider/eligibility": () => json(200, {
        member_number: "SYN-M-000001", service_date: "2099-02-01", covered: true, reason: null, plan_code: "SYN-PLAN-GOLD-01", plan_name: "Gold Plan",
        services: [
          { service_name: "Office visit", benefit_category: "PRIMARY_CARE", prior_auth_required: false, in_network_cost_share: null },
          { service_name: "MRI (outpatient)", benefit_category: "IMAGING", prior_auth_required: true, in_network_cost_share: null },
        ],
        authorizations: [],
      }),
      "POST /provider/authorizations": () => json(201, detail()),
      [`GET /provider/authorizations/${NUMBER}`]: () => json(200, detail()),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/provider-authorizations");
    await user.click(await screen.findByRole("button", { name: "New request" }));
    await user.type(screen.getByLabelText("Member number"), "SYN-M-000001");
    await user.type(screen.getByLabelText("Planned date"), "2099-02-01");
    await user.click(screen.getByRole("button", { name: "Check coverage" }));
    expect(await screen.findByLabelText("Service")).toHaveValue("MRI (outpatient)"); // the one that needs approval
    await user.type(screen.getByLabelText("Why the service is needed"), "Six weeks of therapy without improvement.");
    expect(screen.getByRole("button", { name: "Send request" })).toBeDisabled();
    await user.upload(screen.getByLabelText("Upload a file"), new File(["%PDF"], "referral.pdf", { type: "application/pdf" }));
    expect(await screen.findByRole("button", { name: "Remove referral.pdf" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Send request" }));

    expect(await screen.findByRole("heading", { name: NUMBER })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download referral.pdf" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/provider/authorizations")?.body).toEqual({
      member_number: "SYN-M-000001", service_date: "2099-02-01", service_name: "MRI (outpatient)", urgency: "STANDARD",
      justification: "Six weeks of therapy without improvement.", document_ids: ["d-1"],
    });
  });

  it("asks before cancelling", async () => {
    const open = { allowed_actions: ["CANCEL"] };
    const { calls } = mockApi({
      ...authRoutes("PROVIDER"),
      "GET /provider/authorizations": () => json(200, page(row())),
      [`GET /provider/authorizations/${NUMBER}`]: () => json(200, detail(open)),
      [`POST /provider/authorizations/${NUMBER}/cancel`]: () => json(200, detail({ status: "CANCELLED", version: 2 })),
    });
    const { user, navigate } = await renderSignedIn();
    navigate("/provider-authorizations");
    await user.click(await screen.findByRole("button", { name: new RegExp(NUMBER) }));
    await user.click(await screen.findByRole("button", { name: "Cancel this request" }));
    expect(calls.some((c) => c.path.endsWith("/cancel"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Yes, cancel it" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/cancel"))?.body).toEqual({ version: 1 }));
  });
});

describe("insurer decisions", () => {
  const open = { status: "IN_REVIEW", version: 2, allowed_actions: ["REQUEST_INFORMATION", "APPROVE", "DENY"], checks: [{ label: "Documents attached", passed: true, detail: "1 attached." }] };
  const signIn = async () => {
    const api = mockApi({
      ...authRoutes("CLAIMS_PROCESSOR"),
      "GET /claim-processing": () => json(200, page()),
      "GET /authorization-reviews": () => json(200, page(row({ urgency: "URGENT", status: "IN_REVIEW" }))),
      [`GET /authorization-reviews/${NUMBER}`]: () => json(200, detail(open)),
      [`POST /authorization-reviews/${NUMBER}/decision`]: () => json(200, detail({ ...open, version: 3 })),
    });
    const ctx = await renderSignedIn();
    ctx.navigate("/authorization-reviews");
    await ctx.user.click(await screen.findByRole("button", { name: new RegExp(`${NUMBER}.*Urgent`) }));
    await screen.findByRole("heading", { name: "Your decision" });
    return { ...ctx, ...api };
  };
  const sent = (calls: { path: string; body: unknown }[]) => calls.find((c) => c.path.endsWith("/decision"))?.body;

  it("approves for a period that starts from the planned date", async () => {
    const { user, calls } = await signIn();
    expect(screen.getByText(/They don't decide the request; you do/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(screen.getByLabelText("Valid to")).toHaveValue("2027-05-02");
    await user.click(screen.getByRole("button", { name: "Confirm approval" }));
    await waitFor(() => expect(sent(calls)).toEqual({ version: 2, action: "APPROVE", valid_from: "2027-02-01", valid_to: "2027-05-02" }));
  });

  it("denies with a reason and an explanation", async () => {
    const { user, calls } = await signIn();
    await user.click(screen.getByRole("button", { name: "Deny" }));
    await user.selectOptions(screen.getByLabelText("Reason"), "AD-02");
    await user.type(screen.getByLabelText("Message to the provider and the member"), "No therapy notes.");
    await user.click(screen.getByRole("button", { name: "Confirm denial" }));
    await waitFor(() => expect(sent(calls)).toEqual({ version: 2, action: "DENY", reason_code: "AD-02", message: "No therapy notes." }));
  });
});

describe("member view", () => {
  it("shows the approval and its dates without a reload", async () => {
    let approved = false;
    mockApi({
      ...authRoutes("MEMBER"),
      "GET /my-authorizations": () => json(200, { items: [{
        ...base, events: [event("SUBMITTED", "SUBMITTED"), ...(approved ? [event("APPROVED", "APPROVED", "Bring your card.")] : [])],
        ...(approved ? { status: "APPROVED", valid_from: "2027-02-01", valid_to: "2027-05-02" } : {}),
      }] }),
    });
    const { navigate } = await renderSignedIn();
    navigate("/my-authorizations");
    const card = await screen.findByRole("article", { name: "MRI (outpatient)" });
    expect(within(card).getByText("Submitted")).toBeInTheDocument();
    approved = true;
    document.dispatchEvent(new Event("visibilitychange"));
    expect(await within(card).findByText("Insurer approved the request")).toBeInTheDocument();
    expect(within(card).getByText("Bring your card.")).toBeInTheDocument();
    expect(within(card).getByText("Valid")).toBeInTheDocument();
  });
});
