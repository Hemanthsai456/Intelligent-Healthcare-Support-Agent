import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Browser, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

const SAMPLES = resolve(dirname(fileURLToPath(import.meta.url)), "../../backend/data/samples/documents");
const today = () => new Date().toISOString().slice(0, 10);

async function openAs(browser: Browser, email: string): Promise<Page> {
  const page = await (await browser.newContext({ viewport: { width: 1366, height: 768 }, acceptDownloads: true })).newPage();
  await signIn(page, email);
  await page.getByRole("link", { name: "Prior authorizations", exact: true }).click();
  return page;
}

/** Request with a document, a question, a reply with another document, approval, then a claim that uses it. */
test("a prior authorization is requested, questioned, approved and used on a claim", async ({ browser }) => {
  const [provider, insurer, member] = await Promise.all([
    openAs(browser, ACCOUNTS.provider), openAs(browser, ACCOUNTS.processor), openAs(browser, ACCOUNTS.member),
  ]);

  await provider.getByRole("button", { name: "New request" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Planned date").fill(today());
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await provider.getByLabel("Service", { exact: true }).selectOption("MRI (outpatient)");
  await provider.getByLabel("Why the service is needed").fill("Back pain after six weeks of therapy (fictional).");
  await provider.getByLabel("Upload a file").setInputFiles(resolve(SAMPLES, "pa_request_mri_complete.pdf"));
  await expect(provider.getByRole("button", { name: "Remove pa_request_mri_complete.pdf" })).toBeVisible();
  await expectAccessible(provider);
  await shot(provider, "auth-1-request");
  await provider.getByRole("button", { name: "Send request" }).click();
  const title = provider.locator("#desk-request");
  await expect(title).toHaveText(/^SYN-AUTH-\d{4}-\d{6}$/);
  const number = await title.innerText();

  await insurer.getByRole("button", { name: new RegExp(number) }).click(); // appears without a reload
  const download = insurer.waitForEvent("download");
  await insurer.getByRole("button", { name: "Download pa_request_mri_complete.pdf" }).click();
  expect((await download).suggestedFilename()).toBe("pa_request_mri_complete.pdf");
  await insurer.getByRole("button", { name: "Start review" }).click();
  await insurer.getByRole("button", { name: "Ask for information" }).click();
  await insurer.getByLabel("Message to the provider and the member").fill("Please attach the clinical notes.");
  await insurer.getByRole("button", { name: "Send request" }).click();
  await expect(member.getByText("Please attach the clinical notes.")).toBeVisible();

  await provider.getByLabel("Your reply to the insurer").fill("Clinical notes attached, private reply.");
  await provider.getByLabel("Upload a file").setInputFiles(resolve(SAMPLES, "clinical_note_summary.pdf"));
  await expect(provider.getByRole("button", { name: "Remove clinical_note_summary.pdf" })).toBeVisible();
  await expectAccessible(provider);
  await provider.getByRole("button", { name: "Send to insurer" }).click();

  await expect(insurer.getByRole("button", { name: "Download clinical_note_summary.pdf" })).toBeVisible();
  await insurer.getByRole("button", { name: "Approve", exact: true }).click();
  await expectAccessible(insurer);
  await shot(insurer, "auth-2-decision");
  await insurer.getByRole("button", { name: "Confirm approval" }).click();
  await expect(member.getByText("Insurer approved the request")).toBeVisible();
  await expect(member.getByText("private reply")).toHaveCount(0);
  await expectAccessible(member);
  await shot(member, "auth-3-member");

  await provider.getByRole("link", { name: "Claims", exact: true }).click();
  await provider.getByRole("button", { name: "New claim" }).click();
  await provider.getByLabel("Member number").fill("SYN-M-000001");
  await provider.getByLabel("Service date").fill(today());
  await provider.getByRole("button", { name: "Check coverage" }).click();
  await provider.getByLabel("Service", { exact: true }).selectOption("MRI (outpatient)");
  await expect(provider.getByLabel("Prior authorization number")).toHaveValue(number);
  await provider.getByLabel("Billed amount (USD)").fill("777");
  await provider.getByLabel("Or use one you uploaded before").selectOption({ label: "clinical_note_summary.pdf" });
  await provider.getByRole("button", { name: "Submit claim" }).click();
  await expect(provider.locator("#desk-claim")).toHaveText(/^SYN-CLM-/);
  const claim = await provider.locator("#desk-claim").innerText();
  await insurer.getByRole("link", { name: "Claim processing" }).click();
  await insurer.getByRole("button", { name: new RegExp(claim) }).click();
  await expect(insurer.getByText(`${number} is approved for this visit.`)).toBeVisible();
  await expect(insurer.getByRole("button", { name: "Download clinical_note_summary.pdf" })).toBeVisible();
  await shot(insurer, "auth-4-claim-check");

  for (const page of [provider, insurer, member]) await noSidewaysScroll(page);
  await member.setViewportSize({ width: 390, height: 844 });
  await noSidewaysScroll(member);
});
