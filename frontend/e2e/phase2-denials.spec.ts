import { expect, test } from "@playwright/test";
import { SAMPLES, add, expectAccessible, noSidewaysScroll, processed, row, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/**
 * Denial Explanation Assistant, Phase 2: a synthetic denial notice is uploaded, read (with the real local OCR for the
 * scan), checked, corrected and confirmed; a conflicting one is handed to a support agent. With E2E_SCREENSHOTS set
 * to a folder, each screen is saved there. Runs after flagship.spec.ts on the same fresh synthetic database.
 */
test.describe.serial("Denial notice intake", () => {
  test("a member uploads a notice from the assistant, corrects a detail and confirms", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.getByRole("button", { name: "Understand a Claim Denial" }).click();
    await page.getByLabel("What was denied?").selectOption("MEDICAL_CLAIM");
    await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/claim_denial.pdf`);
    await shot(page, "1-upload");
    await expectAccessible(page);
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    await expect(row(page, "Claim reference")).toContainText("SYN-CLM-2026-000105");
    await expect(row(page, "Reason stated in the notice")).toContainText("The service is not listed in the plan's benefits.");
    await expectAccessible(page);
    await shot(page, "3-review");
    await page.getByRole("button", { name: "Edit date of service" }).click();
    await page.getByLabel("Correct value for date of service").fill("2026-12-03");
    await page.getByRole("button", { name: "Save correction" }).click();
    await expect(row(page, "Date of service")).toContainText("Your correction: 2026-12-03");
    await expect(row(page, "Date of service")).toContainText("December 2, 2026");
    await page.getByRole("button", { name: "Confirm these details" }).click();
    await expect(page.getByText(/You confirmed these details/)).toBeVisible();
    await shot(page, "4-corrected-and-confirmed");
  });

  test("a scanned notice shows its stages and is read with the local OCR", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await add(page, "claim_denial_scanned.pdf");
    await expect(page.getByRole("status", { name: "Progress" })).toBeVisible();
    await expect(page.getByText(/This page is a scan/)).toBeVisible();
    await shot(page, "2-processing");
    await processed(page);
    await expect(row(page, "Claim reference")).toContainText("SYN-CLM-2026-000105");
    await expect(row(page, "Claim reference")).toContainText("read from a scan");
  });

  test("a document that is not a notice, and a damaged file, are explained", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await add(page, "not_a_denial_support_letter.pdf");
    await expect(page.getByText("This doesn't look like a denial notice")).toBeVisible();
    await shot(page, "6-not-a-denial-notice");
    await page.getByRole("button", { name: "Add another notice" }).click();
    await page.locator('input[type="file"]').setInputFiles({ name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.7 broken") });
    await page.getByRole("button", { name: "Upload and read" }).click();
    await expect(page.getByText("This file can't be opened")).toBeVisible();
    await shot(page, "7-damaged-file");
  });

  test("a conflicting notice goes to a person, and only the assigned agent sees it", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await add(page, "claim_denial_conflicting.pdf");
    await processed(page);
    await expect(row(page, "Date of service")).toContainText("2026-12-10");
    await expect(row(page, "Date of service")).toContainText("2026-12-12");
    await shot(page, "5-conflicting-values");
    await page.getByRole("button", { name: "Ask a person for help" }).click();
    await page.getByLabel(/What do you need help with/).fill("Which date is right? (synthetic)");
    await page.getByRole("button", { name: "Send request" }).click();
    const open = page.getByText("A person will look at this").locator("..");
    await expect(open).toBeVisible();
    const number = (await open.locator(".mono").innerText()).trim();
    await page.getByRole("button", { name: /sign out/i }).click();

    await signIn(page, ACCOUNTS.agent);
    await page.getByText(number).first().click();
    await page.getByRole("button", { name: "Assign to me" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Assign to me" }).click();
    const linked = page.getByText("Linked denial notice");
    await expect(linked).toBeVisible();
    await expect(row(page, "Date of service")).toContainText("2026-12-12");
    await expect(page.getByRole("button", { name: "Confirm these details" })).toHaveCount(0);
    await expectAccessible(page);
    await shot(page, "8-agent-view");
  });

  test("a provider can use it for a notice they were sent, on a phone-sized screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, ACCOUNTS.provider);
    await page.goto("/denials");
    await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/prior_authorization_denial.pdf`);
    await noSidewaysScroll(page);
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    await expect(page.getByText("Prior authorization denial").first()).toBeVisible();
    await noSidewaysScroll(page);
    await expectAccessible(page);
    await shot(page, "9-phone");
  });
});
