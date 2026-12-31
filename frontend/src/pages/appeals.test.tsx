import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const CLAIM = "SYN-CLM-2027-100001";
const NUMBER = "SYN-APL-2027-100001";
const event = (event_type: string, to_status: string, actor = "MEMBER", note: string | null = null) =>
  ({ event_type, to_status, actor, note, created_at: "2027-01-01T09:00:00Z" });
const AMOUNTS = { billed: "150.00", allowed: null, plan_paid: null, member_responsibility: null };
const claimSummary = { ...CLAIM_101, claim_number: CLAIM, status: "PROCESSED_DENIED", status_reason_code: "DN-03" };
const staffClaim = {
  ...claimSummary, member_number: "SYN-M-000001", service_name: "Office visit", billed_amount: "150.00", version: 3, status_description: "Denied.",
  prior_auth_number: null, amounts: AMOUNTS, events: [], checks: [{ label: "Coverage on the service date", passed: true, detail: "Active." }],
  documents: [], allowed_actions: [],
};
const row = {
  appeal_number: NUMBER, claim_number: CLAIM, filed_by: "MEMBER", member_number: "SYN-M-000001", provider_name: "Maplestone Family Clinic",
  service_name: "Office visit", service_date: "2026-12-10", denial_description: "Requested information was not received.", status: "SUBMITTED",
  status_description: "Appeal received and awaiting review.", created_at: "2027-01-01T09:00:00Z", last_status_change_at: "2027-01-01T09:00:00Z", version: 1,
};
const appeal = (over: Record<string, unknown> = {}) => ({
  ...row, reason: "The bill was sent twice.", documents: [], events: [event("SUBMITTED", "SUBMITTED")], claim: null, notice: null, allowed_actions: [], ...over,
});

describe("a member's appeal", () => {
  const signIn = async (items: () => unknown[], extra = {}) => {
    const api = mockApi({
      ...authRoutes("MEMBER"),
      "GET /claims": () => json(200, { items: [claimSummary], next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
      [`GET /claims/${CLAIM}`]: () => json(200, { ...claimSummary, member_number: "SYN-M-000001", status_description: "Denied.", data_environment: "SYNTHETIC_PROTOTYPE" }),
      [`GET /claims/${CLAIM}/history`]: () => json(200, { filed_by: "PROVIDER", version: 1, prior_auth_number: null, documents: [], allowed_actions: [], claim_number: CLAIM, status: "PROCESSED_DENIED", service_name: "Office visit", amounts: AMOUNTS, events: [] }),
      "GET /documents": () => json(200, { items: [], next_cursor: null }),
      "GET /appeals": () => json(200, { items: items() }),
      ...extra,
    });
    const ctx = await renderSignedIn();
    ctx.navigate("/claims");
    await ctx.user.click(await screen.findByRole("button", { name: /^View/ }));
    return { ...ctx, ...api };
  };

  it("is filed from the denied claim, without guessing a deadline", async () => {
    let filed = false;
    const { user, calls } = await signIn(() => (filed ? [appeal({ allowed_actions: ["WITHDRAW"] })] : []), {
      "POST /appeals": () => {
        filed = true;
        return json(201, appeal());
      },
    });
    await user.click(await screen.findByRole("button", { name: "Appeal this denial" }));
    expect(screen.getByText(/The last day to appeal is in the denial letter/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Why should the insurer change its decision?"), "The bill was sent twice.");
    await user.click(screen.getByRole("button", { name: "Send appeal" }));
    expect(await screen.findByText("Member filed the appeal")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Appeal this denial" })).not.toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/appeals")?.body).toEqual({
      claim_number: CLAIM, reason: "The bill was sent twice.", document_ids: [],
    });
  });

  it("answers the insurer's question", async () => {
    const pending = appeal({ status: "PENDING_INFORMATION", version: 3, allowed_actions: ["PROVIDE_INFORMATION", "WITHDRAW"],
      events: [event("SUBMITTED", "SUBMITTED"), event("INFORMATION_REQUESTED", "PENDING_INFORMATION", "INSURER", "Please send the bill.")] });
    const { user, calls } = await signIn(() => [pending], { [`POST /appeals/${NUMBER}/information`]: () => json(200, appeal({ version: 4 })) });
    expect(await screen.findByText("Please send the bill.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Your reply to the insurer"), "Here it is.");
    await user.click(screen.getByRole("button", { name: "Send to insurer" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/information"))?.body).toEqual({ version: 3, message: "Here it is.", document_ids: [] }));
  });

  it("says when the clinic filed it, and offers no actions", async () => {
    await signIn(() => [appeal({ filed_by: "PROVIDER", reason: null, events: [event("SUBMITTED", "SUBMITTED", "PROVIDER")] })]);
    expect(await screen.findByText("Clinic filed the appeal")).toBeInTheDocument();
    expect(screen.getByText(/Their reason and files aren't shown here/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw the appeal" })).not.toBeInTheDocument();
  });
});

describe("appeal reviews", () => {
  const signIn = async (over: Record<string, unknown>) => {
    const api = mockApi({
      ...authRoutes("CLAIMS_PROCESSOR"),
      "GET /claim-processing": () => json(200, { items: [], has_more: false }),
      "GET /appeal-reviews": () => json(200, { items: [row], has_more: false }),
      [`GET /appeal-reviews/${NUMBER}`]: () => json(200, appeal({ claim: staffClaim, ...over })),
      [`POST /appeal-reviews/${NUMBER}/decision`]: () => json(200, appeal({ claim: staffClaim, ...over, version: 3 })),
    });
    const ctx = await renderSignedIn();
    ctx.navigate("/appeal-reviews");
    await ctx.user.click(await screen.findByRole("button", { name: new RegExp(NUMBER) }));
    return { ...ctx, ...api, card: await screen.findByRole("article") };
  };

  it("overturns the denial and pays the claim", async () => {
    const { user, calls, card } = await signIn({ status: "IN_REVIEW", version: 2, allowed_actions: ["REQUEST_INFORMATION", "OVERTURN", "UPHOLD"] });
    expect(within(card).getByText("The bill was sent twice.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Overturn and pay" }));
    await user.clear(screen.getByLabelText("Member's share (USD)"));
    await user.type(screen.getByLabelText("Member's share (USD)"), "20");
    await user.type(screen.getByLabelText("Message to the member and the provider"), "The bill is here now.");
    await user.click(screen.getByRole("button", { name: "Confirm payment" }));
    await waitFor(() => expect(calls.find((c) => c.path.endsWith("/decision"))?.body).toEqual({
      version: 2, action: "OVERTURN", message: "The bill is here now.", allowed_amount: "150.00", member_responsibility: "20",
    }));
  });

  it("tells the person who denied the claim that someone else must decide", async () => {
    const { card } = await signIn({ notice: "You denied this claim, so another claims processor must decide the appeal." });
    expect(within(card).getByText(/another claims processor must decide/)).toBeInTheDocument();
    expect(screen.queryByText("Your decision")).not.toBeInTheDocument();
  });
});
