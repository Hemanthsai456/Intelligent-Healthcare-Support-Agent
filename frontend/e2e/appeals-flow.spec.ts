import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

const SAMPLES = resolve(dirname(fileURLToPath(import.meta.url)), "../../backend/data/samples/documents");

async function openAs(browser: Browser, email: string, link: string): Promise<Page> {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(page, email);
  await page.getByRole("link", { name: link, exact: true }).click();
  return page;
}

/** Morgan denies a claim, Priya appeals with a file, Morgan can't decide it, Riley asks and then pays. */
test("a denied claim is appealed by the member and paid by another processor", async ({ browser }) => {
  const [provider, denier, reviewer, member] = await Promise.all([
    openAs(browser, ACCOUNTS.provider, "Claims"),
    openAs(browser, ACCOUNTS.processor, "Claim processing"),
    openAs(browser, ACCOUNTS.appealReviewer, "Appeals"),
    openAs(browser, ACCOUNTS.member, "My claims"),
  ]);

  await provider.getByRole("button", { name: "New claim" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Service date").fill("2026-12-14");
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await provider.getByLabel("Service", { exact: true }).selectOption("Office visit");
  await provider.getByLabel("Billed amount (USD)").fill("180");
  await provider.getByRole("button", { name: "Submit claim" }).click();
  const title = provider.locator("#desk-claim");
  await expect(title).toHaveText(/^SYN-CLM-/);
  const claim = await title.innerText();

  await denier.getByRole("button", { name: new RegExp(claim) }).click();
  await denier.getByRole("button", { name: "Start processing" }).click();
  await denier.getByRole("button", { name: "Deny" }).click();
  await denier.getByLabel("Reason").selectOption("DN-03");
  await denier.getByLabel("Message to the provider and the member").fill("The itemized bill never arrived.");
  await denier.getByRole("button", { name: "Confirm denial" }).click();

  await member.getByRole("button", { name: new RegExp(claim) }).click();
  const card = member.getByRole("article");
  await card.getByRole("button", { name: "Appeal this denial" }).click();
  await card.getByLabel("Why should the insurer change its decision?").fill("My clinic did send the bill (fictional).");
  await card.getByLabel("Upload a file").setInputFiles(resolve(SAMPLES, "clinical_note_summary.pdf"));
  await expect(card.getByRole("button", { name: "Remove clinical_note_summary.pdf" })).toBeVisible();
  await expectAccessible(member);
  await shot(member, "appeal-1-member-form");
  await card.getByRole("button", { name: "Send appeal" }).click();
  await expect(card.getByText("Member filed the appeal")).toBeVisible();
  await expect(provider.getByText(/Their reason and files aren't shown here/)).toBeVisible(); // the clinic sees that it exists

  await denier.getByRole("link", { name: "Appeals", exact: true }).click();
  await denier.getByRole("button", { name: new RegExp(claim) }).click();
  await expect(denier.getByText(/another claims processor must decide/)).toBeVisible();
  await expectAccessible(denier);

  await reviewer.getByRole("button", { name: new RegExp(claim) }).click();
  await expect(reviewer.getByRole("button", { name: "Download clinical_note_summary.pdf" })).toBeVisible();
  await reviewer.getByRole("button", { name: "Start review" }).click();
  await reviewer.getByRole("button", { name: "Ask for information" }).click();
  await reviewer.getByLabel("Message to the member and the provider").fill("When was the visit?");
  await reviewer.getByRole("button", { name: "Send request" }).click();
  await card.getByLabel("Your reply to the insurer").fill("On December 14, in the morning.");
  await card.getByRole("button", { name: "Send to insurer" }).click();
  await reviewer.getByRole("button", { name: "Overturn and pay" }).click();
  await reviewer.getByLabel("Allowed amount (USD)").fill("150");
  await reviewer.getByLabel("Member's share (USD)").fill("20");
  await reviewer.getByLabel("Message to the member and the provider").fill("The visit is confirmed.");
  await expectAccessible(reviewer);
  await shot(reviewer, "appeal-2-decision");
  await reviewer.getByRole("button", { name: "Confirm payment" }).click();

  await expect(card.getByText("Insurer overturned the denial")).toBeVisible();
  await expect(card.getByText("Insurer paid the claim after an appeal")).toBeVisible();
  await expect(card.getByText("$130.00")).toBeVisible();
  await expect(provider.getByText("On December 14")).toHaveCount(0); // the member's words stay with the insurer
  await expectAccessible(member);
  await shot(member, "appeal-3-member-paid");

  for (const page of [provider, denier, reviewer, member]) await noSidewaysScroll(page);
  await member.setViewportSize({ width: 390, height: 844 });
  await noSidewaysScroll(member);
});
