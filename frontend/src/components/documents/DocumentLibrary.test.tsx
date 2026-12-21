import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DocumentLibrary, POLL_INTERVAL_MS } from "@/components/documents/DocumentLibrary";
import * as docs from "@/lib/documents";
import type { DocumentRecord } from "@/lib/documents";

function doc(overrides: Partial<DocumentRecord> = {}): DocumentRecord {
  return {
    id: "d1",
    filename: "FE Circular 12.pdf",
    status: "ready",
    error_message: null,
    byte_size: 204800,
    page_count: 3,
    chunk_count: 5,
    created_at: "2026-12-01T10:00:00Z",
    processed_at: "2026-12-01T10:01:00Z",
    ...overrides,
  };
}

afterEach(() => vi.useRealTimers());

describe("DocumentLibrary", () => {
  it("shows an empty state", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([]);
    render(<DocumentLibrary />);
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
  });

  it("lists documents with status and details", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([doc()]);
    render(<DocumentLibrary />);

    expect(await screen.findByText("FE Circular 12.pdf")).toBeInTheDocument();
    expect(screen.getByText("Ready")).toBeInTheDocument();
    expect(screen.getByText(/200 KB · 3 pages/)).toBeInTheDocument();
  });

  it("shows why a document failed and offers a retry", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([
      doc({ status: "failed", error_message: "The PDF is password-protected." }),
    ]);
    const retry = vi.spyOn(docs, "retryDocument").mockResolvedValue(doc({ status: "queued" }));
    render(<DocumentLibrary />);

    expect(await screen.findByText("The PDF is password-protected.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    expect(retry).toHaveBeenCalledWith("d1");
    expect(await screen.findByText("Queued")).toBeInTheDocument();
  });

  it("asks for confirmation before deleting", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([doc()]);
    const remove = vi.spyOn(docs, "deleteDocument").mockResolvedValue(undefined);
    render(<DocumentLibrary />);

    await userEvent.click(await screen.findByRole("button", { name: "Delete FE Circular 12.pdf" }));
    expect(remove).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));

    expect(remove).toHaveBeenCalledWith("d1");
    expect(await screen.findByText("No documents yet")).toBeInTheDocument();
  });

  it("polls while documents are processing and stops when they are done", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const list = vi
      .spyOn(docs, "listDocuments")
      .mockResolvedValueOnce([doc({ status: "processing", page_count: null })])
      .mockResolvedValue([doc()]);
    render(<DocumentLibrary />);
    expect(await screen.findByText("Processing")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS));
    expect(await screen.findByText("Ready")).toBeInTheDocument();

    await act(() => vi.advanceTimersByTimeAsync(POLL_INTERVAL_MS * 3));
    expect(list).toHaveBeenCalledTimes(2);
  });

  it("shows a load error with a way to try again", async () => {
    vi.spyOn(docs, "listDocuments").mockRejectedValueOnce(new Error("down")).mockResolvedValue([]);
    render(<DocumentLibrary />);

    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByText("No documents yet")).toBeInTheDocument());
  });

  it("rejects non-PDF files before uploading", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([]);
    const upload = vi.spyOn(docs, "uploadDocument");
    render(<DocumentLibrary />);
    await screen.findByText("No documents yet");

    const input = screen.getByLabelText("Choose PDF files to upload");
    await userEvent.upload(input, new File(["x"], "notes.txt", { type: "text/plain" }), {
      applyAccept: false,
    });

    expect(await screen.findByText("Only PDF files can be uploaded.")).toBeInTheDocument();
    expect(upload).not.toHaveBeenCalled();
  });

  it("adds an uploaded document to the list", async () => {
    vi.spyOn(docs, "listDocuments").mockResolvedValue([]);
    vi.spyOn(docs, "uploadDocument").mockResolvedValue(doc({ status: "queued", page_count: null }));
    render(<DocumentLibrary />);
    await screen.findByText("No documents yet");

    await userEvent.upload(
      screen.getByLabelText("Choose PDF files to upload"),
      new File(["%PDF-1.4"], "FE Circular 12.pdf", { type: "application/pdf" }),
    );

    expect(await screen.findByText("Queued")).toBeInTheDocument();
  });
});
