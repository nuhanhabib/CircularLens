"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { useCurrentUser } from "@/components/layout/SessionProvider";
import { Button } from "@/components/ui/Button";
import { logout } from "@/lib/auth";

export function AppHeader() {
  const user = useCurrentUser();
  const router = useRouter();
  const pathname = usePathname();
  const [signingOut, setSigningOut] = useState(false);

  const links = [
    { href: "/chat", label: "Ask" },
    { href: "/documents", label: "Documents" },
    ...(user.role === "admin" ? [{ href: "/admin", label: "Admin" }] : []),
  ];

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      router.replace("/login");
      router.refresh();
    }
  }

  return (
    <header className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex h-14 w-full max-w-6xl items-center gap-6 px-4">
        <Link href="/chat" className="text-base font-semibold tracking-tight text-brand-800">
          CircularLens
        </Link>
        <nav aria-label="Main" className="flex gap-1">
          {links.map((link) => {
            const active = pathname === link.href || pathname.startsWith(`${link.href}/`);
            return (
              <Link
                key={link.href}
                href={link.href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                  active ? "bg-brand-50 text-brand-800" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {link.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto flex items-center gap-3">
          <span
            className="hidden max-w-56 truncate text-sm text-slate-600 sm:inline"
            title={user.email}
          >
            {user.email}
          </span>
          <Button variant="secondary" onClick={handleSignOut} loading={signingOut}>
            Sign out
          </Button>
        </div>
      </div>
    </header>
  );
}
