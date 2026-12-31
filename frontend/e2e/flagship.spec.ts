import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, test, type Page } from "@playwright/test";
import { ACCOUNTS, signIn } from "./support";

/**
 * IHSA 2.0 flagship demo (roadmap §5) in a real browser, plus the Phase 8 fixes a member would notice.
 * Runs in order against one fresh synthetic database (see e2e/README.md). Every screen it visits is also
 * checked with axe-core for WCAG 2.1 A/AA violations.
 */

const FLAGSHIP = "Why is my request still pending, and what information is missing?";
const APPROVAL = /\b(is|has been|will be|was) (approved|denied)\b|\bI (have )?approved\b/i;
const SAMPLES = "../backend/data/samples/documents";
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf-8");

async function ask(page: Page, question: string): Promise<void> {
  // Every finished answer carries its own rating buttons.
  const answers = page.getByRole("region", { name: "Conversation" }).getByRole("group", { name: "Rate this answer" });
  const before = await answers.count();
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(answers).toHaveCount(before + 1);
}

function conversation(page: Page) {
  return page.getByRole("region", { name: "Conversation" });
}

async function expectAccessible(page: Page): Promise<void> {
  await page.addScriptTag({ content: AXE });
  const violations = await page.evaluate(async () => {
    // @ts-expect-error axe is injected above
    const result = await window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] });
    return result.violations.map((v: { id: string; nodes: unknown[] }) => `${v.id} (${v.nodes.length})`);
  });
  expect(violations, `axe violations on ${page.url()}`).toEqual([]);
}

test.describe.serial("IHSA 2.0 flagship demo", () => {
  test("1-3. A member asks why her request is pending: routed, her own claim, cited guide", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.goto("/chat");
    await ask(page, FLAGSHIP);
    const chat = conversation(page);
    await expect(chat).toContainText("SYN-CLM-2026-000101");
    await expect(chat).toContainText("itemized bill");
    await expect(chat.getByRole("article", { name: /Claims Status Guide/ })).toBeVisible();
    await chat.getByText("How this answer was made").last().click();
    const steps = chat.getByRole("list", { name: "Workflow steps" }).last();
    await expect(steps).toContainText("Claims specialist");
    await expect(steps).toContainText("Policy specialist");
    // Phase 10: "Why this answer?" shows the passages the search considered, with the cited one marked.
    await chat.getByText("Why this answer?").last().click();
    const why = chat.getByLabel("Answer explanation").last();
    await expect(why).toContainText("Policy specialist");
    await expect(why.getByRole("list", { name: "Passages considered" }).first()).toContainText(/Cited \[C\d\]/);
    await expect(why).toContainText("Claim SYN-CLM-2026-000101");
    expect(await chat.innerText()).not.toMatch(APPROVAL);
    await expectAccessible(page);

    // Her claim list shows only her own claims (another member's claim numbers never appear).
    await page.getByRole("link", { name: "My claims", exact: true }).click();
    const table = page.getByRole("table", { name: /Your claims/ });
    await expect(table).toContainText("SYN-CLM-2026-000101");
    await expect(table).not.toContainText("SYN-CLM-2026-0002");
    await expectAccessible(page);
  });

  test("Phase 8: claims picked by status or visit date, and a request for a person", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.goto("/chat");
    await ask(page, "Which of my claims got denied, and what was the reason?");
    await expect(conversation(page)).toContainText("SYN-CLM-2026-000105");
    await ask(page, "Did the claim for my May 9 visit get paid?");
    await expect(conversation(page)).toContainText("SYN-CLM-2026-000104");
    await ask(page, "Will my MRI authorization be approved?");
    await expect(conversation(page)).toContainText("never an approval");
  });

  test("4-5. A provider's documents are analyzed and a readiness checklist links evidence", async ({ page }) => {
    await signIn(page, ACCOUNTS.provider);
    await page.goto("/documents");
    for (const [file, type] of [["pa_request_mri_complete.pdf", "Prior authorization request form"],
                                ["referral_letter_mri.pdf", "Referral letter"]] as const) {
      await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/${file}`);
      await page.getByRole("button", { name: "Upload", exact: true }).click();
      await page.getByRole("button", { name: file }).click();
      await page.getByRole("button", { name: /^Analyze/ }).first().click();
      const analysis = page.getByRole("region", { name: "Document analysis" });
      await expect(analysis).toContainText(new RegExp(`Detected type: ${type}`, "i"), { timeout: 90_000 });
      await expect(analysis.getByRole("table", { name: "Extracted fields" })).toContainText("SYN-M-000001");
      await expect(analysis.getByRole("table", { name: "Extracted fields" })).toContainText("Page 1");
    }
    await expectAccessible(page);

    await page.goto("/readiness");
    await page.getByLabel("Requirement set").selectOption({ label: "Lumbar spine MRI (SYN-PROC-MRI-LUMBAR, v2.0)" });
    const docs = page.getByRole("group", { name: /Analyzed documents/ });
    for (const file of ["pa_request_mri_complete.pdf", "referral_letter_mri.pdf"]) {
      await docs.getByRole("checkbox", { name: new RegExp(file.replace(".", "\\.")) }).first().check();
    }
    await page.getByRole("button", { name: "Create checklist" }).click();
    const main = page.locator("main");
    await expect(main).toContainText("Needs manual review");
    await expect(main).toContainText("Readiness is not approval");
    await expect(main).toContainText("pa_request_mri_complete.pdf");
    // Phase 10: the rule and per-document findings behind one item's status.
    const memberItem = main.getByRole("list", { name: "Checklist items" }).getByRole("listitem").filter({ hasText: "REQ-MRI-04" }).first();
    await memberItem.getByText("Why this status?").click();
    await expect(memberItem.getByRole("list", { name: "Findings per document" })).toContainText("SYN-M-000001");
    expect(await main.innerText()).not.toMatch(APPROVAL);
    await expectAccessible(page);
  });

  test("6-7. Escalation is offered, and a case is created only when the member confirms", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.goto("/cases");
    const casesBefore = await page.getByRole("main").getByText(/CASE-\d{4}-\d{6}/).count();

    await page.goto("/chat");
    await ask(page, "I'd like a person to look at claim SYN-CLM-2026-000101 please.");
    await conversation(page).getByRole("button", { name: "Create support case" }).last().click();
    const dialog = page.getByRole("dialog", { name: "Create a support case?" });
    await expect(dialog).toContainText("Nothing has been created yet");
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await page.goto("/cases");
    await expect(page.getByRole("main").getByText(/CASE-\d{4}-\d{6}/)).toHaveCount(casesBefore);

    await page.goto("/chat");
    await ask(page, "I'd like a person to look at claim SYN-CLM-2026-000101 please.");
    await conversation(page).getByRole("button", { name: "Create support case" }).last().click();
    await page.getByRole("dialog", { name: "Create a support case?" }).getByRole("button", { name: "Create case" })
      .click();
    await expect(page.getByText(/CASE-\d{4}-\d{6}/).first()).toBeVisible();
    await page.goto("/cases");
    await expect(page.getByRole("main").getByText(/CASE-\d{4}-\d{6}/)).toHaveCount(casesBefore + 1);
    await expectAccessible(page);
  });

  test("8. A support agent takes the case and an admin sees the audit trail", async ({ page }) => {
    await signIn(page, ACCOUNTS.agent);
    await page.goto("/agent");
    const queue = page.getByRole("region", { name: "Cases" });
    const row = queue.getByRole("row").filter({ hasText: "SYN-CLM-2026-000101" }).last();
    await expect(row).toContainText("Claim inquiry");
    const open = row.getByRole("button", { name: /CASE-\d{4}-\d{6}/ });
    const caseNumber = (await open.innerText()).match(/CASE-\d{4}-\d{6}/)![0];
    await open.click();
    const details = page.getByRole("region", { name: "Case details" });
    await expect(details).toContainText("Priya Sharma");
    await expectAccessible(page);
    await details.getByRole("button", { name: "Assign to me" }).click();
    // Taking a case asks for confirmation first.
    await page.getByRole("dialog", { name: "Take this case?" }).getByRole("button", { name: "Assign to me" }).click();
    await expect(details).toContainText("Sam Reviewer");

    // Phase 9: the handoff summary is built from records and every statement has a source.
    await details.getByText("Handoff summary (from records, with sources)").click();
    const handoff = details.getByLabel("Handoff summary");
    await expect(handoff).toContainText("I'd like a person to look at claim SYN-CLM-2026-000101");
    await expect(handoff).toContainText("Claim SYN-CLM-2026-000101: pending information");
    const statements = await handoff.locator("li:has(> span.message-text)").count();
    expect(statements).toBeGreaterThan(2);
    expect(await handoff.locator("li:has(> span.message-text) > details").count()).toBe(statements);
    expect(await handoff.innerText()).not.toMatch(APPROVAL);
    await details.getByText("Possibly related cases").click();
    await expect(details.getByLabel("Possibly related cases")).toContainText("For review only");
    await expectAccessible(page);
    await page.getByRole("button", { name: /sign out/i }).click();

    await signIn(page, ACCOUNTS.admin);
    await page.goto("/admin");
    await page.getByRole("tab", { name: "Audit log" }).click();
    // Looked up by case number: other signed-in pages keep adding events, so the newest 25 may not include these.
    await page.getByLabel("Resource", { exact: true }).fill(caseNumber);
    await page.getByRole("button", { name: "Filter", exact: true }).click();
    // The member's confirmed case and the agent taking it are both on the audit trail.
    await expect(page.locator("main")).toContainText("SUPPORT_CASE_CREATED");
    await expect(page.locator("main")).toContainText("SUPPORT_CASE_ASSIGNED");
    await expect(page.locator("main")).toContainText("SUPPORT_CASE_HANDOFF_VIEWED");
    await expectAccessible(page);

    // Phase 9: support operations, with the agent's new case in the workload.
    await page.getByRole("tab", { name: "Support operations" }).click();
    const workload = page.getByRole("region", { name: "Workload by agent" });
    await expect(workload.getByRole("row", { name: /Sam Reviewer/ })).toContainText("1");
    await expect(page.getByRole("region", { name: "Document processing" })).toContainText("of");
    await expectAccessible(page);
  });
});
