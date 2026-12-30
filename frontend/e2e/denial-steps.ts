import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { expect, type Page } from "@playwright/test";

/** Steps shared by the denial specs. With E2E_SCREENSHOTS set to a folder, `shot` saves each screen there. */
export const SAMPLES = "../backend/data/samples/denials";
const SHOTS = process.env.E2E_SCREENSHOTS;
const AXE = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf-8");

export async function shot(page: Page, name: string): Promise<void> {
  if (!SHOTS) return;
  // The app scrolls inside its main area; a tall window shows the whole screen in one picture.
  const size = page.viewportSize()!;
  const height = await page.evaluate(() => Math.max(...[...document.querySelectorAll("main, main *")].map((e) => e.scrollHeight)) + 120);
  await page.setViewportSize({ width: size.width, height: Math.min(Math.max(height, size.height), 4200) });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
  await page.setViewportSize(size);
}

export async function expectAccessible(page: Page): Promise<void> {
  await page.addScriptTag({ content: AXE });
  const violations = await page.evaluate(async () => {
    // @ts-expect-error axe is injected above
    const result = await window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] });
    return result.violations.map((v: { id: string; nodes: unknown[] }) => `${v.id} (${v.nodes.length})`);
  });
  expect(violations, `axe violations on ${page.url()}`).toEqual([]);
}

export async function noSidewaysScroll(page: Page): Promise<void> {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

export async function add(page: Page, file: string): Promise<void> {
  await page.getByRole("link", { name: "Denial help" }).click();
  const another = page.getByRole("button", { name: "Add another notice" });
  if (await another.isVisible()) await another.click();
  await page.locator('input[type="file"]').setInputFiles(`${SAMPLES}/${file}`);
  await page.getByRole("button", { name: "Upload and read" }).click();
}

export const processed = (page: Page) => expect(page.getByText("We have processed your document")).toBeVisible({ timeout: 90_000 });
export const row = (page: Page, name: string) => page.getByRole("listitem", { name, exact: true });
