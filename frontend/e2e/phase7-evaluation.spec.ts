import { expect, test, type Page } from "@playwright/test";
import { expectAccessible, processed, shot } from "./denial-steps";
import { ACCOUNTS, password, signIn } from "./support";

/**
 * Denial Explanation Assistant, Phase 7: what the earlier specs left open. Two plan documents that both apply, a file
 * that is dropped, the keyboard alone, someone else's token on every address of a notice, and the audit history.
 */
const API = process.env.E2E_API_BASE_URL ?? "http://127.0.0.1:8720/api/v1";

/** A one-page PDF with plain text lines, so the scenario needs no extra sample file. */
function pdf(lines: string[]): Buffer {
  const text = lines.map((l) => `(${l.replace(/[\\()]/g, "\\$&")}) Tj T*`).join("\n");
  const stream = `BT /F1 11 Tf 16 TL 50 740 Td\n${text}\nET`;
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
  ];
  let out = "%PDF-1.4\n";
  const at = objects.map((o, i) => { const start = out.length; out += `${i + 1} 0 obj\n${o}\nendobj\n`; return start; });
  const xref = out.length;
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${at.map((n) => `${String(n).padStart(10, "0")} 00000 n \n`).join("")}`;
  return Buffer.from(`${out}trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`, "latin1");
}
const THERAPY = pdf([
  "SYNTHETIC SAMPLE - fictional data", "Notice of Claim Denial", "Notice date: 2026-12-15", "Member number: SYN-M-000001",
  "Plan code: SYN-PLAN-GOLD-01", "Claim number: SYN-CLM-2026-990077", "Date of service: 2026-11-10",
  "Requested service: Physical therapy", "Decision: Denied", "Reason for denial: The coverage criteria were not met.",
]);
async function drop(page: Page, name: string, data: Buffer): Promise<void> {
  const files = await page.evaluateHandle(([file, content]) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([Uint8Array.from(atob(content), (c) => c.charCodeAt(0))], file, { type: "application/pdf" }));
    return transfer;
  }, [name, data.toString("base64")]);
  await page.locator(".dropzone").dispatchEvent("dragover", { dataTransfer: files });
  await expect(page.locator(".dropzone")).toHaveClass(/dragging/);
  await page.locator(".dropzone").dispatchEvent("drop", { dataTransfer: files });
}
let notice = ""; // the notice's id
let number = ""; // the case's number

test.describe.serial("What the earlier scenarios left open", () => {
  test.use({ actionTimeout: 20_000 });

  test("two versions of a plan document that both apply are shown, and no side is chosen", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.getByRole("link", { name: "Denial help" }).click();
    const another = page.getByRole("button", { name: "Add another notice" });
    if (await another.isVisible()) await another.click();
    await drop(page, "therapy_denial.pdf", THERAPY);
    await page.getByRole("button", { name: "Upload and read" }).click();
    await processed(page);
    notice = new URL(page.url()).searchParams.get("notice")!;
    await page.getByRole("tab", { name: "Explanation" }).click();
    await page.getByRole("button", { name: "Explain this notice" }).click();
    const text = page.locator(".denial-explanation");
    await expect(text).toContainText("Two versions of the same plan document both cover this date.");
    await expect(text).toContainText("The coverage criteria were not met.");
    await expect(text).not.toContainText(/will be (approved|paid|covered)/i);
    await expectAccessible(page);
    await shot(page, "39-conflicting-policies");
    await page.getByRole("button", { name: "Request Human Support" }).last().click();
    await page.getByRole("dialog").getByRole("button", { name: "Send request" }).click();
    await expect(page.getByText(/Support case \S+ was created/)).toBeVisible();
    number = (await page.locator("main").innerText()).match(/CASE-\d{4}-\d{6,}/)![0];
  });

  test("the explanation can be read and questioned with the keyboard alone", async ({ page }) => {
    await signIn(page, ACCOUNTS.member);
    await page.goto(`/denials?notice=${notice}`);
    const tab = page.getByRole("tab", { name: "Explanation" });
    await expect(tab).toBeVisible();
    const reach = async (what: ReturnType<Page["getByRole"]>) => {
      for (let i = 0; i < 80; i += 1) {
        if (await what.evaluate((e) => e === document.activeElement)) return;
        await page.keyboard.press("Tab");
      }
      throw new Error("not reachable with Tab");
    };
    await reach(page.getByRole("tab", { selected: true }));
    if ((await tab.getAttribute("aria-selected")) !== "true") await page.keyboard.press("ArrowRight");
    await expect(tab).toHaveAttribute("aria-selected", "true");
    const box = page.getByRole("region", { name: "Ask about this notice" });
    await expect(box).toBeVisible();
    await reach(box.getByLabel("Your question"));
    await page.keyboard.type("Why was it denied?");
    await reach(box.getByRole("button", { name: "Ask", exact: true }));
    await page.keyboard.press("Enter");
    await expect(box.getByRole("group", { name: "Answer" }).last()).toContainText("The coverage criteria were not met.");
  });

  test("another member's own valid sign-in opens nothing of this notice", async ({ request }) => {
    const login = await request.post(`${API}/auth/login`, { data: { email: "lee.member@example.test", password: password() } });
    expect(login.ok()).toBe(true);
    const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
    const url = `${API}/denials/${notice}`;
    const question = { message: "Why was it denied?", client_message_id: crypto.randomUUID() };
    const answers = await Promise.all([
      ...["", "/evidence", "/classification", "/explanation", "/explanation/questions", "/review"].map((p) => request.get(url + p, { headers })),
      request.post(`${url}/explanation`, { headers, data: {} }), request.post(`${url}/explanation/questions`, { headers, data: question }),
      request.post(`${url}/support-case`, { headers, data: {} }), request.delete(url, { headers }),
    ]);
    expect(answers.map((a) => a.status())).toEqual(answers.map(() => 404));
    for (const a of answers) expect(await a.text()).not.toContain("criteria");
    expect((await request.get(url)).status()).toBe(401);
  });

  test("the audit history shows who did what, and none of the content", async ({ page }) => {
    await signIn(page, ACCOUNTS.admin);
    await page.goto("/admin");
    await page.getByRole("tab", { name: "Audit log" }).click();
    const table = page.getByRole("table", { name: "Audit events" });
    const find = async (ref: string) => {
      await page.getByLabel("Resource").fill(ref);
      await page.getByRole("button", { name: "Filter" }).click();
      await expect(table.getByRole("row").nth(1)).toContainText(ref);
    };
    await find(notice);
    for (const action of ["DENIAL_CREATED", "DENIAL_EVIDENCE_PREPARED", "DENIAL_EXPLAINED"]) await expect(table).toContainText(action);
    await expect(table).not.toContainText("criteria");
    await expect(table).not.toContainText("990077");
    await expectAccessible(page);
    await shot(page, "40-audit-history");
    await find(number);
    await expect(table).toContainText("SUPPORT_CASE_CREATED");
  });
});
