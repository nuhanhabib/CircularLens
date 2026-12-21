import type { Metadata } from "next";

import { UsageOverview } from "@/components/admin/UsageOverview";
import { UserTable } from "@/components/admin/UserTable";

export const metadata: Metadata = { title: "Admin" };

export default function AdminPage() {
  return (
    <div className="flex flex-col gap-10">
      <section aria-labelledby="usage-heading" className="flex flex-col gap-4">
        <h1 id="usage-heading" className="text-2xl font-semibold tracking-tight">
          Usage
        </h1>
        <UsageOverview />
      </section>
      <section aria-labelledby="users-heading" className="flex flex-col gap-4">
        <h2 id="users-heading" className="text-xl font-semibold tracking-tight">
          Users
        </h2>
        <UserTable />
      </section>
    </div>
  );
}
