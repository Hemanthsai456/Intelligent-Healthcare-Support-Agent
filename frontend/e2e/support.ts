import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, type Page } from "@playwright/test";

/** The synthetic accounts' shared demo password: E2E_PASSWORD, else SEED_USER_PASSWORD from backend/.env.
 * It is a seed value for the local synthetic database, never a real credential, and is never logged. */
export function password(): string {
  if (process.env.E2E_PASSWORD) return process.env.E2E_PASSWORD;
  const file = readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "../../backend/.env"), "utf-8");
  const line = file.split(/\r?\n/).find((l) => l.startsWith("SEED_USER_PASSWORD="));
  if (!line) throw new Error("Set E2E_PASSWORD or SEED_USER_PASSWORD in backend/.env");
  return line.slice("SEED_USER_PASSWORD=".length).trim().replace(/^["']|["']$/g, "");
}

export const ACCOUNTS = {
  member: "priya.member@example.test",
  provider: "jordan.provider@example.test",
  agent: "sam.agent@example.test",
  processor: "morgan.processor@example.test",
  appealReviewer: "riley.processor@example.test",
  admin: "alex.admin@example.test",
} as const;

export async function signIn(page: Page, email: string): Promise<void> {
  await page.goto("/");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password());
  await page.getByRole("button", { name: /^sign in$/i }).click();
  await expect(page.getByRole("button", { name: /sign out/i })).toBeVisible();
}
