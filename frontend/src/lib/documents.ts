import { ApiError, apiRequest, toApiError } from "@/lib/api";

export type DocumentStatus = "queued" | "processing" | "ready" | "failed";

export type DocumentRecord = {
  id: string;
  filename: string;
  status: DocumentStatus;
  error_message: string | null;
  byte_size: number;
  page_count: number | null;
  chunk_count: number;
  created_at: string;
  processed_at: string | null;
};

/** Mirrors the API default (MAX_UPLOAD_MB). The API enforces the real limit. */
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export function isInProgress(document: DocumentRecord): boolean {
  return document.status === "queued" || document.status === "processing";
}

export function listDocuments(): Promise<DocumentRecord[]> {
  return apiRequest<DocumentRecord[]>("/documents");
}

export function deleteDocument(id: string): Promise<void> {
  return apiRequest<void>(`/documents/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function retryDocument(id: string): Promise<DocumentRecord> {
  return apiRequest<DocumentRecord>(`/documents/${encodeURIComponent(id)}/retry`, {
    method: "POST",
  });
}

/** Checks done before uploading, to save a round trip. Returns an error message or null. */
export function checkFile(file: File): string | null {
  const looksLikePdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);
  if (!looksLikePdf) return "Only PDF files can be uploaded.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > MAX_UPLOAD_BYTES) {
    return `The file is larger than ${formatBytes(MAX_UPLOAD_BYTES)}.`;
  }
  return null;
}

/**
 * Uploads with XMLHttpRequest because fetch cannot report upload progress.
 * Resolves with the created document; rejects with ApiError.
 */
export function uploadDocument(
  file: File,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
): Promise<DocumentRecord> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/documents");
    xhr.responseType = "json";
    xhr.setRequestHeader("Accept", "application/json");

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(xhr.response as DocumentRecord);
      } else {
        reject(toApiError(xhr.status, xhr.response));
      }
    };
    xhr.onerror = () =>
      reject(new ApiError(0, "The upload failed. Check your connection and try again."));
    xhr.onabort = () => reject(new ApiError(0, "Upload cancelled."));
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });

    const body = new FormData();
    body.append("file", file, file.name);
    xhr.send(body);
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${Number((bytes / (1024 * 1024)).toFixed(1))} MB`;
}
