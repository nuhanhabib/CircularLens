export type AnswerSegment = { kind: "text"; text: string } | { kind: "citation"; number: number };

const MARKER = /\[(\d{1,2})\]/g;

/**
 * Splits an answer into plain text and citation markers such as "[2]". Markers that
 * do not match a known citation stay as text. The result is rendered as React text
 * nodes, never as HTML.
 */
export function splitAnswer(content: string, citationNumbers: Set<number>): AnswerSegment[] {
  const segments: AnswerSegment[] = [];
  let last = 0;
  for (const match of content.matchAll(MARKER)) {
    const number = Number(match[1]);
    if (!citationNumbers.has(number)) continue;
    if (match.index > last) segments.push({ kind: "text", text: content.slice(last, match.index) });
    segments.push({ kind: "citation", number });
    last = match.index + match[0].length;
  }
  if (last < content.length) segments.push({ kind: "text", text: content.slice(last) });
  return segments;
}
