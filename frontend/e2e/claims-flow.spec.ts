import { expect, test, type Browser, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/** Claim operations with three people signed in at once. The member's page is never reloaded. */
async function openAs(browser: Browser, email: string, link: string): Promise<Page> {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(page, email);
  await page.getByRole("link", { name: link, exact: true }).click();
  return page;
}

async function submit(provider: Page, day: string, service: string, amount: string): Promise<string> {
  await provider.getByRole("button", { name: "New claim" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Service date").fill(day);
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await expect(provider.getByText("Covered on this date")).toBeVisible();
  await provider.getByLabel("Service", { exact: true }).selectOption(service);
  await provider.getByLabel("Billed amount (USD)").fill(amount);
  await expectAccessible(provider);
  await shot(provider, `claims-1-form-${amount}`);
  await provider.getByRole("button", { name: "Submit claim" }).click();
  await expect(provider.getByRole("article")).toContainText(`$${amount}.00`); // the new claim, not the one shown before
  const title = provider.locator("#desk-claim");
  await expect(title).toHaveText(/^SYN-CLM-\d{4}-1\d{5}$/);
  return title.innerText();
}

test("a claim goes from submission to payment, and another to denial, live on the member's page", async ({ browser }) => {
  const [provider, insurer, member] = await Promise.all([
    openAs(browser, ACCOUNTS.provider, "Claims"),
    openAs(browser, ACCOUNTS.processor, "Claim processing"),
    openAs(browser, ACCOUNTS.member, "My claims"),
  ]);

  const paid = await submit(provider, "2026-12-10", "Office visit", "150");
  await member.getByRole("button", { name: new RegExp(paid) }).click(); // appears without a reload
  const card = member.getByRole("article");
  await expect(card.locator(".badge", { hasText: "Received" })).toBeVisible();

  await insurer.getByRole("button", { name: new RegExp(paid) }).click();
  await insurer.getByRole("button", { name: "Start processing" }).click();
  await insurer.getByRole("button", { name: "Ask for information" }).click();
  await insurer.getByLabel("Message to the provider and the member").fill("Please send the itemized bill.");
  await expectAccessible(insurer);
  await insurer.getByRole("button", { name: "Send request" }).click();
  await expect(card.getByText("Please send the itemized bill.")).toBeVisible();

  await provider.getByLabel("Your reply to the insurer").fill("Itemized bill: office visit, 150 dollars.");
  await expectAccessible(provider);
  await provider.getByRole("button", { name: "Send to insurer" }).click();
  await insurer.getByRole("button", { name: "Pay", exact: true }).click();
  await insurer.getByLabel("Allowed amount (USD)").fill("120");
  await insurer.getByLabel("Member's share (USD)").fill("20");
  await shot(insurer, "claims-2-decision");
  await insurer.getByRole("button", { name: "Confirm payment" }).click();
  await expect(card.getByText("Insurer paid the claim")).toBeVisible();
  await expect(card.getByText("$100.00")).toBeVisible();
  await expect(card.getByText("Itemized bill: office visit")).toHaveCount(0); // the provider's reply isn't shown
  await expectAccessible(member);
  await shot(member, "claims-3-member-paid");

  const denied = await submit(provider, "2026-12-11", "MRI (outpatient)", "900");
  await insurer.getByRole("button", { name: new RegExp(denied) }).click();
  await expect(insurer.getByText(/no number was given/)).toBeVisible();
  await insurer.getByRole("button", { name: "Start processing" }).click();
  await insurer.getByRole("button", { name: "Deny" }).click();
  await insurer.getByLabel("Reason").selectOption("DN-02");
  await insurer.getByLabel("Message to the provider and the member").fill("No prior authorization was on file.");
  await insurer.getByRole("button", { name: "Confirm denial" }).click();
  await member.getByRole("button", { name: new RegExp(denied) }).click();
  await expect(card.getByText("No prior authorization was on file.")).toBeVisible();
  await expect(card.getByRole("link", { name: "Get help with this denial" })).toBeVisible();
  await shot(member, "claims-4-member-denied");

  for (const page of [provider, insurer, member]) await noSidewaysScroll(page);
  await member.setViewportSize({ width: 390, height: 844 });
  await noSidewaysScroll(member);
});
