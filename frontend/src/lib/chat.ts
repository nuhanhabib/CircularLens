import { apiRequest } from "@/lib/api";

export type AnswerStatus = "answered" | "not_found" | "error";

export type Citation = {
  number: number;
  document_id: string;
  document_name: string;
  page_number: number;
  chunk_id: string;
  quote: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  status: AnswerStatus | null;
  citations: Citation[];
  created_at: string;
};

export type ConversationSummary = { id: string; title: string; updated_at: string };
export type Conversation = ConversationSummary & { messages: Message[] };

export type AskResponse = {
  conversation: ConversationSummary;
  question: Message;
  answer: Message;
};

export type Usage = {
  day: string;
  tokens_used: number;
  token_limit: number;
  questions: number;
  cost_usd: string;
  resets_at: string;
};

export type Page = {
  document_id: string;
  document_name: string;
  page_number: number;
  page_count: number;
  text: string;
};

export function askQuestion(question: string, conversationId: string | null): Promise<AskResponse> {
  return apiRequest<AskResponse>("/chat", {
    method: "POST",
    body: JSON.stringify({ question, conversation_id: conversationId }),
  });
}

export function listConversations(): Promise<ConversationSummary[]> {
  return apiRequest<ConversationSummary[]>("/conversations");
}

export function getConversation(id: string): Promise<Conversation> {
  return apiRequest<Conversation>(`/conversations/${encodeURIComponent(id)}`);
}

export function deleteConversation(id: string): Promise<void> {
  return apiRequest<void>(`/conversations/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function getUsage(): Promise<Usage> {
  return apiRequest<Usage>("/usage/today");
}

export function getPage(documentId: string, pageNumber: number): Promise<Page> {
  return apiRequest<Page>(
    `/documents/${encodeURIComponent(documentId)}/pages/${encodeURIComponent(String(pageNumber))}`,
  );
}
