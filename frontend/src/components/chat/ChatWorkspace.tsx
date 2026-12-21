"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { Composer } from "@/components/chat/Composer";
import { ConversationList } from "@/components/chat/ConversationList";
import { AnswerCard, QuestionBubble } from "@/components/chat/Messages";
import { PageViewer } from "@/components/chat/PageViewer";
import { UsageMeter } from "@/components/chat/UsageMeter";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { ApiError } from "@/lib/api";
import {
  askQuestion,
  deleteConversation,
  getConversation,
  getUsage,
  listConversations,
  type Citation,
  type ConversationSummary,
  type Message,
  type Usage,
} from "@/lib/chat";
import { listDocuments } from "@/lib/documents";

function chatPath(conversationId: string | null): string {
  return conversationId ? `/chat/${conversationId}` : "/chat";
}

export function ChatWorkspace({ initialConversationId }: { initialConversationId: string | null }) {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(initialConversationId);
  const [messages, setMessages] = useState<Message[]>([]);
  const [loadingConversation, setLoadingConversation] = useState(initialConversationId !== null);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [readyDocuments, setReadyDocuments] = useState<number | null>(null);
  const [openCitation, setOpenCitation] = useState<Citation | null>(null);
  const [showConversations, setShowConversations] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  const refreshUsage = useCallback(() => {
    getUsage().then(setUsage, () => undefined);
  }, []);

  useEffect(() => {
    listConversations().then(setConversations, () => undefined);
    listDocuments().then(
      (docs) => setReadyDocuments(docs.filter((d) => d.status === "ready").length),
      () => undefined,
    );
    refreshUsage();
  }, [refreshUsage]);

  // Fetch a conversation only when switching to one; a conversation created by asking
  // already has its messages in state.
  useEffect(() => {
    if (activeId === null || !loadingConversation) return;
    let cancelled = false;
    getConversation(activeId)
      .then((conversation) => !cancelled && setMessages(conversation.messages))
      .catch((err: unknown) => {
        if (cancelled) return;
        setError(err instanceof ApiError ? err.message : "The conversation could not be loaded.");
      })
      .finally(() => !cancelled && setLoadingConversation(false));
    return () => {
      cancelled = true;
    };
  }, [activeId, loadingConversation]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ block: "end" });
  }, [messages, pendingQuestion]);

  function switchTo(conversationId: string | null) {
    setOpenCitation(null);
    setError(null);
    setShowConversations(false);
    if (conversationId === activeId) return;
    setMessages([]);
    setLoadingConversation(conversationId !== null);
    setActiveId(conversationId);
    window.history.pushState(null, "", chatPath(conversationId));
  }

  async function handleAsk(question: string): Promise<boolean> {
    setError(null);
    setPendingQuestion(question);
    try {
      const response = await askQuestion(question, activeId);
      setMessages((current) => [...current, response.question, response.answer]);
      setConversations((current) => [
        response.conversation,
        ...current.filter((c) => c.id !== response.conversation.id),
      ]);
      if (activeId === null) {
        setActiveId(response.conversation.id);
        window.history.replaceState(null, "", chatPath(response.conversation.id));
      }
      return true;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Please try again.");
      return false;
    } finally {
      setPendingQuestion(null);
      refreshUsage();
    }
  }

  async function handleDelete(conversationId: string) {
    try {
      await deleteConversation(conversationId);
      setConversations((current) => current.filter((c) => c.id !== conversationId));
      if (conversationId === activeId) switchTo(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The conversation could not be deleted.");
    }
  }

  const limitReached = usage !== null && usage.tokens_used >= usage.token_limit;

  return (
    <div className="grid gap-4 lg:h-[calc(100vh-9rem)] lg:grid-cols-[15rem_minmax(0,1fr)_auto]">
      <div className={`${showConversations ? "block" : "hidden"} lg:block lg:min-h-0`}>
        <ConversationList
          conversations={conversations}
          activeId={activeId}
          onSelect={switchTo}
          onDelete={handleDelete}
        />
      </div>

      <section aria-label="Conversation" className="flex min-h-[60vh] flex-col gap-4 lg:min-h-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Button
            variant="secondary"
            className="lg:hidden"
            onClick={() => setShowConversations((v) => !v)}
            aria-expanded={showConversations}
          >
            {showConversations ? "Hide conversations" : "Conversations"}
          </Button>
          <UsageMeter usage={usage} />
        </div>

        <div className="flex flex-1 flex-col gap-4 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/60 p-4">
          {loadingConversation && <Spinner label="Loading conversation" />}
          {!loadingConversation && messages.length === 0 && !pendingQuestion && (
            <EmptyState readyDocuments={readyDocuments} />
          )}
          {messages.map((message) =>
            message.role === "user" ? (
              <QuestionBubble key={message.id} message={message} />
            ) : (
              <AnswerCard key={message.id} message={message} onOpen={setOpenCitation} />
            ),
          )}
          {pendingQuestion && (
            <>
              <QuestionBubble message={{ content: pendingQuestion }} />
              <Spinner label="Searching your documents" />
            </>
          )}
          <div ref={bottomRef} />
        </div>

        {error && <Alert>{error}</Alert>}
        {limitReached && (
          <Alert tone="info">
            You have reached today&apos;s usage limit. It resets at midnight.
          </Alert>
        )}
        <Composer
          busy={pendingQuestion !== null}
          disabled={limitReached || loadingConversation}
          onSubmit={handleAsk}
        />
      </section>

      {openCitation && (
        <div className="lg:min-h-0 lg:w-[26rem]">
          <PageViewer citation={openCitation} onClose={() => setOpenCitation(null)} />
        </div>
      )}
    </div>
  );
}

function EmptyState({ readyDocuments }: { readyDocuments: number | null }) {
  return (
    <div className="m-auto max-w-md text-center">
      <h2 className="text-base font-medium">Ask about your documents</h2>
      <p className="mt-1 text-sm text-slate-600">
        Answers are drawn only from the documents you uploaded, with the page and passage for every
        claim. If the answer is not there, you will be told.
      </p>
      {readyDocuments === 0 && (
        <p className="mt-3 text-sm text-slate-700">
          You have no processed documents yet.{" "}
          <Link href="/documents" className="font-medium text-brand-700 hover:underline">
            Upload a PDF
          </Link>{" "}
          to get started.
        </p>
      )}
    </div>
  );
}
