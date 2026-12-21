import type { Metadata } from "next";

export const metadata: Metadata = { title: "Documents" };

export default function DocumentsPage() {
  return (
    <section aria-labelledby="documents-heading" className="flex flex-col gap-6">
      <div>
        <h1 id="documents-heading" className="text-2xl font-semibold tracking-tight">
          Documents
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Circulars, notices and policies you upload are private to your account.
        </p>
      </div>
      <div className="rounded-lg border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
        <h2 className="text-base font-medium">No documents yet</h2>
        <p className="mt-1 text-sm text-slate-600">PDF upload will be available here.</p>
      </div>
    </section>
  );
}
