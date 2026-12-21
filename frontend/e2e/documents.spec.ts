import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

const SAMPLE = path.join(__dirname, "fixtures", "sample-circular.pdf");

async function signUp(page: Page) {
  const email = `e2e-docs-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("a long enough passphrase");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page).toHaveURL(/\/documents$/);
}

test("upload a PDF and see it become ready", async ({ page }) => {
  await signUp(page);

  await page.getByLabel("Choose PDF files to upload").setInputFiles(SAMPLE);

  const row = page.getByRole("list", { name: "Your documents" }).getByRole("listitem");
  await expect(row).toContainText("sample-circular.pdf");
  // Processing runs in the background worker; the page polls until it finishes.
  await expect(row).toContainText("Ready", { timeout: 30_000 });
  await expect(row).toContainText("3 pages");
});

test("non-PDF files are refused", async ({ page }) => {
  await signUp(page);

  await page.getByLabel("Choose PDF files to upload").setInputFiles({
    name: "malware.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("MZ this is not a pdf"),
  });

  await expect(page.getByRole("list", { name: "Uploads in progress" })).toContainText(
    "Only PDF files can be uploaded.",
  );
});

test("delete a document after confirming", async ({ page }) => {
  await signUp(page);
  await page.getByLabel("Choose PDF files to upload").setInputFiles(SAMPLE);
  const list = page.getByRole("list", { name: "Your documents" });
  await expect(list).toContainText("sample-circular.pdf");

  await page.getByRole("button", { name: "Delete sample-circular.pdf" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();

  await expect(page.getByText("No documents yet")).toBeVisible();
});
