import { createHmac, randomBytes } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/** What an authenticator app does with the key it was given. `ahead` 1 is the next code, which the server also takes. */
function appCode(key: string, ahead = 0): string {
  const bits = [...key].map((c) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(c).toString(2).padStart(5, "0")).join("");
  const bytes = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30_000) + ahead));
  const digest = createHmac("sha1", bytes).update(step).digest();
  return String((digest.readUInt32BE(digest[19]! & 15) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function enter(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function choose(page: Page, currentLabel: string, current: string, next: string): Promise<void> {
  await page.getByLabel(currentLabel).fill(current);
  await page.getByLabel("New password", { exact: true }).fill(next);
  await page.getByLabel("New password again").fill(next);
  await page.getByRole("button", { name: "Change password" }).click();
}

/** A new user from the first sign-in to being blocked. The passwords are made up here and belong to this user only. */
test("an account is created, protected, forgotten, reset and blocked", async ({ browser }) => {
  const [admin, person] = await Promise.all([0, 1].map(async () => (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage())) as [Page, Page];
  const name = `flow.${randomBytes(4).toString("hex")}`;
  const [first, own, last] = [0, 1, 2].map(() => `lamp-${randomBytes(8).toString("hex")}`) as [string, string, string];

  await signIn(admin, ACCOUNTS.admin);
  await admin.getByRole("link", { name: "Users", exact: true }).click();
  await admin.getByLabel("Full name").fill("Avery Sample");
  await admin.getByLabel("Email name").fill(name);
  await admin.getByLabel("Password", { exact: true }).fill(first);
  await admin.getByRole("button", { name: "Add user" }).click();
  await expect(admin.getByText("User added")).toBeVisible();

  const email = `${name}@example.test`;
  await enter(person, email, first);
  await expect(person.getByRole("heading", { name: "Choose your own password" })).toBeVisible();
  await expectAccessible(person);
  await shot(person, "account-1-choose");
  await choose(person, "Password you were given", first, own);
  await person.getByRole("link", { name: /^My account/ }).click();

  await person.getByLabel("Your password").fill(own);
  await person.getByRole("button", { name: "Set up two-step sign-in" }).click();
  const key = (await person.locator(".secret").innerText()).replace(/\s/g, "");
  await expectAccessible(person);
  await shot(person, "account-2-setup");
  await person.getByLabel("Code from the app").fill(appCode(key));
  await person.getByRole("button", { name: "Turn it on" }).click();
  const codes = person.getByRole("list", { name: "Recovery codes" }).getByRole("listitem");
  await expect(codes).toHaveCount(8);
  const recovery = await codes.allInnerTexts();
  await expectAccessible(person);
  await person.setViewportSize({ width: 375, height: 812 });
  await noSidewaysScroll(person);
  await shot(person, "account-3-codes-phone");
  await person.setViewportSize({ width: 1366, height: 768 });
  await person.getByRole("button", { name: "I saved them" }).click();
  await person.getByRole("button", { name: "Sign out" }).click();

  await enter(person, email, own);
  const code = person.getByLabel("Code from the app, or a recovery code");
  await expectAccessible(person);
  await code.fill(appCode(key, 1));
  await person.getByRole("button", { name: "Continue" }).click();
  await expect(person.getByRole("navigation", { name: "Primary" })).toBeVisible();
  await person.getByRole("button", { name: "Sign out" }).click();

  await person.getByRole("button", { name: "Forgot your password?" }).click();
  await person.getByLabel("Email").fill(email);
  await person.getByRole("button", { name: "Ask for a new password" }).click();
  await expect(person.getByText("Request received")).toBeVisible();

  const asked = "Unread: Avery Sample can't sign in and asks for a new password";
  await expect(async () => {
    const bell = admin.getByRole("button", { name: /^Notifications/ });
    if ((await bell.getAttribute("aria-expanded")) !== "true") await bell.click();
    await expect(admin.getByRole("button", { name: asked })).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
  await admin.getByRole("button", { name: asked }).click();
  const card = admin.getByRole("region", { name: "Avery Sample" });
  await card.getByRole("button", { name: "Reset password" }).click();
  await card.getByRole("button", { name: "Create temporary password" }).click();
  const temporary = await card.locator(".secret").innerText();
  await expectAccessible(admin);

  await enter(person, email, temporary);
  await code.fill(recovery[0]!);
  await person.getByRole("button", { name: "Continue" }).click();
  await choose(person, "Password you were given", temporary, last);
  await expect(person.getByRole("navigation", { name: "Primary" })).toBeVisible();

  await card.getByRole("button", { name: "Block", exact: true }).click();
  await card.getByRole("button", { name: "Block now" }).click();
  await expect(card.getByText("Blocked. They were signed out at once.")).toBeVisible();
  await expect(card.locator(".secret")).toHaveCount(0);
  await shot(admin, "account-4-admin");
  await expect(person.getByText("Your session ended")).toBeVisible({ timeout: 20_000 }); // the bell asks, and is refused
  await enter(person, email, last);
  await expect(person.getByText("Email or password is incorrect.")).toBeVisible();
  await Promise.all([admin, person].map((p) => p.context().close()));
});
