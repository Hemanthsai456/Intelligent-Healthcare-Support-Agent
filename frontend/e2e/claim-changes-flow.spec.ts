import { expect, test, type Browser, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

async function openAs(browser: Browser, email: string, link: string): Promise<Page> {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(page, email);
  await page.getByRole("link", { name: link, exact: true }).click();
  return page;
}

/** A member sends a bill they paid, corrects it and is paid; then a claim is cancelled by the member, and one by the clinic. */
test("a member's own bill is submitted, corrected and paid, and claims are cancelled", async ({ browser }) => {
  const [member, insurer, provider] = await Promise.all([
    openAs(browser, ACCOUNTS.member, "My claims"),
    openAs(browser, ACCOUNTS.processor, "Claim processing"),
    openAs(browser, ACCOUNTS.provider, "Claims"),
  ]);
  const card = member.getByRole("article");
  const submit = async (day: string, amount: string): Promise<string> => {
    await member.getByRole("button", { name: "Submit a claim" }).click();
    await member.getByLabel("Date of the visit").fill(day);
    await member.getByLabel("Doctor or clinic").fill("Dr. Example (fictional)");
    await member.getByLabel("Service", { exact: true }).selectOption("Office visit");
    await member.getByLabel("Amount on the bill (USD)").fill(amount);
    await expect(member.getByText("Covered on this date")).toBeVisible();
    await expectAccessible(member);
    await shot(member, `own-claim-1-form-${amount}`);
    await member.getByRole("button", { name: "Submit claim" }).click();
    await expect(member.getByRole("button", { name: "Submit a claim" })).toBeVisible();
    await expect(card.getByText("You submitted the claim")).toBeVisible();
    return card.locator("#claim-title").innerText();
  };

  const paid = await submit("2026-12-14", "90");
  await insurer.getByRole("button", { name: new RegExp(paid) }).click();
  await expect(insurer.getByText("The member, who paid this bill")).toBeVisible();
  await insurer.getByRole("button", { name: "Start processing" }).click();
  await expect(card.getByText("Insurer started processing")).toBeVisible();

  await card.getByRole("button", { name: "Correct this claim" }).click();
  await card.getByLabel("Correct amount (USD)").fill("95");
  await card.getByLabel("Why are you correcting it?").fill("I read the bill wrong.");
  await expectAccessible(member);
  await shot(member, "own-claim-2-correct");
  await card.getByRole("button", { name: "Send correction" }).click();
  await expect(card.getByText("Amount: $90.00 → $95.00")).toBeVisible();
  await expect(insurer.getByText("Amount: $90.00 → $95.00")).toBeVisible({ timeout: 20_000 }); // without a reload

  await insurer.getByRole("button", { name: "Pay", exact: true }).click();
  await insurer.getByLabel("Allowed amount (USD)").fill("80");
  await insurer.getByLabel("Member's share (USD)").fill("20");
  await shot(insurer, "own-claim-3-insurer");
  await insurer.getByRole("button", { name: "Confirm payment" }).click();
  await expect(card.getByText("$60.00")).toBeVisible();
  await expect(card.getByRole("button", { name: "Cancel this claim" })).toHaveCount(0); // decided: nothing to change
  await expectAccessible(member);

  await submit("2026-12-15", "40");
  await card.getByRole("button", { name: "Cancel this claim" }).click();
  await card.getByRole("button", { name: "Yes, cancel the claim" }).click();
  await expect(card.getByText("You cancelled the claim")).toBeVisible();
  await expect(card.locator(".badge", { hasText: "Cancelled" })).toBeVisible();
  await shot(member, "own-claim-4-cancelled");
  await member.setViewportSize({ width: 375, height: 812 });
  await member.getByRole("button", { name: "Submit a claim" }).click();
  await expect(member.getByLabel("Doctor or clinic")).toBeVisible();
  await noSidewaysScroll(member);
  await shot(member, "own-claim-5-phone");

  await provider.getByRole("button", { name: "New claim" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Service date").fill("2026-12-16");
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await provider.getByLabel("Service", { exact: true }).selectOption("Office visit");
  await provider.getByLabel("Billed amount (USD)").fill("61");
  await provider.getByRole("button", { name: "Submit claim" }).click();
  await expect(provider.getByRole("article")).toContainText("$61.00");
  await provider.getByRole("button", { name: "Correct this claim" }).click();
  await provider.getByLabel("Correct amount (USD)").fill("62");
  await provider.getByLabel("Why are you correcting it?").fill("Wrong amount typed.");
  await expectAccessible(provider);
  await provider.getByRole("button", { name: "Send correction" }).click();
  await expect(provider.getByText("Amount: $61.00 → $62.00")).toBeVisible();
  await provider.getByRole("button", { name: "Cancel this claim" }).click();
  await provider.getByRole("button", { name: "Yes, cancel the claim" }).click();
  await expect(provider.getByText("Provider cancelled the claim")).toBeVisible();
  await shot(provider, "own-claim-6-clinic");
  await Promise.all([member, insurer, provider].map((p) => p.context().close()));
});
