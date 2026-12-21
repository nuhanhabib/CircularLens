import path from "node:path";

import { expect, test } from "@playwright/test";

const SAMPLE = path.join(__dirname, "fixtures", "sample-circular.pdf");

// With LLM_PROVIDER=fake the answer is extractive and deterministic, so this checks
// the whole path: retrieval, validation, citations and the page viewer.
test("ask a question, open the citation and see the passage on its page", async ({ page }) => {
  const email = `e2e-chat-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill("a long enough passphrase");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/chat$/);

  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByLabel("Choose PDF files to upload").setInputFiles(SAMPLE);
  await expect(page.getByRole("list", { name: "Your documents" })).toContainText("Ready", {
    timeout: 30_000,
  });

  await page.getByRole("link", { name: "Ask" }).click();
  const box = page.getByLabel("Ask a question about your documents");
  await box.fill("What is the limit for remittance of education fees abroad?");
  await box.press("Enter");

  const source = page.getByRole("button", { name: /^Source 1: sample-circular\.pdf, page 1$/ });
  await expect(source).toBeVisible();
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);

  await source.click();
  const viewer = page.getByRole("complementary");
  await expect(viewer).toContainText("Page 1 of 3");
  await expect(viewer.locator("mark")).toContainText("USD 50,000");

  await viewer.getByRole("button", { name: "Close page viewer" }).click();
  await box.fill("What is the capital of France?");
  await box.press("Enter");
  await expect(page.getByText("Not found in your documents.")).toBeVisible();

  // The conversation is stored: it survives a reload.
  await page.reload();
  await expect(page.getByText("What is the capital of France?").first()).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Conversations" })).toContainText(
    "What is the limit for remittance",
  );
});
