import { afterEach, describe, expect, it, vi } from "vitest";

import { checkFile, formatBytes, MAX_UPLOAD_BYTES, uploadDocument } from "@/lib/documents";

function pdf(size: number, name = "circular.pdf", type = "application/pdf"): File {
  const file = new File(["x"], name, { type });
  Object.defineProperty(file, "size", { value: size });
  return file;
}

describe("checkFile", () => {
  it("accepts a PDF within the limit", () => {
    expect(checkFile(pdf(1000))).toBeNull();
  });

  it("rejects other types, empty files and oversized files", () => {
    expect(checkFile(pdf(10, "notes.docx", "application/msword"))).toMatch(/Only PDF/);
    expect(checkFile(pdf(0))).toMatch(/empty/);
    expect(checkFile(pdf(MAX_UPLOAD_BYTES + 1))).toMatch(/larger than 10 MB/);
  });
});

describe("formatBytes", () => {
  it.each([
    [512, "512 B"],
    [2048, "2 KB"],
    [5 * 1024 * 1024, "5 MB"],
    [2.5 * 1024 * 1024, "2.5 MB"],
  ])("formats %d as %s", (bytes, text) => expect(formatBytes(bytes)).toBe(text));
});

class FakeXhr {
  static last: FakeXhr;
  status = 0;
  response: unknown = null;
  responseType = "";
  upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  onabort: (() => void) | null = null;
  method = "";
  url = "";
  body: unknown;
  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader() {}
  send(body: unknown) {
    this.body = body;
  }
  abort() {
    this.onabort?.();
  }
}

describe("uploadDocument", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("posts the file as multipart and reports progress", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    const progress = vi.fn();
    const promise = uploadDocument(pdf(100), progress);
    const xhr = FakeXhr.last;

    xhr.upload.onprogress?.({ lengthComputable: true, loaded: 50, total: 100 } as ProgressEvent);
    xhr.status = 202;
    xhr.response = { id: "d1", status: "queued" };
    xhr.onload?.();

    await expect(promise).resolves.toMatchObject({ id: "d1" });
    expect(xhr.method).toBe("POST");
    expect(xhr.url).toBe("/api/documents");
    expect((xhr.body as FormData).get("file")).toBeInstanceOf(File);
    expect(progress).toHaveBeenCalledWith(0.5);
  });

  it("turns server errors into readable messages", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    const promise = uploadDocument(pdf(100), () => {});
    FakeXhr.last.status = 415;
    FakeXhr.last.response = { detail: "Only PDF files can be uploaded." };
    FakeXhr.last.onload?.();

    await expect(promise).rejects.toThrow("Only PDF files can be uploaded.");
  });
});
