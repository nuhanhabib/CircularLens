import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthForm } from "@/components/auth/AuthForm";
import { ApiError } from "@/lib/api";
import * as auth from "@/lib/auth";

const replace = vi.fn();
let nextParam: string | null = null;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace, refresh: vi.fn() }),
  useSearchParams: () => ({ get: () => nextParam }),
}));

async function fillAndSubmit(email: string, password: string, submitLabel: string) {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Email"), email);
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: submitLabel }));
}

describe("AuthForm", () => {
  beforeEach(() => {
    replace.mockReset();
    nextParam = null;
  });

  it("shows field errors without calling the API", async () => {
    const loginSpy = vi.spyOn(auth, "login");
    render(<AuthForm mode="register" />);

    await fillAndSubmit("not-an-email", "short", "Create account");

    expect(screen.getByText("Enter a valid email address.")).toBeInTheDocument();
    expect(screen.getByText("Use at least 12 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("aria-invalid", "true");
    expect(loginSpy).not.toHaveBeenCalled();
  });

  it("signs in and returns to the requested page", async () => {
    nextParam = "/admin";
    vi.spyOn(auth, "login").mockResolvedValue({
      id: "1",
      email: "a@example.com",
      role: "user",
      created_at: "2026-01-01T00:00:00Z",
    });
    render(<AuthForm mode="login" />);

    await fillAndSubmit("a@example.com", "any password", "Sign in");

    expect(auth.login).toHaveBeenCalledWith({ email: "a@example.com", password: "any password" });
    expect(replace).toHaveBeenCalledWith("/admin");
  });

  it("renders server messages as plain text", async () => {
    const hostile = '<img src=x onerror="alert(1)">';
    vi.spyOn(auth, "login").mockRejectedValue(new ApiError(401, hostile));
    const { container } = render(<AuthForm mode="login" />);

    await fillAndSubmit("a@example.com", "any password", "Sign in");

    expect(await screen.findByRole("alert")).toHaveTextContent(hostile);
    expect(container.querySelector("img")).toBeNull();
    expect(replace).not.toHaveBeenCalled();
  });
});
