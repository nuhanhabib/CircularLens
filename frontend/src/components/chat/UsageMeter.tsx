import type { Usage } from "@/lib/chat";

const numberFormat = new Intl.NumberFormat("en-US");

export function UsageMeter({ usage }: { usage: Usage | null }) {
  if (!usage) return null;
  const fraction = Math.min(1, usage.tokens_used / usage.token_limit);
  const percent = Math.round(fraction * 100);
  return (
    <div className="flex items-center gap-2 text-xs text-slate-600">
      <span>
        Today: {numberFormat.format(usage.tokens_used)} of {numberFormat.format(usage.token_limit)}{" "}
        tokens
      </span>
      <div
        role="meter"
        aria-label="Daily usage"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-1.5 w-24 overflow-hidden rounded-full bg-slate-200"
      >
        <div
          className={`h-full ${fraction >= 0.9 ? "bg-red-600" : "bg-brand-600"}`}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
