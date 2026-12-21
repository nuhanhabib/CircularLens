"use client";

import { useState } from "react";

import { StatusBadge } from "@/components/documents/StatusBadge";
import { Button } from "@/components/ui/Button";
import { formatBytes, type DocumentRecord } from "@/lib/documents";

const dateFormat = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });

type Props = {
  documents: DocumentRecord[];
  onDelete: (id: string) => Promise<void>;
  onRetry: (id: string) => Promise<void>;
};

export function DocumentList({ documents, onDelete, onRetry }: Props) {
  return (
    <ul
      aria-label="Your documents"
      className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white"
    >
      {documents.map((document) => (
        <DocumentRow key={document.id} document={document} onDelete={onDelete} onRetry={onRetry} />
      ))}
    </ul>
  );
}

function describe(document: DocumentRecord): string {
  const parts = [formatBytes(document.byte_size)];
  if (document.page_count !== null) {
    parts.push(`${document.page_count} ${document.page_count === 1 ? "page" : "pages"}`);
  }
  parts.push(`Uploaded ${dateFormat.format(new Date(document.created_at))}`);
  return parts.join(" · ");
}

function DocumentRow({
  document,
  onDelete,
  onRetry,
}: {
  document: DocumentRecord;
  onDelete: (id: string) => Promise<void>;
  onRetry: (id: string) => Promise<void>;
}) {
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState<"delete" | "retry" | null>(null);

  async function run(action: "delete" | "retry") {
    setBusy(action);
    try {
      await (action === "delete" ? onDelete(document.id) : onRetry(document.id));
    } finally {
      setBusy(null);
      setConfirming(false);
    }
  }

  return (
    <li className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0">
        <div className="flex items-center gap-3">
          <p className="truncate font-medium text-slate-900" title={document.filename}>
            {document.filename}
          </p>
          <StatusBadge status={document.status} />
        </div>
        <p className="mt-1 text-xs text-slate-500">{describe(document)}</p>
        {document.status === "failed" && document.error_message && (
          <p className="mt-1 text-sm text-red-700">{document.error_message}</p>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        {confirming ? (
          <>
            <span className="text-sm text-slate-700">Delete this document?</span>
            <Button
              variant="secondary"
              className="border-red-300 text-red-700 hover:bg-red-50"
              loading={busy === "delete"}
              onClick={() => void run("delete")}
            >
              Delete
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            {document.status === "failed" && (
              <Button
                variant="secondary"
                loading={busy === "retry"}
                onClick={() => void run("retry")}
              >
                Retry
              </Button>
            )}
            <Button
              variant="ghost"
              onClick={() => setConfirming(true)}
              aria-label={`Delete ${document.filename}`}
            >
              Delete
            </Button>
          </>
        )}
      </div>
    </li>
  );
}
