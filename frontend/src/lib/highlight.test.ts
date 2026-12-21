import { describe, expect, it } from "vitest";

import { findQuote, splitAroundQuote } from "@/lib/highlight";
import { splitAnswer } from "@/lib/answerText";

const PAGE =
  "Authorised dealers must verify the\nadmission letter and the fee   invoice before effecting any remittance.";

describe("findQuote", () => {
  it("finds a quote across line breaks and extra spaces", () => {
    const found = findQuote(PAGE, "verify the admission letter and the fee invoice");
    expect(found).not.toBeNull();
    expect(PAGE.slice(found!.start, found!.end)).toBe(
      "verify the\nadmission letter and the fee   invoice",
    );
  });

  it("ignores case and curly quotes", () => {
    expect(findQuote("The ‘limit’ is raised.", "THE 'LIMIT' IS")).not.toBeNull();
  });

  it("works with Bangla text", () => {
    const page = "বাংলাদেশ ব্যাংক\nশিক্ষা ফি পাঠানোর নিয়ম।";
    const found = findQuote(page, "ব্যাংক শিক্ষা ফি");
    expect(page.slice(found!.start, found!.end)).toBe("ব্যাংক\nশিক্ষা ফি");
  });

  it("returns null when the quote is absent or empty", () => {
    expect(findQuote(PAGE, "not on this page")).toBeNull();
    expect(findQuote(PAGE, "   ")).toBeNull();
  });

  it("splits text around the match", () => {
    expect(splitAroundQuote("a b c d", "b c")).toEqual({ before: "a ", match: "b c", after: " d" });
  });
});

describe("splitAnswer", () => {
  it("turns known markers into citations and keeps the rest as text", () => {
    expect(splitAnswer("Limit is USD 50,000 [1]. See [3].", new Set([1]))).toEqual([
      { kind: "text", text: "Limit is USD 50,000 " },
      { kind: "citation", number: 1 },
      { kind: "text", text: ". See [3]." },
    ]);
  });

  it("handles adjacent markers", () => {
    expect(splitAnswer("Both [1][2]", new Set([1, 2]))).toEqual([
      { kind: "text", text: "Both " },
      { kind: "citation", number: 1 },
      { kind: "citation", number: 2 },
    ]);
  });
});
