"""Retrieve, ground and verify answers from uploaded documents."""

from collections.abc import Callable, Iterable

from backend.guardrails import (
    RailAction,
    check_input_rails,
    check_output_rails,
    check_retrieval_rails,
)

from .generator import INSUFFICIENT_EVIDENCE, build_conversation_messages
from .provider import Provider, ProviderError, provider_from_env

__all__ = ["AnswerService", "NotConfiguredError", "ProviderError", "provider_from_env"]

Search = Callable[[str, list[str] | None], Iterable[dict]]


class NotConfiguredError(RuntimeError):
    """A server-side answer provider has not been configured."""


class AnswerService:
    def __init__(self, search: Search, provider: Provider | None = None):
        self._search = search
        self._provider = provider

    @property
    def configured(self) -> bool:
        return self._provider is not None

    def answer(self, question: str, document_ids: list[str] | None = None) -> dict:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question cannot be empty.")

        input_result = check_input_rails(question)
        if input_result.action == RailAction.BLOCK:
            return {"answer": input_result.sanitized_text, "sources": []}
        if self._provider is None:
            raise NotConfiguredError("Document Q&A is not configured.")

        question = input_result.sanitized_text
        chunks = check_retrieval_rails(self._search(question, document_ids), document_ids)
        if not chunks:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        response = self._provider(build_conversation_messages(question, chunks))
        if not isinstance(response, str) or not response.strip():
            raise ProviderError("The answer provider returned an empty response.")
        answer, sources = check_output_rails(response, chunks)
        if not sources:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        return {"answer": answer, "sources": sources}
