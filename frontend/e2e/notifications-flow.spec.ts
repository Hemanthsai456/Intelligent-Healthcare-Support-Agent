import { expect, test, type Browser, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

async function openAs(browser: Browser, email: string): Promise<Page> {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(page, email);
  return page;
}

const bell = (page: Page) => page.getByRole("button", { name: /^Notifications/ });

async function follow(page: Page, title: string): Promise<void> {
  await expect(async () => {
    if ((await bell(page).getAttribute("aria-expanded")) !== "true") await bell(page).click();
    await expect(page.getByRole("button", { name: `Unread: ${title}` })).toBeVisible({ timeout: 2_000 });
  }).toPass({ timeout: 30_000 });
}

/** Nobody opens a menu: the insurer, the clinic and the member each get to the claim through the bell. */
test("a claim is followed from the bell, by everyone it concerns", async ({ browser }) => {
  const [provider, insurer, member] = await Promise.all([
    openAs(browser, ACCOUNTS.provider), openAs(browser, ACCOUNTS.processor), openAs(browser, ACCOUNTS.member),
  ]);
  await provider.getByRole("link", { name: "Claims", exact: true }).click();
  await provider.getByRole("button", { name: "New claim" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Service date").fill("2026-12-17");
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await provider.getByLabel("Service", { exact: true }).selectOption("Office visit");
  await provider.getByLabel("Billed amount (USD)").fill("140");
  await provider.getByRole("button", { name: "Submit claim" }).click();
  await expect(provider.locator("#desk-claim")).toHaveText(/^SYN-CLM-/);
  const claim = await provider.locator("#desk-claim").innerText();

  const arrived = `New claim to process: ${claim}`;
  await follow(insurer, arrived);
  await insurer.getByRole("button", { name: `Unread: ${arrived}` }).click();
  await expect(insurer.locator("#desk-claim")).toHaveText(claim);
  await insurer.getByRole("button", { name: "Start processing" }).click();
  await insurer.getByRole("button", { name: "Deny" }).click();
  await insurer.getByLabel("Reason").selectOption("DN-03");
  await insurer.getByLabel("Message to the provider and the member").fill("The itemized bill never arrived.");
  await insurer.getByRole("button", { name: "Confirm denial" }).click();

  const denied = `Claim ${claim} was denied`;
  await follow(member, denied);
  await expectAccessible(member);
  await shot(member, "bell-1-member");
  await member.setViewportSize({ width: 375, height: 812 });
  await noSidewaysScroll(member);
  await shot(member, "bell-2-phone");
  await member.setViewportSize({ width: 1366, height: 768 });
  await follow(member, denied);
  await member.getByRole("button", { name: `Unread: ${denied}` }).click();
  await expect(member.getByRole("heading", { name: "My claims" })).toBeVisible();
  await expect(member.getByRole("article").getByText("The itemized bill never arrived.").first()).toBeVisible();
  await bell(member).click();
  await expect(member.getByRole("button", { name: new RegExp(`^${denied}`) })).toBeVisible(); // now read
  await member.getByRole("button", { name: "Mark all as read" }).click();
  await expect(member.getByRole("button", { name: "Notifications", exact: true })).toBeVisible();

  await follow(provider, denied);
  await provider.getByRole("button", { name: `Unread: ${denied}` }).click();
  await expect(provider.locator("#desk-claim")).toHaveText(claim);
  await expect(provider.getByRole("button", { name: "Appeal this denial" })).toBeVisible();
  await Promise.all([provider, insurer, member].map((p) => p.context().close()));
});
