import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { apiError, authRoutes, json, ME, mockApi } from "../test/fetch-mock";
import { renderApp, renderSignedIn } from "../test/render";

const session = (token: string) => ({ access_token: token, token_type: "bearer", expires_in: 1800, user: { id: ME.MEMBER.id, display_name: ME.MEMBER.display_name, role: "MEMBER" } });
const me = (over: Record<string, unknown> = {}) => json(200, { ...ME.MEMBER, setup_pending: false, two_step_enabled: false, recovery_codes_left: 0, ...over });
const login = async (user: ReturnType<typeof renderApp>["user"], password = "a-test-password") => {
  await user.type(screen.getByLabelText("Email"), "someone@example.test");
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
};

describe("signing in", () => {
  it("asks for the second step and keeps going after a wrong code", async () => {
    const { calls } = mockApi({
      ...authRoutes("MEMBER"),
      "POST /auth/login": ({ body }) => {
        const code = (body as { code?: string }).code;
        if (!code) return apiError(403, "SECOND_STEP_REQUIRED");
        return code === "123456" ? json(200, session("t")) : apiError(401, "INVALID_SIGN_IN_CODE");
      },
    });
    const { user } = renderApp("/login");
    await login(user);
    const code = await screen.findByLabelText("Code from the app, or a recovery code");
    expect(screen.queryByText("Sign-in failed")).not.toBeInTheDocument();
    await user.type(code, "000000");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText(/That code isn't right/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Code from the app, or a recovery code"), "123456");
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeInTheDocument();
    expect(calls.filter((c) => c.path === "/auth/login").at(-1)?.body).toEqual({ email: "someone@example.test", password: "a-test-password", code: "123456" });
  });

  it("asks an administrator for a new password without saying whether the account exists", async () => {
    const { calls } = mockApi({ "POST /auth/password-help": () => new Response(null, { status: 202 }) });
    const { user } = renderApp("/login");
    await user.click(screen.getByRole("button", { name: "Forgot your password?" }));
    await user.type(screen.getByLabelText("Email"), "someone@example.test");
    await user.click(screen.getByRole("button", { name: "Ask for a new password" }));
    expect(await screen.findByText(/If this account can be reset/)).toBeInTheDocument();
    expect(calls[0]?.body).toEqual({ email: "someone@example.test" });
    await user.click(screen.getByRole("button", { name: "Back to sign in" }));
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("shows nothing but the password form until a given password is replaced", async () => {
    let own = false;
    const { calls } = mockApi({
      ...authRoutes("MEMBER"),
      "GET /auth/me": () => me({ setup_pending: !own }),
      "POST /auth/password": () => {
        own = true;
        return json(200, session("new-token"));
      },
    });
    const { user } = renderApp("/login");
    await login(user, "given-password");
    expect(await screen.findByRole("heading", { name: "Choose your own password" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Primary" })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Password you were given"), "given-password");
    await user.type(screen.getByLabelText("New password"), "quiet-harbour-lamp");
    await user.type(screen.getByLabelText("New password again"), "quiet-harbour-lamb");
    expect(screen.getByText("The two new passwords are different.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(calls.some((c) => c.path === "/auth/password")).toBe(false);
    await user.clear(screen.getByLabelText("New password again"));
    await user.type(screen.getByLabelText("New password again"), "quiet-harbour-lamp");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("navigation", { name: "Primary" })).toBeInTheDocument();
    expect(calls.at(-1)?.headers.get("Authorization")).toBe("Bearer new-token");
  });
});

describe("my account", () => {
  it("turns two-step sign-in on and shows the recovery codes once", async () => {
    let on = false;
    const { calls } = mockApi({
      ...authRoutes("MEMBER"),
      "GET /auth/me": () => me({ two_step_enabled: on, recovery_codes_left: on ? 2 : 0 }),
      "POST /auth/two-step/setup": () => json(200, { secret: "ABCDEFGH", setup_uri: "otpauth://x", qr_rows: ["101", "010", "101"] }),
      "POST /auth/two-step/confirm": () => {
        on = true;
        return json(200, { recovery_codes: ["abcde-fghjk", "mnpqr-stuvw"], session: session("t2") });
      },
    });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("link", { name: /^My account/ }));
    const box = within(screen.getByRole("region", { name: "Two-step sign-in" }));
    await user.type(box.getByLabelText("Your password"), "a-test-password");
    await user.click(box.getByRole("button", { name: "Set up two-step sign-in" }));
    expect(await box.findByRole("img", { name: /QR code/ })).toBeInTheDocument();
    expect(box.getByText("ABCD EFGH")).toBeInTheDocument();
    await user.type(box.getByLabelText("Code from the app"), "123456");
    await user.click(box.getByRole("button", { name: "Turn it on" }));
    expect(await box.findByText("abcde-fghjk")).toBeInTheDocument();
    await waitFor(() => expect(calls.at(-1)?.headers.get("Authorization")).toBe("Bearer t2"));
    await user.click(box.getByRole("button", { name: "I saved them" }));
    expect(box.queryByText("abcde-fghjk")).not.toBeInTheDocument();
    expect(await box.findByText(/Recovery codes left: 2/)).toBeInTheDocument();
    expect(box.getByText("Few recovery codes left")).toBeInTheDocument();
  });

  it("stays signed in after a wrong current password", async () => {
    mockApi({ ...authRoutes("MEMBER"), "POST /auth/password": () => apiError(422, "WRONG_PASSWORD") });
    const { user, navigate } = await renderSignedIn();
    navigate("/account");
    const box = within(screen.getByRole("region", { name: "Password" }));
    await user.type(box.getByLabelText("Current password"), "not-the-right-one");
    await user.type(box.getByLabelText("New password"), "quiet-harbour-lamp");
    await user.type(box.getByLabelText("New password again"), "quiet-harbour-lamp");
    await user.click(box.getByRole("button", { name: "Change password" }));
    expect(await box.findByText("The current password isn't right")).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeInTheDocument();
  });
});

describe("an administrator managing a user", () => {
  const person = (over: Record<string, unknown> = {}) => ({
    id: "u-1", email: "sam.agent@example.test", display_name: "Sam Reviewer", role: "SUPPORT_AGENT", account_status: "ACTIVE", organization_name: "Support",
    member_number: null, plan_name: null, created_at: "2027-01-01T09:00:00Z", last_login_at: null, setup_pending: false, two_step_enabled: true, open_case_count: 0, ...over,
  });
  const admin = { ...person({ id: "u-2", display_name: "Alex Operator", email: "alex.admin@example.test", role: "ADMIN" }) };
  const open = async (extra: Parameters<typeof mockApi>[0], rows: () => unknown[]) => {
    const api = mockApi({
      ...authRoutes("ADMIN"), "GET /admin/users": () => json(200, rows()),
      "GET /admin/users/options": () => json(200, { plans: [], organizations: [] }), ...extra,
    });
    const ctx = await renderSignedIn();
    ctx.navigate("/users?user=u-1");
    return { ...ctx, ...api, card: within(await screen.findByRole("region", { name: "Sam Reviewer" })) };
  };

  it("blocks only after a question, and warns about the cases left behind", async () => {
    let blocked = false;
    const row = () => person(blocked ? { account_status: "DISABLED", open_case_count: 2 } : {});
    const { user, card, calls } = await open({
      "POST /admin/users/u-1/access": () => {
        blocked = true;
        return json(200, row());
      },
    }, () => [row(), admin]);
    await user.click(card.getByRole("button", { name: "Block" }));
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/access"))).toBe(false);
    await user.click(card.getByRole("button", { name: "Block now" }));
    expect(await card.findByText("2 support cases wait for this agent")).toBeInTheDocument();
    expect(card.getByRole("button", { name: "Unblock" })).toBeInTheDocument();
    expect(calls.find((c) => c.path.endsWith("/access"))?.body).toEqual({ action: "BLOCK" });
    expect(screen.queryByRole("button", { name: "Manage Alex Operator" })).not.toBeInTheDocument();
  });

  it("shows a temporary password once", async () => {
    const { user, card } = await open({
      "POST /admin/users/u-1/password-reset": () => json(200, { temporary_password: "abcd-efgh-jkmn-pqrs", expires_at: "2027-01-02T09:00:00Z" }),
    }, () => [person(), admin]);
    await user.click(card.getByRole("button", { name: "Reset password" }));
    await user.click(card.getByRole("button", { name: "Create temporary password" }));
    expect(await card.findByText("abcd-efgh-jkmn-pqrs")).toBeInTheDocument();
    await user.click(card.getByRole("button", { name: "Close" }));
    await user.click(screen.getByRole("button", { name: "Manage Sam Reviewer" }));
    expect(screen.queryByText("abcd-efgh-jkmn-pqrs")).not.toBeInTheDocument();
  });
});
