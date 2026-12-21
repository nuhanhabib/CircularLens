import { describe, expect, it, vi } from "vitest";

import { ApiError, apiRequest, toApiError } from "@/lib/api";

function mockFetch(response: Response | Error) {
  const fn = vi.fn(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("apiRequest", () => {
  it("calls the same-origin API with cookies and JSON headers", async () => {
    const fetchMock = mockFetch(Response.json({ ok: true }));

    await apiRequest("/auth/login", { method: "POST", body: "{}" });

    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/auth/login");
    expect(init.credentials).toBe("same-origin");
    expect(init.headers).toMatchObject({ "Content-Type": "application/json" });
  });

  it("returns undefined for 204 responses", async () => {
    mockFetch(new Response(null, { status: 204 }));
    await expect(apiRequest("/auth/logout", { method: "POST" })).resolves.toBeUndefined();
  });

  it("turns network failures into a readable ApiError", async () => {
    mockFetch(new TypeError("Failed to fetch"));
    await expect(apiRequest("/auth/me")).rejects.toMatchObject({ status: 0 });
  });

  it("surfaces the server detail message", async () => {
    mockFetch(Response.json({ detail: "Invalid email or password." }, { status: 401 }));
    await expect(apiRequest("/auth/login")).rejects.toThrow("Invalid email or password.");
  });
});

describe("toApiError", () => {
  it("maps validation issues to fields", () => {
    const error = toApiError(422, {
      detail: [{ loc: ["body", "password"], msg: "too short", type: "string_too_short" }],
    });
    expect(error).toBeInstanceOf(ApiError);
    expect(error.fieldErrors).toEqual({ password: "too short" });
  });

  it("uses a generic message when the body is not usable", () => {
    expect(toApiError(500, "<html>").message).toBe("Something went wrong. Please try again.");
    expect(toApiError(429, null).message).toMatch(/Too many attempts/);
  });
});
