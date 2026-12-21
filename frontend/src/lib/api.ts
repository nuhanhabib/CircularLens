/**
 * Thin client for the CircularLens API. All calls go to the same origin (/api/*),
 * which Next.js forwards to the backend, so the session cookie is first-party.
 */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fieldErrors: Record<string, string> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type ValidationIssue = { loc?: unknown[]; msg?: string };

const GENERIC_MESSAGES: Record<number, string> = {
  401: "Your session has ended. Please sign in again.",
  403: "You do not have access to this.",
  404: "Not found.",
  429: "Too many attempts. Please wait a few minutes and try again.",
  503: "The service is temporarily unavailable. Please try again shortly.",
};

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Check your connection and try again.");
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw toApiError(response.status, payload);
  }
  return payload as T;
}

export function toApiError(status: number, payload: unknown): ApiError {
  const detail = (payload as { detail?: unknown } | null)?.detail;

  if (status === 422 && Array.isArray(detail)) {
    const fieldErrors: Record<string, string> = {};
    for (const issue of detail as ValidationIssue[]) {
      const field = issue.loc?.at(-1);
      if (typeof field === "string" && issue.msg && !(field in fieldErrors)) {
        fieldErrors[field] = issue.msg;
      }
    }
    return new ApiError(status, "Please correct the highlighted fields.", fieldErrors);
  }

  // Server messages are shown as plain text by React, never as HTML.
  const message =
    typeof detail === "string" && detail.length > 0 && detail.length <= 300
      ? detail
      : (GENERIC_MESSAGES[status] ?? "Something went wrong. Please try again.");
  return new ApiError(status, message);
}
