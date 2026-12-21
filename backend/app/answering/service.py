"""Answering a question: retrieve passages, ask the model, verify the answer."""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.answering.prompt import ANSWER_SCHEMA, build_prompt
from app.answering.validate import (
    InvalidModelOutputError,
    VerifiedAnswer,
    not_found_message,
    parse_model_output,
    verify_answer,
)
from app.core.config import Settings
from app.llm.answers import AnswerProvider, GenerationError
from app.llm.embeddings import EmbeddingError, EmbeddingProvider
from app.retrieval.search import Passage, hybrid_search
from app.services.usage import TokenUsage, estimate_tokens

logger = logging.getLogger(__name__)

# One retry when the model returns JSON that does not fit the schema.
MAX_GENERATION_ATTEMPTS = 2


class AnswerUnavailableError(Exception):
    """No answer could be produced (model unreachable or returning invalid output)."""

    def __init__(self, usage: TokenUsage) -> None:
        super().__init__("answer unavailable")
        self.usage = usage


@dataclass
class AnswerOutcome:
    answer: VerifiedAnswer
    usage: TokenUsage = field(default_factory=TokenUsage)
    # The passages retrieval found, in rank order (used by the evaluation harness).
    passages: list[Passage] = field(default_factory=list)


class AnswerService:
    def __init__(
        self, settings: Settings, embedder: EmbeddingProvider, generator: AnswerProvider
    ) -> None:
        self._settings = settings
        self._embedder = embedder
        self._generator = generator

    async def answer(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        question: str,
        earlier_questions: Sequence[str] = (),
        document_ids: Sequence[uuid.UUID] | None = None,
    ) -> AnswerOutcome:
        usage = TokenUsage()
        # A follow-up such as "and for students?" only makes sense with the question
        # before it, so that question joins the search query.
        search_text = "\n".join([*earlier_questions[-1:], question])

        try:
            embedded = await self._embedder.embed_query(search_text)
        except EmbeddingError:
            raise AnswerUnavailableError(usage) from None
        usage.embedding_tokens += embedded.input_tokens or estimate_tokens(search_text)

        passages = await hybrid_search(
            db,
            user_id,
            search_text,
            embedded.vectors[0],
            candidates=self._settings.retrieval_candidates,
            limit=self._settings.answer_passages,
            document_ids=document_ids,
        )
        if not passages:
            # Nothing to ground an answer in: skip the model call entirely.
            return AnswerOutcome(
                VerifiedAnswer("not_found", not_found_message(question)), usage, passages
            )

        prompt = build_prompt(question, passages, earlier_questions[-3:])
        for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
            try:
                result = await self._generator.generate_json(
                    prompt.system, prompt.prompt, ANSWER_SCHEMA
                )
            except GenerationError:
                raise AnswerUnavailableError(usage) from None
            usage.input_tokens += result.input_tokens or estimate_tokens(
                prompt.system + prompt.prompt
            )
            usage.output_tokens += result.output_tokens or estimate_tokens(result.text)
            try:
                parsed = parse_model_output(result.text)
                break
            except InvalidModelOutputError:
                logger.warning("model returned invalid JSON (attempt %d)", attempt)
        else:
            raise AnswerUnavailableError(usage)

        return AnswerOutcome(verify_answer(parsed, prompt.passages, question), usage, passages)
