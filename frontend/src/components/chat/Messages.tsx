import { splitAnswer } from "@/lib/answerText";
import type { Citation, Message } from "@/lib/chat";

type OpenCitation = (citation: Citation) => void;

export function QuestionBubble({ message }: { message: Pick<Message, "content"> }) {
  return (
    <div className="flex justify-end">
      <p className="max-w-[85%] rounded-lg bg-brand-700 px-4 py-2 text-sm whitespace-pre-wrap text-white">
        {message.content}
      </p>
    </div>
  );
}

export function AnswerCard({ message, onOpen }: { message: Message; onOpen: OpenCitation }) {
  if (message.status !== "answered") {
    return (
      <div className="max-w-[85%] rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
        {message.content}
      </div>
    );
  }

  const byNumber = new Map(message.citations.map((c) => [c.number, c]));
  const segments = splitAnswer(message.content, new Set(byNumber.keys()));

  return (
    <article className="max-w-[85%] rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm">
      <p className="leading-relaxed whitespace-pre-wrap text-slate-900">
        {segments.map((segment, index) =>
          segment.kind === "text" ? (
            <span key={index}>{segment.text}</span>
          ) : (
            <CitationMarker key={index} citation={byNumber.get(segment.number)!} onOpen={onOpen} />
          ),
        )}
      </p>
      <h3 className="mt-3 text-xs font-semibold tracking-wide text-slate-500 uppercase">Sources</h3>
      <ol className="mt-1 flex flex-col gap-2">
        {message.citations.map((citation) => (
          <li key={citation.number}>
            <button
              type="button"
              onClick={() => onOpen(citation)}
              className="w-full rounded-md border border-slate-200 px-3 py-2 text-left hover:border-brand-600 hover:bg-brand-50"
            >
              <span className="text-xs font-medium text-slate-800">
                [{citation.number}] {citation.document_name}, page {citation.page_number}
              </span>
              <span className="mt-0.5 line-clamp-2 block text-xs text-slate-600">
                “{citation.quote}”
              </span>
            </button>
          </li>
        ))}
      </ol>
    </article>
  );
}

function CitationMarker({ citation, onOpen }: { citation: Citation; onOpen: OpenCitation }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(citation)}
      aria-label={`Source ${citation.number}: ${citation.document_name}, page ${citation.page_number}`}
      className="mx-0.5 rounded px-1 align-baseline text-xs font-semibold text-brand-700 hover:bg-brand-50 hover:underline"
    >
      [{citation.number}]
    </button>
  );
}
