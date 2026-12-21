"use client";

import { useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import { getPage, type Citation, type Page } from "@/lib/chat";
import { splitAroundQuote } from "@/lib/highlight";

type State =
  { status: "loading" } | { status: "ready"; page: Page } | { status: "error"; message: string };

/**
 * Shows the cited page's text with the quoted passage highlighted. The page text comes
 * from the server's extracted copy; the uploaded PDF itself is never served.
 */
export function PageViewer({ citation, onClose }: { citation: Citation; onClose: () => void }) {
  const [pageNumber, setPageNumber] = useState(citation.page_number);
  const [state, setState] = useState<State>({ status: "loading" });
  const headingRef = useRef<HTMLHeadingElement>(null);
  const highlightRef = useRef<HTMLElement>(null);

  // Opening another citation resets the viewer to that citation's page.
  const [shownCitation, setShownCitation] = useState(citation);
  if (shownCitation !== citation) {
    setShownCitation(citation);
    setPageNumber(citation.page_number);
    setState({ status: "loading" });
  }

  useEffect(() => {
    let cancelled = false;
    getPage(citation.document_id, pageNumber)
      .then((page) => !cancelled && setState({ status: "ready", page }))
      .catch((error: unknown) => {
        if (cancelled) return;
        setState({
          status: "error",
          message: error instanceof ApiError ? error.message : "The page could not be loaded.",
        });
      });
    return () => {
      cancelled = true;
    };
  }, [citation.document_id, pageNumber]);

  useEffect(() => {
    headingRef.current?.focus();
  }, [citation]);

  useEffect(() => {
    if (state.status === "ready") highlightRef.current?.scrollIntoView?.({ block: "center" });
  }, [state]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function goTo(page: number) {
    setState({ status: "loading" });
    setPageNumber(page);
  }

  const isCitedPage = pageNumber === citation.page_number;
  const parts =
    state.status === "ready" && isCitedPage
      ? splitAroundQuote(state.page.text, citation.quote)
      : null;
  const pageCount = state.status === "ready" ? state.page.page_count : null;

  return (
    <aside
      aria-labelledby="page-viewer-heading"
      className="fixed inset-0 z-20 flex flex-col bg-white lg:static lg:z-auto lg:h-full lg:rounded-lg lg:border lg:border-slate-200"
    >
      <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-4 py-3">
        <div className="min-w-0">
          <h2
            id="page-viewer-heading"
            ref={headingRef}
            tabIndex={-1}
            className="truncate text-sm font-semibold"
            title={citation.document_name}
          >
            {citation.document_name}
          </h2>
          <p className="text-xs text-slate-500">
            Page {pageNumber}
            {pageCount ? ` of ${pageCount}` : ""}
            {isCitedPage ? " · cited passage highlighted" : ""}
          </p>
        </div>
        <Button variant="ghost" onClick={onClose} aria-label="Close page viewer">
          Close
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto px-4 py-4">
        {state.status === "loading" && <Spinner label="Loading page" />}
        {state.status === "error" && <Alert>{state.message}</Alert>}
        {state.status === "ready" && (
          <div className="text-sm leading-relaxed whitespace-pre-wrap text-slate-800">
            {parts ? (
              <>
                {parts.before}
                <mark ref={highlightRef} className="rounded bg-amber-100 px-0.5 text-slate-900">
                  {parts.match}
                </mark>
                {parts.after}
              </>
            ) : (
              state.page.text || <span className="text-slate-500">This page has no text.</span>
            )}
          </div>
        )}
        {state.status === "ready" && isCitedPage && !parts && (
          <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">
            Cited passage: “{citation.quote}”
          </p>
        )}
      </div>

      <div className="flex items-center justify-between border-t border-slate-200 px-4 py-2">
        <Button variant="ghost" disabled={pageNumber <= 1} onClick={() => goTo(pageNumber - 1)}>
          Previous page
        </Button>
        <Button
          variant="ghost"
          disabled={pageCount === null || pageNumber >= pageCount}
          onClick={() => goTo(pageNumber + 1)}
        >
          Next page
        </Button>
      </div>
    </aside>
  );
}
