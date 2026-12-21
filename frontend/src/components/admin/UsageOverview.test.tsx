import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { UsageOverview } from "@/components/admin/UsageOverview";
import * as admin from "@/lib/admin";
import { ApiError } from "@/lib/api";

const DATA: admin.UsageOverview = {
  start: "2026-12-15",
  end: "2026-12-21",
  timezone: "Asia/Dhaka",
  daily_token_limit: 200000,
  questions: 12,
  tokens: 45678,
  cost_usd: "0.012345",
  by_user: [
    {
      user_id: "u1",
      email: "alice@example.com",
      questions: 12,
      input_tokens: 30000,
      output_tokens: 5000,
      embedding_tokens: 10678,
      tokens: 45678,
      cost_usd: "0.012345",
    },
  ],
  by_day: [{ day: "2026-12-21", questions: 12, tokens: 45678, cost_usd: "0.012345" }],
};

describe("UsageOverview", () => {
  it("shows totals, per-user and per-day usage", async () => {
    vi.spyOn(admin, "getUsageOverview").mockResolvedValue(DATA);
    render(<UsageOverview />);

    expect(await screen.findByRole("table", { name: "Usage by user" })).toBeInTheDocument();
    expect(screen.getByText("Tokens", { selector: "dt" }).nextElementSibling).toHaveTextContent(
      "45,678",
    );
    expect(screen.getByRole("table", { name: "Usage by user" })).toHaveTextContent(
      "alice@example.com",
    );
    expect(screen.getByRole("table", { name: "Usage by day" })).toHaveTextContent("2026-12-21");
    expect(screen.getAllByText("$0.0123").length).toBeGreaterThan(0);
  });

  it("changes the period", async () => {
    const load = vi.spyOn(admin, "getUsageOverview").mockResolvedValue(DATA);
    render(<UsageOverview />);
    await screen.findByRole("table", { name: "Usage by user" });

    await userEvent.click(screen.getByRole("button", { name: "30 days" }));

    expect(load).toHaveBeenLastCalledWith(30);
    expect(screen.getByRole("button", { name: "30 days" })).toHaveAttribute("aria-pressed", "true");
  });

  it("shows an error for non-admins", async () => {
    vi.spyOn(admin, "getUsageOverview").mockRejectedValue(
      new ApiError(403, "Admin access required"),
    );
    render(<UsageOverview />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Admin access required");
  });
});
