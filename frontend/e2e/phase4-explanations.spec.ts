import { expect, test, type Page } from "@playwright/test";
import { ACCOUNTS, signIn } from "./support";
import { SAMPLES, expectAccessible, noSidewaysScroll, processed, shot } from "./denial-steps";

/**
 * Denial Explanation Assistant, Phase 4: a notice is explained in three languages, its sources are opened, questions
 * are answered, and a person is asked to help. Continues with the notices phase2-denials.spec.ts added.
 */
const part = (page: Page, name: string) => page.getByRole("region", { name, exact: true });

async function openExplanation(page: Page, file: string): Promise<void> {
  await page.getByRole("link", { name: "Denial help" }).click();
  await page.getByRole("button", { name: file }).first().click();
  await page.getByRole("tab", { name: "Explanation" }).click();
  await expect(page.locator(".denial-explanation")).toBeVisible(); // in the language it was last written in
}

async function inEnglish(page: Page): Promise<void> {
  await page.getByRole("button", { name: "English", exact: true }).click();
  await expect(part(page, "What happened?")).toBeVisible();
}

test.describe.serial("Denial explanations", () => {
  test("a member reads the explanation and opens the sources behind it", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await openExplanation(page, "claim_denial.pdf");
    await page.getByRole("button", { name: "Explain this notice" }).click();
    for (const name of ["What happened?", "Why was it denied?", "What does this mean for you?", "What information is missing?", "What can you do next?", "Important information"])
      await expect(part(page, name)).toBeVisible();
    const why = part(page, "Why was it denied?");
    await expect(why.getByText("The service is not listed in the plan's benefits.", { exact: true })).toBeVisible();
    await expect(why.getByText("Stated in a plan document").first()).toBeVisible();
    await expect(part(page, "Important information")).toContainText("June 16, 2027");
    // phase2-denials.spec.ts typed in another date of service, and the claim record shows the printed one
    await expect(part(page, "What information is missing?")).toContainText("The date of service you entered isn't the one in the claim record");
    await expectAccessible(page);
    await shot(page, "10-explanation");
    await why.getByRole("button", { name: /Sources \d+: claim_denial\.pdf/ }).first().click();
    await page.getByRole("button", { name: "Show this page of the document" }).first().click();
    await expect(page.locator("mark").first()).toContainText("The service is not listed in the plan's benefits.");
    await expectAccessible(page);
    await shot(page, "11-source-on-its-page");
  });

  test("the same explanation in Telugu and Hindi keeps values and quotes", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await openExplanation(page, "claim_denial.pdf");
    for (const [name, title, file] of [["తెలుగు", "ఈ నోటీసు అర్థం ఏమిటి", "12-telugu"], ["हिन्दी", "इस नोटिस का मतलब", "13-hindi"]] as const) {
      await page.getByRole("button", { name, exact: true }).click();
      const whole = part(page, title);
      await expect(whole).toContainText("June 16, 2027");
      await expect(whole).toContainText("The service is not listed in the plan's benefits.");
      await expect(whole).toContainText("SYN-CLM-2026-000105");
      await expectAccessible(page);
      await shot(page, file);
    }
  });

  test("questions are answered from the notice, and limits are said plainly", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await openExplanation(page, "claim_denial.pdf");
    await inEnglish(page);
    const box = part(page, "Ask about this notice");
    const ask = async (question: string) => {
      const before = await box.getByRole("group", { name: "Answer" }).count();
      await box.getByLabel("Your question").fill(question);
      await box.getByRole("button", { name: "Ask", exact: true }).click();
      await expect(box.getByRole("group", { name: "Answer" })).toHaveCount(before + 1);
      return box.getByRole("group", { name: "Answer" }).last();
    };
    await expect(await ask("When is the appeal deadline?")).toContainText("June 16, 2027");
    await expect(await ask("What does code DN-04 mean?")).toContainText("DN-04");
    await expect(await ask("Will my appeal be approved?")).toContainText("I can't decide or predict this");
    await expectAccessible(page);
    await shot(page, "14-questions");
    await page.reload();
    await expect(part(page, "Ask about this notice").getByRole("group", { name: "Answer" })).toHaveCount(3);
  });

  test("a notice whose date differs from the record is sent to a person, who sees the explanation", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await openExplanation(page, "claim_denial.pdf");
    await inEnglish(page);
    await page.getByRole("button", { name: "Send to a support person" }).last().click();
    await page.getByLabel(/What should they know/).fill("Please check the benefit rule. (synthetic)");
    await shot(page, "15-ask-a-person");
    await page.getByRole("button", { name: "Send request" }).click();
    const sent = page.getByText(/Support case (CASE|SYN)\S+ was created/);
    await expect(sent).toBeVisible();
    const number = /case (\S+) was/i.exec(await sent.innerText())![1]!;
    await expect(page.getByText("A person was asked to review")).toBeVisible();
    await page.getByRole("button", { name: /sign out/i }).click();

    await signIn(page, ACCOUNTS.agent);
    await page.getByText(number).first().click();
    await page.getByRole("button", { name: "Assign to me" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Assign to me" }).click();
    const shown = page.locator(".denial-explanation");
    await expect(shown).toBeVisible();
    await expect(shown).toContainText("The service is not listed in the plan's benefits.");
    await expect(shown.getByRole("textbox")).toHaveCount(0);
    await expect(shown).toContainText("this case doesn't give access to those records");
    await expectAccessible(page);
    await shot(page, "16-agent-sees-explanation");
  });

  test("an unclear notice asks for a person, on a phone-sized screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, ACCOUNTS.provider);
    await page.goto("/denials");
    await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/service_denial_no_reason.pdf`);
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    await page.getByRole("tab", { name: "Explanation" }).click();
    await page.getByRole("button", { name: "Explain this notice" }).click();
    await expect(page.getByText("Needs a person's check")).toBeVisible();
    await expect(part(page, "Why was it denied?")).toContainText("We couldn't find a reason in the notice");
    await noSidewaysScroll(page);
    await expectAccessible(page);
    await shot(page, "17-explanation-phone");
  });
});
