"""ScholarsMate retrieval rails adapted to document IDs and indexed excerpts."""

from collections.abc import Iterable

from .input_rails import check_input_rails
from .schemas import RailAction

# The original guardrail allows a maximum cosine distance of 0.88.
_MIN_SIMILARITY = 0.12


def check_retrieval_rails(
    chunks: Iterable[dict],
    allowed_docs: Iterable[str] | None = None,
    max_context_tokens: int = 4200,
) -> list[dict]:
    """Enforce document scope, relevance, content safety, and the context budget."""
    allowed_set = set(allowed_docs) if allowed_docs is not None else None
    retained_chunks = []
    remaining_tokens = max_context_tokens

    for chunk in chunks:
        if allowed_set is not None and chunk["document_id"] not in allowed_set:
            continue

        if chunk["score"] < _MIN_SIMILARITY:
            continue

        checked_chunk = _check_chunk_text(chunk)
        if checked_chunk is None:
            continue

        tokens = sum(
            _estimate_tokens(checked_chunk[field])
            for field in ("document_name", "location", "excerpt")
        ) + 20
        if tokens > remaining_tokens:
            continue

        retained_chunks.append(checked_chunk)
        remaining_tokens -= tokens

    return retained_chunks


def _check_chunk_text(chunk: dict) -> dict | None:
    clean = dict(chunk)
    for field in ("document_name", "location", "excerpt"):
        text = chunk[field]
        result = check_input_rails(text, max_chars=len(text))
        if result.action == RailAction.BLOCK:
            return None
        clean[field] = result.sanitized_text
    return clean


def _estimate_tokens(text: str) -> int:
    # Preserve the word estimate and account for text with sparse whitespace.
    return max(1, int(len(text.split()) * 1.33), len(text) // 4)
