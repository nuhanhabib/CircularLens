"use client";

import { useState, type FormEvent, type KeyboardEvent } from "react";

import { Button } from "@/components/ui/Button";

export const MAX_QUESTION_LENGTH = 1000;

type Props = {
  disabled: boolean;
  busy: boolean;
  onSubmit: (question: string) => Promise<boolean>;
};

export function Composer({ disabled, busy, onSubmit }: Props) {
  const [question, setQuestion] = useState("");
  const trimmed = question.trim();

  async function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!trimmed || busy || disabled) return;
    // The text stays in the box if asking fails, so it can be sent again.
    if (await onSubmit(trimmed)) setQuestion("");
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <label htmlFor="question" className="sr-only">
        Ask a question about your documents
      </label>
      <textarea
        id="question"
        rows={2}
        value={question}
        maxLength={MAX_QUESTION_LENGTH}
        onChange={(event) => setQuestion(event.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Ask in English or Bangla, for example: What is the remittance limit for education fees?"
        className="w-full resize-none rounded-md border border-slate-300 bg-white px-3 py-2 text-sm shadow-xs placeholder:text-slate-400"
        disabled={disabled}
      />
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-slate-500">
          Enter to send, Shift+Enter for a new line. Answers come only from your documents.
        </p>
        <Button type="submit" loading={busy} disabled={!trimmed || disabled}>
          Ask
        </Button>
      </div>
    </form>
  );
}
