"use client";

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import type { ConversationSummary } from "@/lib/chat";

type Props = {
  conversations: ConversationSummary[];
  activeId: string | null;
  onSelect: (id: string | null) => void;
  onDelete: (id: string) => Promise<void>;
};

export function ConversationList({ conversations, activeId, onSelect, onDelete }: Props) {
  const [confirming, setConfirming] = useState<string | null>(null);

  return (
    <nav aria-label="Conversations" className="flex h-full flex-col gap-3">
      <Button variant="secondary" onClick={() => onSelect(null)} className="w-full">
        New question
      </Button>
      {conversations.length === 0 ? (
        <p className="px-1 text-xs text-slate-500">Your conversations will appear here.</p>
      ) : (
        <ul className="flex flex-col gap-1 overflow-y-auto">
          {conversations.map((conversation) => {
            const active = conversation.id === activeId;
            return (
              <li key={conversation.id} className="group flex items-center gap-1">
                {confirming === conversation.id ? (
                  <div className="flex w-full items-center justify-between gap-1 rounded-md bg-red-50 px-2 py-1.5 text-xs">
                    <span className="text-red-800">Delete?</span>
                    <span className="flex gap-1">
                      <button
                        type="button"
                        className="font-medium text-red-700 hover:underline"
                        onClick={() => {
                          setConfirming(null);
                          void onDelete(conversation.id);
                        }}
                      >
                        Delete
                      </button>
                      <button
                        type="button"
                        className="text-slate-600 hover:underline"
                        onClick={() => setConfirming(null)}
                      >
                        Cancel
                      </button>
                    </span>
                  </div>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => onSelect(conversation.id)}
                      aria-current={active ? "page" : undefined}
                      title={conversation.title}
                      className={`min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left text-sm ${
                        active
                          ? "bg-brand-50 font-medium text-brand-800"
                          : "text-slate-700 hover:bg-slate-100"
                      }`}
                    >
                      {conversation.title}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirming(conversation.id)}
                      aria-label={`Delete conversation: ${conversation.title}`}
                      className="shrink-0 rounded px-1.5 py-1 text-xs text-slate-500 opacity-100 hover:bg-slate-100 hover:text-red-700 lg:opacity-0 lg:group-focus-within:opacity-100 lg:group-hover:opacity-100"
                    >
                      Delete
                    </button>
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </nav>
  );
}
