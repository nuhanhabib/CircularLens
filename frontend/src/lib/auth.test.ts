import { describe, expect, it } from "vitest";

import { safeRedirectPath, validateCredentials } from "@/lib/auth";

describe("safeRedirectPath", () => {
  it.each([
    ["/documents/42", "/documents/42"],
    ["/admin?tab=users", "/admin?tab=users"],
  ])("keeps same-site path %s", (input, expected) => {
    expect(safeRedirectPath(input)).toBe(expected);
  });

  it.each([
    null,
    "",
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "javascript:alert(1)",
  ])("falls back for unsafe value %s", (input) => {
    expect(safeRedirectPath(input)).toBe("/documents");
  });
});

describe("validateCredentials", () => {
  it("accepts a valid registration", () => {
    expect(
      validateCredentials({ email: "a@example.com", password: "long enough pass" }, "register"),
    ).toEqual({});
  });

  it("requires a valid email", () => {
    expect(validateCredentials({ email: "nope", password: "x" }, "login").email).toBeDefined();
  });

  it("enforces minimum length only when registering", () => {
    const short = { email: "a@example.com", password: "short" };
    expect(validateCredentials(short, "register").password).toMatch(/at least 12/);
    expect(validateCredentials(short, "login")).toEqual({});
  });
});
