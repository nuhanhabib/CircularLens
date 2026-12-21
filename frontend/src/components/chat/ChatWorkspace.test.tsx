import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ChatWorkspace } from "@/components/chat/ChatWorkspace";
import { ApiError } from "@/lib/api";
import * as chat from "@/lib/chat";
import type { AskResponse, Message } from "@/lib/chat";
import * as docs from "@/lib/documents";

const CITATION = {
  number: 1,
  document_id: "doc-1",
  document_name: "FE Circular 12.pdf",
  page_number: 2,
  chunk_id: "chunk-1",
  quote: "verify the admission letter",
};

function message(overrides: Partial<Message>): Message {
  return {
    id: crypto.randomUUID(),
    role: "assistant",
    content: "",
    status: null,
    citations: [],
    created_at: "2026-12-21T10:00:00Z",
    ...overrides,
  };
}

function response(answer: Partial<Message>): AskResponse {
  return {
    conversation: { id: "conv-1", title: "Question", updated_at: "2026-12-21T10:00:00Z" },
    question: message({ role: "user", content: "What must dealers verify?" }),
    answer: message(answer),
  };
}

async function ask(question = "What must dealers verify?") {
  await userEvent.type(screen.getByLabelText("Ask a question about your documents"), question);
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
}

beforeEach(() => {
  vi.spyOn(chat, "listConversations").mockResolvedValue([]);
  vi.spyOn(chat, "getUsage").mockResolvedValue({
    day: "2026-12-21",
    tokens_used: 1200,
    token_limit: 200000,
    questions: 1,
    cost_usd: "0.000400",
    resets_at: "2026-12-21T18:00:00Z",
  });
  vi.spyOn(docs, "listDocuments").mockResolvedValue([]);
});

describe("ChatWorkspace", () => {
  it("shows an answer with numbered, clickable sources", async () => {
    vi.spyOn(chat, "askQuestion").mockResolvedValue(
      response({
        status: "answered",
        content: "Dealers must verify the admission letter [1].",
        citations: [CITATION],
      }),
    );
    render(<ChatWorkspace initialConversationId={null} />);

    await ask();

    const marker = await screen.findByRole("button", {
      name: "Source 1: FE Circular 12.pdf, page 2",
    });
    expect(marker).toHaveTextContent("[1]");
    expect(screen.getByText(/FE Circular 12.pdf, page 2/)).toBeInTheDocument();
    expect(window.location.pathname).toBe("/chat/conv-1");
  });

  it("opens the cited page with the passage highlighted", async () => {
    vi.spyOn(chat, "askQuestion").mockResolvedValue(
      response({ status: "answered", content: "See [1].", citations: [CITATION] }),
    );
    const getPage = vi.spyOn(chat, "getPage").mockResolvedValue({
      document_id: "doc-1",
      document_name: "FE Circular 12.pdf",
      page_number: 2,
      page_count: 3,
      text: "Authorised dealers must verify the\nadmission letter before remitting.",
    });
    render(<ChatWorkspace initialConversationId={null} />);
    await ask();

    await userEvent.click(await screen.findByRole("button", { name: /Source 1/ }));

    const viewer = await screen.findByRole("complementary");
    expect(getPage).toHaveBeenCalledWith("doc-1", 2);
    expect(
      await within(viewer).findByText("Page 2 of 3 · cited passage highlighted"),
    ).toBeInTheDocument();
    expect(viewer.querySelector("mark")).toHaveTextContent("verify the admission letter");

    await userEvent.click(within(viewer).getByRole("button", { name: "Next page" }));
    expect(getPage).toHaveBeenLastCalledWith("doc-1", 3);
  });

  it("states clearly when the answer is not in the documents", async () => {
    vi.spyOn(chat, "askQuestion").mockResolvedValue(
      response({ status: "not_found", content: "Not found in your documents." }),
    );
    render(<ChatWorkspace initialConversationId={null} />);

    await ask("What is the capital of France?");

    expect(await screen.findByText("Not found in your documents.")).toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("renders model output as text, never as HTML", async () => {
    const hostile = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    vi.spyOn(chat, "askQuestion").mockResolvedValue(
      response({ status: "answered", content: `${hostile} [1]`, citations: [CITATION] }),
    );
    const { container } = render(<ChatWorkspace initialConversationId={null} />);

    await ask();

    expect(await screen.findByText(hostile, { exact: false })).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
  });

  it("keeps the question in the box when asking fails", async () => {
    vi.spyOn(chat, "askQuestion").mockRejectedValue(
      new ApiError(503, "An answer could not be produced right now. Please try again."),
    );
    render(<ChatWorkspace initialConversationId={null} />);

    await ask("Will this fail?");

    expect(await screen.findByRole("alert")).toHaveTextContent("could not be produced");
    expect(screen.getByLabelText("Ask a question about your documents")).toHaveValue(
      "Will this fail?",
    );
  });

  it("disables asking once the daily limit is reached", async () => {
    vi.spyOn(chat, "getUsage").mockResolvedValue({
      day: "2026-12-21",
      tokens_used: 200000,
      token_limit: 200000,
      questions: 40,
      cost_usd: "0.100000",
      resets_at: "2026-12-21T18:00:00Z",
    });
    render(<ChatWorkspace initialConversationId={null} />);

    expect(await screen.findByText(/reached today's usage limit/)).toBeInTheDocument();
    expect(screen.getByLabelText("Ask a question about your documents")).toBeDisabled();
  });

  it("loads an existing conversation", async () => {
    vi.spyOn(chat, "getConversation").mockResolvedValue({
      id: "conv-9",
      title: "Earlier",
      updated_at: "2026-12-21T10:00:00Z",
      messages: [
        message({ role: "user", content: "Earlier question" }),
        message({ status: "not_found", content: "Not found in your documents." }),
      ],
    });
    render(<ChatWorkspace initialConversationId="conv-9" />);

    expect(await screen.findByText("Earlier question")).toBeInTheDocument();
  });

  it("points to the upload page when nothing is processed yet", async () => {
    render(<ChatWorkspace initialConversationId={null} />);
    expect(await screen.findByRole("link", { name: "Upload a PDF" })).toHaveAttribute(
      "href",
      "/documents",
    );
  });
});
