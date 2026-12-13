"""Retrieve, ground and verify answers from uploaded documents."""

from collections.abc import Callable, Iterable
from itertools import zip_longest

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


_TECHNICAL_HEADINGS = (
    "Requirements", "Integrations", "Dependencies and constraints", "Acceptance criteria and risks",
)
_TECHNICAL_REQUEST = (
    "Extract the technical requirements and implementation details from this document. "
    "Use level-two Markdown headings for these categories: "
    + ", ".join(_TECHNICAL_HEADINGS)
    + ". Below each heading, write only evidence-backed bullets with inline citations. "
    "Omit categories with no supporting evidence."
)
_TECHNICAL_QUERIES = (
    "technical requirements project specifications performance limits mandatory standards",
    "systems integrations interfaces APIs implementation dependencies technical constraints",
    "acceptance criteria validation tests security reliability risks assumptions",
)


class NotConfiguredError(RuntimeError):
    """A server-side answer provider has not been configured."""


class AnswerService:
    def __init__(self, search: Search, provider: Provider | None = None):
        self._search = search
        self._provider = provider

    @property
    def configured(self) -> bool:
        return self._provider is not None

    def with_source_names(self, document_names: dict[str, str]) -> "AnswerService":
        def scoped_search(question: str, document_ids: list[str] | None):
            return [
                {**source, "document_name": document_names[source["document_id"]]}
                for source in self._search(question, document_ids)
                if source["document_id"] in document_names
            ]

        return AnswerService(scoped_search, self._provider)

    def answer(self, question: str, document_ids: list[str] | None = None) -> dict:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question cannot be empty.")

        input_result = check_input_rails(question)
        if input_result.action == RailAction.BLOCK:
            return {"answer": input_result.sanitized_text, "sources": []}
        self._require_provider()
        question = input_result.sanitized_text
        return self._generate(question, self._search(question, document_ids), document_ids)

    def extract(self, document_id: str) -> dict:
        self._require_provider()
        scope = [document_id]
        matches = [self._search(query, scope) for query in _TECHNICAL_QUERIES]
        unique = {}
        for ranked_set in zip_longest(*matches):
            for match in ranked_set:
                if match and match["document_id"] == document_id:
                    unique.setdefault(match["chunk_id"], match)
        return self._generate(_TECHNICAL_REQUEST, unique.values(), scope, headings=_TECHNICAL_HEADINGS)

    def _require_provider(self) -> None:
        if self._provider is None:
            raise NotConfiguredError("Document Q&A is not configured.")

    def _generate(
        self, question: str, matches: Iterable[dict], document_ids: list[str] | None,
        *, headings: tuple[str, ...] = (),
    ) -> dict:
        chunks = check_retrieval_rails(matches, document_ids)
        if not chunks:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        response = self._provider(build_conversation_messages(question, chunks))
        if not isinstance(response, str) or not response.strip():
            raise ProviderError("The answer provider returned an empty response.")
        answer, sources = check_output_rails(response, chunks, headings=headings)
        if not sources:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        return {"answer": answer, "sources": sources}
