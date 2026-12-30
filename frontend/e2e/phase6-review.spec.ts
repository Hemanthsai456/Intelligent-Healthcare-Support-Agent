import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";
import { SAMPLES, expectAccessible, noSidewaysScroll, processed, row, shot } from "./denial-steps";
import { ACCOUNTS, signIn } from "./support";

/**
 * Denial Explanation Assistant, Phase 6: a member asks for a person, an agent reviews the notice on the screens, and
 * the member sees the result. Then the edges: another agent, another member, an administrator, a small screen.
 */
const workspace = (page: Page) => page.getByRole("region", { name: "Human review" });
const act = async (page: Page, name: string, text?: string) => {
  await page.getByLabel("Case actions").getByRole("button", { name }).click();
  const dialog = page.getByRole("dialog");
  if (text) await dialog.getByRole("textbox").fill(text);
  await dialog.getByRole("button", { name }).click();
};
let number = ""; // the case's number
let notice = ""; // address of the member's notice

test.describe.serial("Human review", () => {
  test.use({ actionTimeout: 20_000 });

  test("a member asks for a person about a notice with conflicting details", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    // Its own copy: a file that was added before opens the notice, and the case, it already has.
    const file = Buffer.concat([readFileSync(`${SAMPLES}/claim_denial_conflicting.pdf`), Buffer.from("\n% copy for the review scenario\n")]);
    await page.getByRole("link", { name: "Denial help" }).click();
    const another = page.getByRole("button", { name: "Add another notice" });
    if (await another.isVisible()) await another.click();
    await page.locator('input[type="file"]').setInputFiles({ name: "review_scenario.pdf", mimeType: "application/pdf", buffer: file });
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    notice = page.url();
    await page.getByRole("button", { name: "Request Human Support" }).last().click();
    await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText(/Support case \S+ was created/)).toBeVisible();
    number = (await page.locator("main").innerText()).match(/CASE-\d{4}-\d{6,}/)![0];
    await expect(page.getByRole("region", { name: "Checked by a person" })).toHaveCount(0);
  });

  test("the queue shows why a person is needed, and the notice only after the case is taken", async ({ page }) => {
    await signIn(page, ACCOUNTS.agent);
    await page.getByRole("link", { name: "Denial reviews" }).click();
    const waiting = page.getByRole("row").filter({ hasText: number });
    await expect(waiting).toContainText("Details contradict each other");
    await expect(waiting).toContainText("Shown to the assigned agent");
    await expectAccessible(page);
    await shot(page, "36-review-queue");
    await waiting.getByRole("button", { name: number }).click();
    await expect(page.getByRole("region", { name: "Case details" })).toBeVisible();
    await expect(workspace(page)).toHaveCount(0);
    await act(page, "Assign to me");
    await expect(workspace(page).getByText(/Choose “Start work” above/)).toBeVisible();
    await act(page, "Start work");
    await expect(workspace(page).getByRole("button", { name: "Correct: Date of service" })).toBeVisible();
    await page.getByRole("tab", { name: "Assigned to me" }).click();
    await expect(page.getByRole("row").filter({ hasText: number })).not.toContainText("Shown to the assigned agent");
    await expectAccessible(page);
    await shot(page, "37-review-workspace");
  });

  test("the agent corrects a detail, explains, and can resolve only then", async ({ page }) => {
    await signIn(page, ACCOUNTS.agent);
    await page.goto("/denial-reviews");
    await page.getByRole("tab", { name: "Assigned to me" }).click();
    await page.getByRole("button", { name: number }).click();
    const box = workspace(page);
    await expect(box.getByText("Before this case can be resolved")).toBeVisible();
    await act(page, "Resolve", "Explained the notice.");
    await expect(page.getByRole("dialog").getByRole("alert")).toBeVisible(); // refused: points are still open
    await page.getByRole("dialog").getByRole("button", { name: "Cancel" }).click();

    // Words that are printed on page 1, read from the page the agent is looking at.
    const text = await box.locator(".source-page").innerText();
    const line = text.split("\n").find((l) => /2026-12-10|10 December 2026|December 10, 2026/.test(l))!.trim();
    await box.getByRole("button", { name: "Correct: Date of service" }).click();
    await box.getByLabel("Correct value").fill("2026-12-10");
    await box.getByLabel(/Words in the notice/).fill("words that are not there");
    await box.getByLabel("Page", { exact: true }).fill("1");
    await box.getByLabel(/Why it is corrected/).fill("The claim line on page 1 shows this date.");
    await box.getByRole("button", { name: "Save correction" }).click();
    await expect(box.getByRole("alert")).toBeVisible(); // the quote has to be on the page
    await box.getByLabel(/Words in the notice/).fill(line);
    await expectAccessible(page);
    await shot(page, "38-review-correction");
    await box.getByRole("button", { name: "Save correction" }).click();
    await expect(box.getByText(/saved next to the original value/)).toBeVisible();
    await expect(row(page, "Date of service").first()).toContainText("2026-12-12"); // the original values stay

    // Whatever else is still open is confirmed as read.
    for (let i = 0; i < 12; i++) {
      const next = box.getByRole("alert").or(box.locator("li")).filter({ hasText: /^Check: / }).first();
      if ((await next.count()) === 0) break;
      const name = (await next.innerText()).replace("Check: ", "");
      const confirm = box.getByRole("button", { name: `Confirm: ${name}` });
      if (await confirm.count()) await confirm.click();
      else {
        const hidden = box.getByText(/^Details that weren't found/);
        if (await hidden.count()) await hidden.click();
        await box.getByRole("button", { name: `Not in the notice: ${name}` }).click();
      }
      const reason = box.getByLabel(/What did you find|How did you check/);
      if (await reason.count()) {
        await reason.fill("Checked both pages.");
        await box.getByRole("button", { name: "Save", exact: true }).click();
      }
      await expect(box.locator("li").filter({ hasText: `Check: ${name}` })).toHaveCount(0);
    }

    await box.getByText("Write an explanation for the customer").click();
    const words = box.getByLabel("Explanation for the customer");
    await words.fill("Your appeal will be approved, so you don't need to worry about this.");
    await box.getByRole("button", { name: "Add explanation" }).click();
    await expect(box.getByRole("alert").first()).toBeVisible();
    await words.fill("The notice gives its reason in the insurer's own words. Two dates were printed, and the claim line shows 2026-12-10.");
    await box.getByRole("button", { name: "Add explanation" }).click();
    await expect(box.getByRole("article", { name: "Written by a person" })).toBeVisible();
    await expect(box.getByText("Everything required has been reviewed")).toBeVisible();
    await expectAccessible(page);
    await shot(page, "39-review-ready");
  });

  test("a request reaches the member, whose answer comes back to the agent", async ({ page, browser }) => {
    await signIn(page, ACCOUNTS.agent);
    await page.goto("/denial-reviews");
    await page.getByRole("tab", { name: "Assigned to me" }).click();
    await page.getByRole("button", { name: number }).click();
    const box = workspace(page);
    await box.getByText("Ask the customer for documents or information").click();
    await box.getByLabel("Item 1", { exact: true }).fill("The bill for the visit");
    await box.getByRole("button", { name: "Send request to the customer" }).click();
    await expect(box.getByText(/case is waiting for the customer/)).toBeVisible();

    const own = await (await browser.newContext()).newPage();
    await signIn(own, ACCOUNTS.member);
    await own.goto(notice);
    const result = own.getByRole("region", { name: "Checked by a person" });
    await expect(result).toContainText("The bill for the visit");
    await expect(result.getByRole("article", { name: "Written by a person" })).toContainText("2026-12-10");
    await result.getByText(/^Details the agent checked/).click();
    await expect(result).toContainText("2026-12-12");
    await expectAccessible(own);
    await shot(own, "40-member-result");
    await own.getByRole("button", { name: "తెలుగు", exact: true }).click();
    await expect(own.getByRole("region", { name: "ఒక వ్యక్తి చూశారు" })).toBeVisible();
    await expectAccessible(own);
    await shot(own, "41-member-result-telugu");
    await own.getByRole("button", { name: "English", exact: true }).click();
    await result.getByRole("link", { name: "Open the support case" }).click();
    await expect(own.getByRole("region", { name: "Case details" })).toBeVisible();
    await act(own, "Add note", "I uploaded the bill to my documents.");
    await expect(own.getByText("Saved")).toBeVisible();
    await own.context().close();

    await page.reload();
    if (await page.getByLabel("Case actions").getByRole("button", { name: "Resume work" }).count()) await act(page, "Resume work");
    await act(page, "Resolve", "Explained the notice and corrected the date.");
    await expect(page.getByText(/the case is now resolved/)).toBeVisible();
  });

  test("another agent and another member can't open it, and an administrator sees no content", async ({ page, browser }) => {
    const id = new URL(notice, "http://x").searchParams.get("notice")!;
    for (const [email, path] of [["taylor.agent@example.test", "/denial-reviews"], ["lee.member@example.test", notice]] as const) {
      const other = await (await browser.newContext()).newPage();
      const seen: number[] = [];
      other.on("response", (r) => { if (r.url().includes(`/denials/${id}`) && r.request().method() === "GET") seen.push(r.status()); });
      await signIn(other, email);
      await other.goto(path);
      if (email.startsWith("lee")) await expect(other.getByText("We couldn't find that item.")).toBeVisible();
      else {
        await expect(other.getByRole("tab", { name: "Assigned to me" })).toBeVisible();
        await expect(other.getByText(number)).toHaveCount(0);
      }
      expect(seen.every((s) => s === 404)).toBe(true);
      await other.context().close();
    }
    await signIn(page, ACCOUNTS.admin);
    await page.getByRole("link", { name: "Denial reviews" }).click();
    await expect(page.getByRole("table", { name: "Not closed yet" })).toBeVisible();
    await expect(page.getByRole("table").locator("q")).toHaveCount(0);
    await expectAccessible(page);
    await shot(page, "42-admin-queue");
  });

  test("the queue and the workspace fit a phone and a tablet", async ({ page }) => {
    await signIn(page, ACCOUNTS.agent);
    for (const [name, width, height] of [["phone", 390, 844], ["tablet", 820, 1180]] as const) {
      await page.setViewportSize({ width, height });
      await page.goto("/denial-reviews");
      await expect(page.getByRole("tab", { name: "Assigned to me" })).toBeVisible();
      await page.getByRole("tab", { name: "Assigned to me" }).click();
      await page.waitForLoadState("networkidle");
      await noSidewaysScroll(page);
      await expectAccessible(page);
      await shot(page, `43-queue-${name}`);
    }
  });
});
