"use client";

import { useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/Button";
import { ApiError } from "@/lib/api";
import {
  checkFile,
  formatBytes,
  MAX_UPLOAD_BYTES,
  uploadDocument,
  type DocumentRecord,
} from "@/lib/documents";

type Upload = {
  key: string;
  name: string;
  size: number;
  progress: number;
  error: string | null;
};

export function UploadPanel({ onUploaded }: { onUploaded: (document: DocumentRecord) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [dragging, setDragging] = useState(false);

  function update(key: string, patch: Partial<Upload>) {
    setUploads((current) => current.map((u) => (u.key === key ? { ...u, ...patch } : u)));
  }

  async function start(file: File) {
    const key = `${file.name}-${file.size}-${crypto.randomUUID()}`;
    const problem = checkFile(file);
    setUploads((current) => [
      ...current,
      { key, name: file.name, size: file.size, progress: 0, error: problem },
    ]);
    if (problem) return;

    try {
      const document = await uploadDocument(file, (progress) => update(key, { progress }));
      setUploads((current) => current.filter((u) => u.key !== key));
      onUploaded(document);
    } catch (error) {
      const message = error instanceof ApiError ? error.message : "The upload failed.";
      update(key, { error: message });
    }
  }

  function startAll(files: FileList | null) {
    Array.from(files ?? []).forEach((file) => void start(file));
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    startAll(event.dataTransfer.files);
  }

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-center gap-3 rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors ${
          dragging ? "border-brand-600 bg-brand-50" : "border-slate-300 bg-white"
        }`}
      >
        <p className="text-sm text-slate-700">
          Drag PDF files here, or choose them from your computer.
        </p>
        <Button variant="secondary" onClick={() => inputRef.current?.click()}>
          Choose PDF files
        </Button>
        <p className="text-xs text-slate-500">
          PDF only, up to {formatBytes(MAX_UPLOAD_BYTES)} each. Scanned documents need a text layer.
        </p>
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          className="sr-only"
          aria-label="Choose PDF files to upload"
          onChange={(event) => {
            startAll(event.target.files);
            event.target.value = "";
          }}
        />
      </div>

      {uploads.length > 0 && (
        <ul aria-label="Uploads in progress" className="flex flex-col gap-2">
          {uploads.map((upload) => (
            <li
              key={upload.key}
              className="rounded-md border border-slate-200 bg-white px-4 py-3 text-sm"
            >
              <div className="flex items-center justify-between gap-4">
                <span className="truncate font-medium" title={upload.name}>
                  {upload.name}
                </span>
                {upload.error ? (
                  <button
                    type="button"
                    className="shrink-0 text-xs font-medium text-slate-600 hover:underline"
                    onClick={() =>
                      setUploads((current) => current.filter((u) => u.key !== upload.key))
                    }
                  >
                    Dismiss
                  </button>
                ) : (
                  <span className="shrink-0 text-xs text-slate-500">
                    {Math.round(upload.progress * 100)}%
                  </span>
                )}
              </div>
              {upload.error ? (
                <p role="alert" className="mt-1 text-xs text-red-700">
                  {upload.error}
                </p>
              ) : (
                <div
                  role="progressbar"
                  aria-label={`Uploading ${upload.name}`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(upload.progress * 100)}
                  className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-100"
                >
                  <div
                    className="h-full rounded-full bg-brand-600 transition-[width]"
                    style={{ width: `${Math.round(upload.progress * 100)}%` }}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
