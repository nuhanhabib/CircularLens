"use client";

import { useEffect, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import { listUsers, type User } from "@/lib/auth";

type State =
  { status: "loading" } | { status: "ready"; users: User[] } | { status: "error"; message: string };

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium" });

export function UserTable() {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    listUsers()
      .then((users) => setState({ status: "ready", users }))
      .catch((error: unknown) =>
        setState({
          status: "error",
          message: error instanceof ApiError ? error.message : "Could not load users.",
        }),
      );
  }, []);

  if (state.status === "loading") return <Spinner label="Loading users" />;
  if (state.status === "error") return <Alert>{state.message}</Alert>;

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">Registered users</caption>
        <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
          <tr>
            <th scope="col" className="px-4 py-2 font-medium">
              Email
            </th>
            <th scope="col" className="px-4 py-2 font-medium">
              Role
            </th>
            <th scope="col" className="px-4 py-2 font-medium">
              Joined
            </th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {state.users.map((user) => (
            <tr key={user.id}>
              <td className="px-4 py-2">{user.email}</td>
              <td className="px-4 py-2 capitalize">{user.role}</td>
              <td className="px-4 py-2 text-slate-600">
                {dateFormat.format(new Date(user.created_at))}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
