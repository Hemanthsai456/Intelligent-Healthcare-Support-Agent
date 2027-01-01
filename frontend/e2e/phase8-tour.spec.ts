import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { SAMPLES, processed } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/**
 * The demonstration (Phase 8): one denial notice from sign-in to a reviewed case, then each other role's first page.
 * With TOUR_SCREENSHOTS set to a folder it saves the pictures of docs/screenshots. It uploads its own copies, so it
 * also runs alone: `npx playwright test phase8`.
 */
const FOLDER = process.env.TOUR_SCREENSHOTS;

/** The app scrolls inside its main area, so the window is made as tall as the page, up to `most`. */
async function picture(page: Page, name: string, most = 1500): Promise<void> {
  if (!FOLDER) return;
  await expect(page.locator(".spinner")).toHaveCount(0);
  const size = page.viewportSize()!;
  const tall = await page.evaluate(() => Math.max(...[...document.querySelectorAll("main, main *")].map((e) => e.scrollHeight)) + 120);
  await page.setViewportSize({ width: size.width, height: Math.min(Math.max(tall, size.height), most) });
  await page.evaluate(() => document.querySelectorAll("main, main *").forEach((e) => { e.scrollTop = 0; }));
  await page.waitForTimeout(400); // let the layout settle
  await page.screenshot({ path: `${FOLDER}/${name}.png` });
  await page.setViewportSize(size);
}
const copy = (file: string) => Buffer.concat([readFileSync(`${SAMPLES}/${file}`), Buffer.from("\n% copy for the tour\n")]);
const language = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
let notice = "";
let number = "";

test.describe.serial("Demonstration tour", () => {
  test.use({ actionTimeout: 20_000, viewport: { width: 1366, height: 860 } });

  test("a member understands a denial in three languages and asks for a person", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByLabel("Email")).toBeVisible();
    await picture(page, "01-login", 860);
    await signIn(page, ACCOUNTS.member);
    await expect(page.getByRole("button", { name: "Understand a Claim Denial" })).toBeVisible();
    await picture(page, "02-member-home", 860);

    await page.getByRole("link", { name: "Denial help" }).click();
    const another = page.getByRole("button", { name: "Add another notice" });
    if (await another.isVisible()) await another.click();
    // A scan first: reading it takes some seconds, so the processing state is really on screen.
    await page.locator('input[type="file"]').setInputFiles({ name: "scanned_notice.pdf", mimeType: "application/pdf", buffer: copy("claim_denial_scanned.pdf") });
    await page.getByRole("button", { name: "Upload and read" }).click();
    if (FOLDER) { // with the models already loaded a scan can be read before this is seen; phase2-denials checks the stages
      await expect(page.getByText(/This page is a scan/)).toBeVisible();
      await page.screenshot({ path: `${FOLDER}/04-processing.png` });
    }
    await processed(page);

    await page.getByRole("link", { name: "Denial help" }).click();
    await page.getByLabel("What was denied?").selectOption("PRIOR_AUTHORIZATION");
    await page.locator('input[type="file"]').setInputFiles({ name: "mri_denial_notice.pdf", mimeType: "application/pdf", buffer: copy("prior_authorization_denial.pdf") });
    await picture(page, "03-upload");
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    notice = new URL(page.url()).searchParams.get("notice")!;
    await picture(page, "05-extracted-information", 1800);
    await page.getByRole("button", { name: "Confirm these details" }).click();
    await expect(page.getByText(/You confirmed these details/)).toBeVisible();

    await page.getByRole("tab", { name: "Explanation" }).click();
    await page.getByRole("button", { name: "Explain this notice" }).click();
    await expect(page.getByRole("heading", { name: "Why was it denied?" })).toBeVisible();
    await picture(page, "06-explanation-english");
    await language(page, "తెలుగు").click();
    await expect(page.locator(".denial-explanation mark, .denial-explanation blockquote, .denial-explanation q").first()).toBeVisible();
    await expect(page.locator(".denial-explanation")).toContainText(/[\u0C00-\u0C7F]{3}/);
    await picture(page, "07-explanation-telugu");
    await language(page, "हिन्दी").click();
    await expect(page.getByRole("heading", { name: "What this notice means" })).toHaveCount(0);
    await expect(page.locator(".denial-explanation")).toContainText(/[\u0900-\u097F]{3}/);
    await picture(page, "08-explanation-hindi");
    await language(page, "English").click();
    await expect(page.getByRole("heading", { name: "Why was it denied?" })).toBeVisible(); // a question is asked in the language on screen

    const questions = page.getByRole("region", { name: "Ask about this notice" });
    await questions.locator("button.chip").first().click();
    await expect(questions.getByRole("group", { name: "Answer" })).toHaveCount(1);
    await page.setViewportSize({ width: 1366, height: 3200 }); // tall enough to show whole parts of the page
    if (FOLDER) await questions.screenshot({ path: `${FOLDER}/09-follow-up-questions.png` });

    await page.locator(".denial-explanation").getByRole("button", { name: /^Sources \d+: .*version/ }).first().click();
    await page.getByRole("button", { name: "Show this in the plan document" }).and(page.locator(":visible")).first().click();
    const opened = page.locator("li", { has: page.getByRole("button", { name: "Hide the plan document" }) }).last();
    await expect(opened.locator("mark")).toBeVisible();
    if (FOLDER) await opened.screenshot({ path: `${FOLDER}/10-evidence-viewer.png` });
    await page.setViewportSize({ width: 1366, height: 860 });

    await page.getByRole("button", { name: "Request Human Support" }).last().click();
    await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText(/Support case \S+ was created/)).toBeVisible();
    number = (await page.locator("main").innerText()).match(/CASE-\d{4}-\d{6,}/)![0];
    await page.goto("/denials/history");
    await expect(page.locator("table.notice-history")).toContainText("mri_denial_notice.pdf");
    await picture(page, "12-denial-history", 860);
  });

  test("a support agent finds the notice in the review queue and opens it", async ({ page }) => {
    await signIn(page, ACCOUNTS.agent);
    await page.getByRole("link", { name: "Denial reviews" }).click();
    await page.getByRole("button", { name: number }).click();
    for (const step of ["Assign to me", "Start work"]) {
      await page.getByLabel("Case actions").getByRole("button", { name: step }).click();
      await page.getByRole("dialog").getByRole("button", { name: step }).click();
    }
    await expect(page.getByRole("region", { name: "Human review" })).toBeVisible();
    await page.getByRole("tab", { name: "Assigned to me" }).click();
    await expect(page.getByRole("row").filter({ hasText: number })).toBeVisible();
    await picture(page, "11-human-review", 1700);
  });

  test("another member gets nothing, and provider and administrator see their own pages", async ({ page, browser }) => {
    await signIn(page, "lee.member@example.test");
    await page.goto(`/denials?notice=${notice}`);
    await expect(page.locator("main")).not.toContainText("mri_denial_notice.pdf");
    const roles = [[ACCOUNTS.provider, "/provider", "13-provider-workspace"], [ACCOUNTS.admin, "/admin", "14-admin-dashboard"],
      [ACCOUNTS.admin, "/operations", "15-operations"]] as const;
    for (const [email, path, name] of roles) {
      const own = await (await browser.newContext({ viewport: { width: 1366, height: 860 } })).newPage();
      await signIn(own, email);
      await own.goto(path);
      await expect(own.locator("main h1")).toBeVisible();
      await own.waitForLoadState("networkidle");
      await picture(own, name);
      await own.context().close();
    }
  });
});
