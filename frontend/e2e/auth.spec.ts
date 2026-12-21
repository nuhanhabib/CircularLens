import { expect, test, type Page } from "@playwright/test";

const PASSWORD = "a long enough passphrase";

function uniqueEmail(): string {
  return `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;
}

async function submitCredentials(page: Page, email: string, button: string) {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: button }).click();
}

test("register, sign out and sign back in", async ({ page }) => {
  const email = uniqueEmail();

  await page.goto("/register");
  await submitCredentials(page, email, "Create account");
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole("heading", { name: "Ask about your documents" })).toBeVisible();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);

  await page.goto("/documents");
  await expect(page).toHaveURL(/\/login\?next=%2Fdocuments$/);
  await submitCredentials(page, email, "Sign in");
  await expect(page).toHaveURL(/\/documents$/);
});

test("wrong password shows a generic error", async ({ page }) => {
  await page.goto("/login");
  await submitCredentials(page, uniqueEmail(), "Sign in");
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Invalid email or password.");
});

test("regular users cannot use the admin area", async ({ page }) => {
  await page.goto("/register");
  await submitCredentials(page, uniqueEmail(), "Create account");
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);

  await page.goto("/admin");
  // Both admin sections (usage and users) are refused by the API.
  const alerts = page.getByRole("main").getByRole("alert");
  await expect(alerts).toHaveCount(2);
  await expect(alerts.first()).toHaveText("Admin access required");
  await expect(page.getByText("alice@example.com")).toHaveCount(0);
});

test("pages are served with a nonce-based CSP", async ({ page }) => {
  const response = await page.goto("/login");
  const csp = response?.headers()["content-security-policy"] ?? "";
  expect(csp).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(response?.headers()["x-frame-options"]).toBe("DENY");
});
