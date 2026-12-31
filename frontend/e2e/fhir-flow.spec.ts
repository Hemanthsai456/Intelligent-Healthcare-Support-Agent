import { readFile } from "node:fs/promises";
import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, noSidewaysScroll, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

async function save(page: Page, button: string): Promise<{ name: string; data: Record<string, unknown> }> {
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: button }).click();
  const download = await waiting;
  return { name: download.suggestedFilename(), data: JSON.parse(await readFile(await download.path(), "utf8")) };
}

/** A clinic sends a claim file from its own system; the member then takes all own records along, that claim included. */
test("a claim goes in and the member's records come out in the health standard format", async ({ browser }) => {
  const provider = await (await browser.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  await signIn(provider, ACCOUNTS.provider);
  await provider.getByRole("link", { name: "Claims", exact: true }).click();
  await provider.getByRole("button", { name: "Import FHIR file" }).click();
  const example = (await save(provider, "Download an example file")).data;
  const choose = (claim: unknown) => provider.getByLabel("FHIR claim file")
    .setInputFiles({ name: "claim.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(claim)) });

  await choose({ ...example, total: { value: 135, currency: "EUR" } });
  await expect(provider.getByText("The amount must be in USD.")).toBeVisible();
  await expect(provider.getByRole("button", { name: "Send claim" })).toHaveCount(0);
  await shot(provider, "fhir-1-refused");

  await choose({ ...example, diagnosis: [{ sequence: 1, diagnosisCodeableConcept: { text: "Synthetic" } }] });
  await expect(provider.getByText("Ready to send")).toBeVisible();
  await expect(provider.getByText(/"diagnosis" has no place/)).toBeVisible();
  await expectAccessible(provider);
  await shot(provider, "fhir-2-ready");
  await provider.getByRole("button", { name: "Send claim" }).click();
  const number = await provider.locator("#desk-claim").innerText();
  await expect(provider.getByText("$135.00").first()).toBeVisible();
  const one = await save(provider, "Download as FHIR");
  expect(one.name).toBe(`${number}.fhir.json`);

  const member = await (await browser.newContext({ viewport: { width: 375, height: 740 } })).newPage();
  await signIn(member, ACCOUNTS.member);
  await member.goto("/claims");
  const mine = await save(member, "Download my records");
  const found = (mine.data.entry as { resource: { resourceType: string; id: string } }[]).map((e) => `${e.resource.resourceType}/${e.resource.id}`);
  expect(found).toContain(`Claim/${number}`);
  expect(found).toContain("ExplanationOfBenefit/SYN-CLM-2026-000104");
  await noSidewaysScroll(member);
  await expectAccessible(member);
  await shot(member, "fhir-3-member-phone");
});
