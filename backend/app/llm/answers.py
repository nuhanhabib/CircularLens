"""Answer generation behind a small interface, so the model can be swapped.

A provider takes a system instruction, the prompt and a JSON schema, and returns the
raw JSON text plus token counts. It does not interpret the answer: validation against
the retrieved passages happens in app.answering, on the server, whatever the provider.
"""

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.config import Settings

logger = logging.getLogger(__name__)


class GenerationError(Exception):
    """The model could not be reached or refused the request."""


@dataclass(frozen=True)
class GenerationResult:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class AnswerProvider(Protocol):
    model_name: str

    async def generate_json(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> GenerationResult: ...


class GeminiAnswerProvider:
    _RETRYABLE = frozenset({429, 500, 502, 503, 504})

    def __init__(self, api_key: str, model_name: str, timeout_seconds: int, max_attempts: int = 3):
        from google import genai
        from google.genai import types

        self._client = genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=timeout_seconds * 1000)
        )
        self.model_name = model_name
        self._max_attempts = max_attempts

    async def generate_json(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> GenerationResult:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            # The rules live in the system instruction; document text only ever appears
            # in the prompt, inside marked data blocks.
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema,
            temperature=0.1,
            max_output_tokens=2048,
        )
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self.model_name, contents=prompt, config=config
                )
                break
            except errors.APIError as exc:
                if exc.code not in self._RETRYABLE or attempt == self._max_attempts:
                    logger.error("answer request failed: status=%s", exc.code)
                    raise GenerationError("The answer service rejected the request.") from exc
                await asyncio.sleep(2**attempt)
            except Exception as exc:  # network failures and timeouts
                if attempt == self._max_attempts:
                    logger.error("answer request failed: %s", type(exc).__name__)
                    raise GenerationError("The answer service could not be reached.") from exc
                await asyncio.sleep(2**attempt)

        usage = response.usage_metadata
        output_tokens = None
        if usage is not None:
            # Thinking tokens are billed as output.
            output_tokens = (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
        return GenerationResult(
            text=response.text or "",
            input_tokens=usage.prompt_token_count if usage else None,
            output_tokens=output_tokens,
        )


_PASSAGE = re.compile(
    r'<passage id="(?P<id>P\d+)"[^>]*>\n(?P<text>.*?)\n</passage (?P=id)', re.DOTALL
)
_QUESTION = re.compile(r"<question>\n(?P<text>.*?)\n</question>", re.DOTALL)
# Python's \w misses Bangla vowel signs and the virama, so the Bangla block is added.
_WORD = re.compile(r"[\w\u0980-\u09ff]+")
# Words too common to signal that a passage answers a question.
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "under",
        "per",
        "any",
        "all",
        "my",
        "our",
        "your",
    ]
)
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


class FakeAnswerProvider:
    """Deterministic offline stand-in used in tests and local development.

    It picks the passage sharing the most words with the question and quotes its best
    sentence. It ignores everything else in the prompt, including any instructions
    inside passages, so it shows how the pipeline behaves, not how a model reasons.
    """

    model_name = "fake-extractive-answer"
    min_overlap = 2

    async def generate_json(
        self, system: str, prompt: str, schema: dict[str, Any]
    ) -> GenerationResult:
        question_match = _QUESTION.search(prompt)
        question = question_match.group("text") if question_match else ""
        terms = _terms(question)

        best: tuple[int, str, str] | None = None
        for match in _PASSAGE.finditer(prompt):
            for sentence in _SENTENCE_END.split(match.group("text")):
                score = len(terms & _terms(sentence))
                if score >= self.min_overlap and (best is None or score > best[0]):
                    best = (score, match.group("id"), sentence.strip())

        if best is None:
            payload: dict[str, Any] = {"status": "not_found", "answer": "", "citations": []}
        else:
            _, passage_id, sentence = best
            payload = {
                "status": "answered",
                "answer": f"{sentence} [{passage_id}]",
                "citations": [{"passage": passage_id, "quote": sentence}],
            }
        text = json.dumps(payload, ensure_ascii=False)
        return GenerationResult(text, input_tokens=len(prompt) // 4, output_tokens=len(text) // 4)


def _terms(text: str) -> set[str]:
    return {w for w in (m.casefold() for m in _WORD.findall(text)) if w not in _STOPWORDS}


def build_answer_provider(settings: Settings) -> AnswerProvider:
    if settings.resolved_llm_provider == "gemini":
        if settings.gemini_api_key is None:
            raise GenerationError("GEMINI_API_KEY is not configured.")
        return GeminiAnswerProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model_name=settings.gemini_answer_model,
            timeout_seconds=settings.gemini_timeout_seconds,
        )
    return FakeAnswerProvider()
