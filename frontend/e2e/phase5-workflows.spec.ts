import { expect, test, type Page } from "@playwright/test";
import { SAMPLES, add, expectAccessible, noSidewaysScroll, processed, row, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/**
 * Denial Explanation Assistant, Phase 5: the five customer scenarios from the way in to a person, plus the history
 * page, screen sizes and what each role sees. Synthetic notices only. Runs last, on the database the others used.
 */
const CARD = "Understand a Claim Denial";
const PHONE = { width: 390, height: 844 };
const TABLET = { width: 820, height: 1180 };
const DESKTOP = { width: 1366, height: 768 };
const language = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const explanation = (page: Page) => page.locator(".denial-explanation");
/** The table scrolls inside its box, so a page without a side scroll bar can still hide the last column. */
const wholeTable = (page: Page) => expect(page.locator("table.notice-history").evaluate((t) => {
  const box = t.parentElement as HTMLElement;
  return [t as HTMLElement, box].every((e) => e.scrollWidth <= e.clientWidth + 1);
})).resolves.toBe(true);
let explained = ""; // address of the member's own explained notice, used by the scenarios after the first

async function explain(page: Page): Promise<void> {
  await page.getByRole("tab", { name: "Explanation" }).click();
  await page.getByRole("button", { name: "Explain this notice" }).click();
  await expect(explanation(page).getByRole("region", { name: "What happened?" })).toBeVisible();
}

test.describe.serial("Customer workflows", () => {
  test.use({ actionTimeout: 20_000 });

  test("scenario 1: from the assistant to an explanation, Telugu, a question, a source and back", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    const start = page.getByRole("button", { name: CARD });
    await expect(start).toBeVisible();
    await expectAccessible(page);
    await shot(page, "20-entry-card");
    await start.click();
    await page.getByLabel("What was denied?").selectOption("PRIOR_AUTHORIZATION");
    await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/prior_authorization_denial.pdf`);
    await expect(page.getByText(/PDF, PNG or JPEG · up to/)).toBeVisible();
    await expectAccessible(page);
    await shot(page, "21-start");
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    await expect(row(page, "Reason stated in the notice")).toContainText("Extracted");
    await page.getByRole("button", { name: "Edit provider name" }).or(page.getByRole("button", { name: "Edit reason stated in the notice" })).first().click();
    await page.getByRole("button", { name: "Cancel" }).click();
    await page.getByRole("button", { name: "Confirm these details" }).click();
    await expect(page.getByText(/You confirmed these details/)).toBeVisible();
    await explain(page);
    explained = page.url();
    const quote = (await explanation(page).locator(".explain-summary blockquote").first().innerText()).trim();

    await language(page, "తెలుగు").click();
    await expect(page.getByRole("region", { name: "ఈ నోటీసు అర్థం ఏమిటి" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "తిరస్కరణ సహాయం" })).toBeVisible();
    await expect(explanation(page).locator(".explain-summary blockquote").first()).toHaveText(quote);
    const questions = page.getByRole("region", { name: "ఈ నోటీసు గురించి అడగండి" });
    await questions.locator("button.chip").first().click();
    await expect(questions.getByRole("group", { name: "సమాధానం" })).toHaveCount(1);
    await expectAccessible(page);
    await shot(page, "22-telugu-question");

    await language(page, "English").click();
    await expect(page.getByRole("region", { name: "What this notice means" })).toBeVisible();
    // A plan document has a version, and the notice and the records don't, so the numbered link names it.
    await explanation(page).getByRole("button", { name: /^Sources \d+: .*version/ }).first().click();
    const show = page.getByRole("button", { name: "Show this in the plan document" }).and(page.locator(":visible")).first();
    await show.click();
    const opened = page.locator("li", { has: page.getByRole("button", { name: "Hide the plan document" }) }).last();
    await expect(opened.locator("mark")).toBeVisible();
    const words = (s: string) => s.replace(/\s+/g, " ").trim();
    expect(words(await opened.locator("mark").innerText())).toBe(words(await opened.locator("blockquote").first().innerText()));
    await expectAccessible(page);
    await shot(page, "23-plan-document");

    await page.getByRole("link", { name: "Assistant" }).click();
    const card = page.getByRole("region", { name: CARD });
    await expect(card.getByText("prior_authorization_denial.pdf")).toBeVisible();
    await shot(page, "24-card-with-latest");
  });

  test("scenario 2: a notice without a reason says so and asks for a person", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await add(page, "service_denial_no_reason.pdf");
    await processed(page);
    await expect(row(page, "Reason stated in the notice")).toContainText("Missing");
    await shot(page, "25-missing-reason");
    await explain(page);
    await expect(explanation(page)).toContainText("We couldn't find a reason in the notice");
    await page.getByRole("button", { name: "Request Human Support" }).last().click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Why do you need a person?").selectOption("REASON_UNCLEAR");
    await expectAccessible(page);
    await shot(page, "26-support-reasons");
    await dialog.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText(/Support case \S+ was created/)).toBeVisible();
    await page.getByRole("link", { name: "See this case" }).first().click();
    await expect(page.getByRole("region", { name: "Case details" })).toBeVisible();
  });

  test("scenario 3: an unreadable scan reports nothing and says what to do", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    // A page of grey blotches: a valid picture with no words in it.
    const picture = await page.evaluate(() => {
      const c = Object.assign(document.createElement("canvas"), { width: 1000, height: 1300 });
      const g = c.getContext("2d")!;
      g.fillStyle = "#ddd";
      g.fillRect(0, 0, 1000, 1300);
      g.filter = "blur(30px)";
      g.fillStyle = "#999";
      for (let i = 0; i < 12; i++) g.fillRect(80, 80 + i * 100, 800, 40);
      return c.toDataURL("image/png").split(",")[1]!;
    });
    await page.getByRole("link", { name: "Denial help" }).click();
    await page.locator('input[type="file"]').setInputFiles({ name: "blurred_notice.png", mimeType: "image/png", buffer: Buffer.from(picture, "base64") });
    await expect(page.getByRole("img", { name: "Preview of the selected image" })).toBeVisible();
    await page.getByRole("button", { name: "Upload and read" }).click();
    await expect(page.getByText("The document couldn't be read")).toBeVisible({ timeout: 90_000 });
    await expect(page.getByText(/Nothing was extracted, so nothing is reported as missing/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Upload a clearer copy" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Confirm these details" })).toHaveCount(0);
    await expectAccessible(page);
    await shot(page, "27-unreadable");
    await page.getByRole("button", { name: "Request Human Support" }).click();
    await expect(page.getByRole("dialog").getByLabel("Why do you need a person?")).toHaveValue("DOCUMENT_UNREADABLE");
  });

  test("scenario 4: conflicting details are warned about, kept, and can go to a person", async ({ page }) => {
    await signIn(page, ACCOUNTS.provider);
    await add(page, "claim_denial_conflicting.pdf");
    await processed(page);
    await expect(page.getByText("Some details disagree")).toBeVisible();
    await expect(row(page, "Date of service")).toContainText("2026-12-10");
    await expect(row(page, "Date of service")).toContainText("2026-12-12");
    await explain(page);
    await expect(page.getByText("Needs a person's check")).toBeVisible();
    await shot(page, "28-conflict-explained");
    await page.getByRole("button", { name: "Request Human Support" }).last().click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("Why do you need a person?")).toHaveValue("EVIDENCE_CONFLICTS");
    await dialog.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText(/Support case \S+ was created/)).toBeVisible();
  });

  test("scenario 5: another member can't see the notice, its explanation or the history", async ({ page }) => {
    expect(explained).toContain("notice=");
    const answers: number[] = [];
    page.on("response", (r) => {
      if (/\/denials\/[0-9a-f-]{36}/.test(r.url()) && r.request().method() === "GET") answers.push(r.status());
    });
    await signIn(page, "lee.member@example.test");
    await page.goto(explained);
    await expect(page.getByText("We couldn't find that item.")).toBeVisible();
    await expect(page.getByText("prior_authorization_denial.pdf")).toHaveCount(0);
    expect(answers.length).toBeGreaterThan(0);
    expect(new Set(answers)).toEqual(new Set([404]));
    await shot(page, "29-not-yours");
    await page.goto("/denials/history");
    await expect(page.getByText("No denial notices yet")).toBeVisible();
  });

  test("the history lists every notice with its state and opens the right place", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.getByRole("link", { name: "Denial help" }).click();
    await page.getByRole("link", { name: "All your notices" }).click();
    const first = page.getByRole("row").filter({ hasText: "prior_authorization_denial.pdf" });
    await expect(first).toContainText("English");
    await expect(page.getByRole("row").filter({ hasText: "blurred_notice.png" })).toContainText("Unreadable");
    await expect(page.getByRole("row").filter({ hasText: "service_denial_no_reason.pdf" })).toContainText("Support requested");
    await expectAccessible(page);
    await shot(page, "30-history");
    for (const width of [1280, 1399, 1400, 1920]) {
      await page.setViewportSize({ width, height: 800 });
      await wholeTable(page);
    }
    await first.getByRole("link", { name: /^Questions/ }).click();
    await expect(page.getByLabel("Your question")).toBeFocused();
    await expect(page.getByRole("group", { name: "సమాధానం" }).or(page.getByRole("group", { name: "Answer" }))).toHaveCount(1);
  });

  for (const [name, size] of [["phone", PHONE], ["tablet", TABLET], ["desktop", DESKTOP]] as const) {
    test(`every screen fits a ${name}, in Hindi too`, async ({ page }) => {
      await page.setViewportSize(size);
      await signIn(page, ACCOUNTS.member);
      await noSidewaysScroll(page);
      await page.screenshot({ path: process.env.E2E_SCREENSHOTS ? `${process.env.E2E_SCREENSHOTS}/31-assistant-${name}.png` : undefined });
      await page.goto("/denials");
      await language(page, "हिन्दी").click();
      for (const [path, ready, file] of [["/denials", "अस्वीकृति नोटिस जोड़ें", "start"], ["/denials/history", "आपके अस्वीकृति नोटिस", "history"]] as const) {
        await page.goto(path);
        await expect(page.getByRole("heading", { name: ready })).toBeVisible();
        if (file === "history") await expect(page.getByRole("button", { name: "prior_authorization_denial.pdf" })).toBeVisible();
        await noSidewaysScroll(page);
        if (file === "history") await wholeTable(page);
        await expectAccessible(page);
        await shot(page, `32-${file}-${name}-hindi`);
      }
      await page.goto(explained.replace(/&view=.*/, ""));
      await expect(page.getByRole("button", { name: "क्लेम" }).or(page.getByRole("tab", { name: "जानकारी जाँचें" }))).toBeVisible();
      await noSidewaysScroll(page);
      await expectAccessible(page);
      await shot(page, `33-review-${name}-hindi`);
      await page.goto(explained);
      await expect(page.getByRole("region", { name: "इस नोटिस का मतलब" })).toBeVisible();
      await noSidewaysScroll(page);
      await expectAccessible(page);
      await shot(page, `34-explanation-${name}-hindi`);
    });
  }

  test("an administrator sees counts, and no notice", async ({ page }) => {
    await signIn(page, ACCOUNTS.admin);
    await expect(page.getByRole("link", { name: "Denial help" })).toHaveCount(0);
    await page.goto("/admin");
    await page.getByRole("tab", { name: "Support operations" }).click();
    const panel = page.getByRole("region", { name: "Denial notices" });
    await expect(panel).toContainText("Notices added");
    await expect(panel).not.toContainText(".pdf");
    await shot(page, "35-admin-counts");
    await page.goto(explained);
    await expect(explanation(page)).toHaveCount(0);
    await expect(page.getByText("prior_authorization_denial.pdf")).toHaveCount(0);
  });

  test("a provider starts from the workspace and sees only their own notices", async ({ page }) => {
    await signIn(page, ACCOUNTS.provider);
    await page.goto("/provider");
    await expect(page.getByRole("region", { name: CARD }).getByText("claim_denial_conflicting.pdf")).toBeVisible();
    await expectAccessible(page);
    await shot(page, "36-provider-workspace");
    await page.goto(explained);
    await expect(page.getByText("We couldn't find that item.")).toBeVisible();
  });
});
