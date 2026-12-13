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
from .query_router import classify_query, contextualize_follow_up, conversation_reply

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
_OVERVIEW_QUERIES = (
    "document title abstract introduction purpose and main subject",
    "overview summary key ideas findings and conclusions",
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

    def answer(
        self, question: str, document_ids: list[str] | None = None,
        chat_history: list[dict] | None = None,
    ) -> dict:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question cannot be empty.")

        input_result = check_input_rails(question)
        if input_result.action == RailAction.BLOCK:
            return {"answer": input_result.sanitized_text, "sources": []}
        question = input_result.sanitized_text
        intent = classify_query(question, chat_history)
        if intent == "CONVERSATIONAL":
            return {"answer": conversation_reply(question), "sources": []}
        self._require_provider()
        if intent == "DOCUMENT_OVERVIEW":
            matches = self._overview_matches(question, document_ids)
        else:
            search_query = contextualize_follow_up(question, chat_history or []) if intent == "FOLLOW_UP" else question
            matches = self._search(search_query, document_ids)
        return self._generate(
            question, matches, document_ids,
            chat_history=chat_history if intent == "FOLLOW_UP" else None,
        )

    def _overview_matches(self, question: str, document_ids: list[str] | None) -> list[dict]:
        if document_ids and len(document_ids) > 1:
            by_document = []
            for document_id in document_ids:
                search_results = self._search(
                    f"{question} abstract introduction purpose main topic", [document_id],
                )
                unique = {match["chunk_id"]: match for match in search_results}
                by_document.append(list(unique.values())[:3])
            representative = [
                passages[index]
                for index in range(3)
                for passages in by_document
                if len(passages) > index
            ]
            if representative:
                return representative
        ranked_matches = (self._search(query, document_ids) for query in (question, *_OVERVIEW_QUERIES))
        unique = {}
        for rank in zip_longest(*ranked_matches):
            for match in rank:
                if match is not None:
                    unique.setdefault(match["chunk_id"], match)
        return list(unique.values())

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
        *, headings: tuple[str, ...] = (), chat_history: list[dict] | None = None,
    ) -> dict:
        chunks = check_retrieval_rails(matches, document_ids)
        if not chunks:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        response = self._provider(build_conversation_messages(question, chunks, chat_history))
        if not isinstance(response, str) or not response.strip():
            raise ProviderError("The answer provider returned an empty response.")
        answer, sources = check_output_rails(response, chunks, headings=headings)
        refusal = " ".join(response.split()).rstrip(".!?").casefold()
        if not sources and refusal not in {"insufficient_evidence", INSUFFICIENT_EVIDENCE.rstrip(".").casefold()}:
            response = self._provider(build_conversation_messages(
                question, chunks, chat_history, citation_retry=True,
            ))
            if not isinstance(response, str) or not response.strip():
                raise ProviderError("The answer provider returned an empty response.")
            answer, sources = check_output_rails(response, chunks, headings=headings)
        if not sources:
            return {"answer": INSUFFICIENT_EVIDENCE, "sources": []}

        return {"answer": answer, "sources": sources}
