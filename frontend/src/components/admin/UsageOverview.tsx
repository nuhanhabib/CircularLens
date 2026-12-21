"use client";

import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import { formatUsd, getUsageOverview, type UsageOverview as Overview } from "@/lib/admin";

const PERIODS = [7, 30, 90];
const numberFormat = new Intl.NumberFormat("en-US");

type State =
  | { status: "loading" }
  | { status: "ready"; data: Overview }
  | { status: "error"; message: string };

export function UsageOverview() {
  const [days, setDays] = useState(7);
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    getUsageOverview(days)
      .then((data) => !cancelled && setState({ status: "ready", data }))
      .catch(
        (error: unknown) =>
          !cancelled &&
          setState({
            status: "error",
            message: error instanceof ApiError ? error.message : "Usage could not be loaded.",
          }),
      );
    return () => {
      cancelled = true;
    };
  }, [days]);

  function choose(period: number) {
    if (period === days) return;
    setState({ status: "loading" });
    setDays(period);
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">
          Model usage and estimated cost. Admins see totals only, never documents or questions.
        </p>
        <div role="group" aria-label="Period" className="flex rounded-md border border-slate-300">
          {PERIODS.map((period) => (
            <button
              key={period}
              type="button"
              aria-pressed={period === days}
              onClick={() => choose(period)}
              className={`px-3 py-1.5 text-sm first:rounded-l-md last:rounded-r-md ${
                period === days
                  ? "bg-brand-700 text-white"
                  : "bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {period} days
            </button>
          ))}
        </div>
      </div>

      {state.status === "loading" && <Spinner label="Loading usage" />}
      {state.status === "error" && <Alert>{state.message}</Alert>}
      {state.status === "ready" && <UsageTables data={state.data} />}
    </div>
  );
}

function UsageTables({ data }: { data: Overview }) {
  return (
    <>
      <dl className="grid gap-3 sm:grid-cols-3">
        <Stat label="Questions" value={numberFormat.format(data.questions)} />
        <Stat label="Tokens" value={numberFormat.format(data.tokens)} />
        <Stat label="Estimated cost" value={formatUsd(data.cost_usd)} />
      </dl>
      <p className="text-xs text-slate-500">
        {data.start} to {data.end} ({data.timezone}). Daily limit per user:{" "}
        {numberFormat.format(data.daily_token_limit)} tokens.
      </p>

      <Table
        caption="Usage by user"
        headers={["User", "Questions", "Answer tokens", "Embedding tokens", "Cost"]}
        rows={data.by_user.map((u) => [
          u.email,
          numberFormat.format(u.questions),
          numberFormat.format(u.input_tokens + u.output_tokens),
          numberFormat.format(u.embedding_tokens),
          formatUsd(u.cost_usd),
        ])}
        empty="No usage in this period."
      />
      <Table
        caption="Usage by day"
        headers={["Day", "Questions", "Tokens", "Cost"]}
        rows={data.by_day.map((d) => [
          d.day,
          numberFormat.format(d.questions),
          numberFormat.format(d.tokens),
          formatUsd(d.cost_usd),
        ])}
        empty="No usage in this period."
      />
    </>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
      <dt className="text-xs text-slate-500">{label}</dt>
      <dd className="mt-1 text-lg font-semibold text-slate-900">{value}</dd>
    </div>
  );
}

function Table({
  caption,
  headers,
  rows,
  empty,
}: {
  caption: string;
  headers: string[];
  rows: string[][];
  empty: string;
}) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <caption className="px-4 pt-3 text-left text-sm font-medium text-slate-800">
          {caption}
        </caption>
        <thead className="border-b border-slate-200 text-slate-600">
          <tr>
            {headers.map((header, index) => (
              <th
                key={header}
                scope="col"
                className={`px-4 py-2 font-medium ${index > 0 ? "text-right" : ""}`}
              >
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.length === 0 ? (
            <tr>
              <td colSpan={headers.length} className="px-4 py-3 text-slate-500">
                {empty}
              </td>
            </tr>
          ) : (
            rows.map((row) => (
              <tr key={row[0]}>
                {row.map((cell, index) => (
                  <td
                    key={index}
                    className={`px-4 py-2 ${index > 0 ? "text-right tabular-nums" : "truncate"}`}
                  >
                    {cell}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}
