import type { DocumentStatus } from "@/lib/documents";

const STYLES: Record<DocumentStatus, { label: string; className: string }> = {
  queued: { label: "Queued", className: "bg-slate-100 text-slate-700 ring-slate-300" },
  processing: { label: "Processing", className: "bg-amber-50 text-amber-800 ring-amber-300" },
  ready: { label: "Ready", className: "bg-emerald-50 text-emerald-800 ring-emerald-300" },
  failed: { label: "Failed", className: "bg-red-50 text-red-800 ring-red-300" },
};

export function StatusBadge({ status }: { status: DocumentStatus }) {
  const { label, className } = STYLES[status];
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${className}`}
    >
      {label}
    </span>
  );
}
