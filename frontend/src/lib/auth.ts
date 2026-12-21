import { apiRequest } from "@/lib/api";

export type UserRole = "user" | "admin";

export type User = {
  id: string;
  email: string;
  role: UserRole;
  created_at: string;
};

export type Credentials = { email: string; password: string };

export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;

export function login(credentials: Credentials): Promise<User> {
  return apiRequest<User>("/auth/login", { method: "POST", body: JSON.stringify(credentials) });
}

export function register(credentials: Credentials): Promise<User> {
  return apiRequest<User>("/auth/register", { method: "POST", body: JSON.stringify(credentials) });
}

export function logout(): Promise<void> {
  return apiRequest<void>("/auth/logout", { method: "POST" });
}

export function fetchCurrentUser(): Promise<User> {
  return apiRequest<User>("/auth/me");
}

export function listUsers(): Promise<User[]> {
  return apiRequest<User[]>("/admin/users");
}

/** Only same-site relative paths are accepted, so a crafted ?next= cannot redirect off-site. */
export function safeRedirectPath(next: string | null | undefined, fallback = "/documents"): string {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return fallback;
  }
  return next;
}

export type FieldErrors = Partial<Record<keyof Credentials, string>>;

export function validateCredentials(values: Credentials, mode: "login" | "register"): FieldErrors {
  const errors: FieldErrors = {};
  const email = values.email.trim();
  if (!email) {
    errors.email = "Enter your email address.";
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    errors.email = "Enter a valid email address.";
  }

  if (!values.password) {
    errors.password = "Enter your password.";
  } else if (mode === "register" && values.password.length < PASSWORD_MIN_LENGTH) {
    errors.password = `Use at least ${PASSWORD_MIN_LENGTH} characters.`;
  } else if (values.password.length > PASSWORD_MAX_LENGTH) {
    errors.password = `Use at most ${PASSWORD_MAX_LENGTH} characters.`;
  }
  return errors;
}
