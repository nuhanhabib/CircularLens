"use client";

import { useCallback, useEffect, useState } from "react";

import { DocumentList } from "@/components/documents/DocumentList";
import { UploadPanel } from "@/components/documents/UploadPanel";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import {
  deleteDocument,
  isInProgress,
  listDocuments,
  retryDocument,
  type DocumentRecord,
} from "@/lib/documents";

/** How often to refresh while any document is still being processed. */
export const POLL_INTERVAL_MS = 3000;

type LoadState = "loading" | "ready" | "error";

function messageOf(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

export function DocumentLibrary() {
  const [documents, setDocuments] = useState<DocumentRecord[]>([]);
  const [loadState, setLoadState] = useState<LoadState>("loading");
  const [actionError, setActionError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
      setLoadState("ready");
    } catch {
      setLoadState((current) => (current === "ready" ? current : "error"));
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    listDocuments()
      .then((loaded) => {
        if (cancelled) return;
        setDocuments(loaded);
        setLoadState("ready");
      })
      .catch(() => !cancelled && setLoadState("error"));
    return () => {
      cancelled = true;
    };
  }, []);

  const hasWorkInProgress = documents.some(isInProgress);
  useEffect(() => {
    if (!hasWorkInProgress) return;
    const timer = window.setInterval(() => void refresh(), POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [hasWorkInProgress, refresh]);

  function handleUploaded(document: DocumentRecord) {
    setDocuments((current) => [document, ...current.filter((d) => d.id !== document.id)]);
  }

  async function handleDelete(id: string) {
    setActionError(null);
    try {
      await deleteDocument(id);
      setDocuments((current) => current.filter((d) => d.id !== id));
    } catch (error) {
      setActionError(messageOf(error, "The document could not be deleted."));
    }
  }

  async function handleRetry(id: string) {
    setActionError(null);
    try {
      const updated = await retryDocument(id);
      setDocuments((current) => current.map((d) => (d.id === id ? updated : d)));
    } catch (error) {
      setActionError(messageOf(error, "The document could not be queued again."));
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <UploadPanel onUploaded={handleUploaded} />
      {actionError && <Alert>{actionError}</Alert>}

      {loadState === "loading" && <Spinner label="Loading your documents" />}
      {loadState === "error" && (
        <div className="flex flex-col items-start gap-3">
          <Alert>Your documents could not be loaded.</Alert>
          <Button variant="secondary" onClick={() => void refresh()}>
            Try again
          </Button>
        </div>
      )}
      {loadState === "ready" &&
        (documents.length === 0 ? (
          <div className="rounded-lg border border-slate-200 bg-white px-6 py-10 text-center">
            <h2 className="text-base font-medium">No documents yet</h2>
            <p className="mt-1 text-sm text-slate-600">
              Upload a circular, notice or policy to start asking questions about it.
            </p>
          </div>
        ) : (
          <DocumentList documents={documents} onDelete={handleDelete} onRetry={handleRetry} />
        ))}
    </div>
  );
}
