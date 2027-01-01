import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

async function savePdf(page: Page, button: string, name: string): Promise<Buffer> {
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: button }).click();
  const download = await waiting;
  expect(download.suggestedFilename()).toBe(name);
  const content = await readFile(await download.path());
  expect(content.subarray(0, 5).toString()).toBe("%PDF-");
  return content;
}

/** A clinic imports a patient's bill; then the clinic, the insurer and the member save that claim as a PDF to read. */
test("a bill goes in as a PDF and the claim comes out as a PDF, for everyone", async ({ browser }) => {
  const day = new Date().toISOString().slice(0, 10);
  const paper = await (await browser.newContext()).newPage();
  await paper.setContent(`<h1>Itemized bill</h1><p>Our clinic</p><table><tr><td>Member ID:</td><td>SYN-M-000001</td></tr>
    <tr><td>Date of service:</td><td>${day}</td></tr></table><table><tr><th>Service</th><th>Amount</th></tr>
    <tr><td>Office visit</td><td>$135.00</td></tr></table><p>Total charges: $135.00</p>`);
  const bill = await paper.pdf();

  const provider = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(provider, ACCOUNTS.provider);
  await provider.getByRole("link", { name: "Claims", exact: true }).click();
  await provider.getByRole("button", { name: "Import a bill (PDF)" }).click();
  await expectAccessible(provider);
  await shot(provider, "bill-1-import");
  await provider.getByLabel("Bill", { exact: true }).setInputFiles({ name: "bill.pdf", mimeType: "application/pdf", buffer: bill });
  await expect(provider.getByText("Filled in from bill.pdf")).toBeVisible();
  await expect(provider.getByLabel("Member number")).toHaveValue("SYN-M-000001");
  await expect(provider.getByLabel("Service date")).toHaveValue(day);
  await expect(provider.getByLabel("Service", { exact: true })).toHaveValue("Office visit");
  await expect(provider.getByLabel("Billed amount (USD)")).toHaveValue("135.00");
  await expectAccessible(provider);
  await shot(provider, "bill-2-form");
  await provider.getByRole("button", { name: "Submit claim" }).click();
  await expect(provider.getByRole("article")).toContainText("$135.00");
  await expect(provider.getByRole("article")).toContainText("bill.pdf");
  const number = await provider.locator("#desk-claim").innerText();
  await savePdf(provider, "Download this claim (PDF)", `${number}.pdf`);
  await expect(provider.getByText(/FHIR/)).toHaveCount(0);

  const insurer = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(insurer, ACCOUNTS.processor);
  await insurer.getByRole("link", { name: "Claim processing", exact: true }).click();
  await insurer.getByRole("button", { name: new RegExp(number) }).click();
  await savePdf(insurer, "Download this claim (PDF)", `${number}.pdf`);
  await expect(insurer.getByText(/FHIR/)).toHaveCount(0);

  const member = await (await browser.newContext({ viewport: { width: 375, height: 740 } })).newPage();
  await signIn(member, ACCOUNTS.member);
  await member.goto("/claims");
  await savePdf(member, "Download my records (PDF)", "my-records-SYN-M-000001.pdf");
  await member.goto(`/claims?open=${number}`);
  await savePdf(member, "Download this claim (PDF)", `${number}.pdf`);
  await noSidewaysScroll(member);
  await expectAccessible(member);
  await shot(member, "bill-3-member-phone");
});
