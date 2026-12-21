const QUOTE_MARKS: Record<string, string> = {
  "\u2018": "'",
  "\u2019": "'",
  "\u201c": '"',
  "\u201d": '"',
  "\u2013": "-",
  "\u2014": "-",
};

const WHITESPACE = /\s/;

function normalizeChar(char: string): string {
  return (QUOTE_MARKS[char] ?? char).toLocaleLowerCase();
}

function normalizeQuote(quote: string): string {
  return Array.from(quote.normalize("NFC"))
    .filter((char) => !WHITESPACE.test(char))
    .map(normalizeChar)
    .join("");
}

/**
 * Finds a quote in page text, ignoring differences in whitespace, letter case and
 * curly quotes (the same tolerance the server uses when checking citations).
 * Returns UTF-16 offsets into the NFC-normalized page text, or null.
 */
export function findQuote(pageText: string, quote: string): { start: number; end: number } | null {
  const target = normalizeQuote(quote);
  if (!target) return null;

  // Build the comparable string, remembering for each of its positions which
  // character of the page it came from.
  let comparable = "";
  const origin: { start: number; end: number }[] = [];
  let offset = 0;
  for (const char of pageText.normalize("NFC")) {
    if (!WHITESPACE.test(char)) {
      const normalized = normalizeChar(char);
      for (let i = 0; i < normalized.length; i += 1) {
        origin.push({ start: offset, end: offset + char.length });
      }
      comparable += normalized;
    }
    offset += char.length;
  }

  const index = comparable.indexOf(target);
  if (index === -1) return null;
  return { start: origin[index].start, end: origin[index + target.length - 1].end };
}

/** Splits page text into the parts before, inside and after the highlighted quote. */
export function splitAroundQuote(
  pageText: string,
  quote: string,
): { before: string; match: string; after: string } | null {
  const text = pageText.normalize("NFC");
  const found = findQuote(text, quote);
  if (!found) return null;
  return {
    before: text.slice(0, found.start),
    match: text.slice(found.start, found.end),
    after: text.slice(found.end),
  };
}
