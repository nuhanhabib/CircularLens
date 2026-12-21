"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { Alert } from "@/components/ui/Alert";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import { fetchCurrentUser, type User } from "@/lib/auth";

const SessionContext = createContext<User | null>(null);

export function useCurrentUser(): User {
  const user = useContext(SessionContext);
  if (!user) {
    throw new Error("useCurrentUser must be used inside SessionProvider");
  }
  return user;
}

type State =
  { status: "loading" } | { status: "ready"; user: User } | { status: "error"; message: string };

export function SessionProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetchCurrentUser()
      .then((user) => !cancelled && setState({ status: "ready", user }))
      .catch((error: unknown) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 401) {
          router.replace(`/login?next=${encodeURIComponent(pathname)}`);
          return;
        }
        const message = error instanceof ApiError ? error.message : "Could not load your account.";
        setState({ status: "error", message });
      });
    return () => {
      cancelled = true;
    };
  }, [router, pathname]);

  if (state.status === "loading") {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label="Loading your workspace" />
      </div>
    );
  }
  if (state.status === "error") {
    return (
      <div className="mx-auto mt-16 w-full max-w-md px-4">
        <Alert>{state.message}</Alert>
      </div>
    );
  }
  return <SessionContext.Provider value={state.user}>{children}</SessionContext.Provider>;
}
