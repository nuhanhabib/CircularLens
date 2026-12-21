import { apiRequest } from "@/lib/api";

export type UserUsage = {
  user_id: string;
  email: string;
  questions: number;
  input_tokens: number;
  output_tokens: number;
  embedding_tokens: number;
  tokens: number;
  cost_usd: string;
};

export type DayUsage = { day: string; questions: number; tokens: number; cost_usd: string };

export type UsageOverview = {
  start: string;
  end: string;
  timezone: string;
  daily_token_limit: number;
  questions: number;
  tokens: number;
  cost_usd: string;
  by_user: UserUsage[];
  by_day: DayUsage[];
};

export function getUsageOverview(days: number): Promise<UsageOverview> {
  return apiRequest<UsageOverview>(`/admin/usage?days=${encodeURIComponent(String(days))}`);
}

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

export function formatUsd(value: string): string {
  return usd.format(Number(value));
}
