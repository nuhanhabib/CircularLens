import type { Metadata } from "next";

import { UserTable } from "@/components/admin/UserTable";

export const metadata: Metadata = { title: "Admin" };

export default function AdminPage() {
  return (
    <section aria-labelledby="admin-heading" className="flex flex-col gap-6">
      <h1 id="admin-heading" className="text-2xl font-semibold tracking-tight">
        Users
      </h1>
      <UserTable />
    </section>
  );
}
