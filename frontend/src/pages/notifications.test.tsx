import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiError, authRoutes, CLAIM_101, json, mockApi } from "../test/fetch-mock";
import { renderSignedIn } from "../test/render";

const CLAIM = "SYN-CLM-2026-000101";
const note = (over: Record<string, unknown> = {}) => ({
  notification_id: "n-1", kind: "CLAIM", title: `Claim ${CLAIM} was paid`, link: `/claims?open=${CLAIM}`, read: false,
  created_at: "2027-01-01T09:00:00Z", ...over,
});
const answer = (items: unknown[]) => json(200, { items, unread_count: items.filter((n) => !(n as { read: boolean }).read).length });

const open = async (routes: Record<string, unknown>) => {
  const api = mockApi({ ...authRoutes("MEMBER"), ...(routes as object) });
  return { ...(await renderSignedIn()), ...api };
};

describe("the notification bell", () => {
  it("counts what is unread, opens the record and marks it as read", async () => {
    let read = false;
    const { user, calls } = await open({
      "GET /notifications": () => answer([note({ read })]),
      "POST /notifications/read": () => {
        read = true;
        return answer([note({ read })]);
      },
      "GET /claims": () => json(200, { items: [CLAIM_101], next_cursor: null, data_environment: "SYNTHETIC_PROTOTYPE" }),
      [`GET /claims/${CLAIM}`]: () => json(200, { ...CLAIM_101, member_number: "SYN-M-000001", status_description: "We need a bill.", data_environment: "SYNTHETIC_PROTOTYPE" }),
    });
    await user.click(await screen.findByRole("button", { name: "Notifications, 1 unread" }));
    await user.click(within(screen.getByRole("region", { name: "Notifications" })).getByRole("button", { name: /was paid/ }));
    expect(await screen.findByRole("heading", { name: "My claims" })).toBeInTheDocument();
    expect(await screen.findByText("We need a bill.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Notifications" })).not.toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Notifications" })).toBeInTheDocument();
    expect(calls.find((c) => c.method === "POST" && c.path === "/notifications/read")?.body).toEqual({ notification_ids: ["n-1"] });
  });

  it("marks all as read, and closes with Escape", async () => {
    const { user, calls } = await open({
      "GET /notifications": () => answer([note(), note({ notification_id: "n-2" })]),
      "POST /notifications/read": () => answer([note({ read: true })]),
    });
    const bell = await screen.findByRole("button", { name: "Notifications, 2 unread" });
    await user.click(bell);
    await user.click(await screen.findByRole("button", { name: "Mark all as read" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Mark all as read" })).not.toBeInTheDocument());
    expect(calls.find((c) => c.path === "/notifications/read")?.body).toEqual({ all: true });
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("region", { name: "Notifications" })).not.toBeInTheDocument();
    expect(bell).toHaveFocus();
  });

  it("says so when there is nothing, or when loading fails", async () => {
    let fail = false;
    const { user } = await open({ "GET /notifications": () => (fail ? apiError(500, "INTERNAL_ERROR") : answer([])) });
    await user.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(await screen.findByText(/Nothing yet/)).toBeInTheDocument();
    await user.keyboard("{Escape}");
    fail = true;
    await user.click(screen.getByRole("button", { name: "Notifications" }));
    expect(await screen.findByText(/can't be loaded right now/)).toBeInTheDocument();
  });

  it("refuses a link that leaves the app", async () => {
    const { user } = await open({ "GET /notifications": () => answer([note({ link: "//evil.example" })]) });
    await user.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(await screen.findByText(/can't be loaded right now/)).toBeInTheDocument();
  });
});
