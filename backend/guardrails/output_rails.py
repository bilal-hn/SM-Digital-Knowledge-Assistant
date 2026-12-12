"""ScholarsMate citation-provenance and credential checks for numeric sources."""

import re

from .input_rails import CREDENTIAL_PATTERNS

_NUMERIC_BRACKETS = re.compile(r"\[[ \t]*([+-]?\d[^\[\]\n]*)\]")
_CITATION = re.compile(r"\[[1-9][0-9]*\]")
_SENTENCE_END = r"""[.!?]+["”’')*]*"""
_SENTENCE_BOUNDARY = re.compile(rf"{_SENTENCE_END}(?=\s|$)")
_TRAILING_CITATIONS = re.compile(rf"({_SENTENCE_END})((?:[ \t]*{_CITATION.pattern})+)")
_COMMON_ABBREVIATION = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Prof|e\.g|i\.e|vs)\.(?=[ \t]+\S)")
_HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+")
_LIST_PREFIX = re.compile(r"^\s*(?:\d+[.)]|[-+*])\s+")


def redact_secrets(text: str) -> str:
    for pattern, _ in CREDENTIAL_PATTERNS:
        text = re.sub(pattern, "[REDACTED_API_KEY]", text)
    return text


def check_output_rails(
    generated_text: str,
    retrieved_chunks: list[dict],
    *, headings: tuple[str, ...] = (),
) -> tuple[str, list[dict]]:
    """Bind cited labels only to the chunks used in the provider prompt."""
    sources_by_label = {
        str(label): {**chunk, "citation": label}
        for label, chunk in enumerate(retrieved_chunks, start=1)
    }
    clean_text = redact_secrets(generated_text).strip()
    labels = dict.fromkeys(match.strip() for match in _NUMERIC_BRACKETS.findall(clean_text))

    if not labels or any(label not in sources_by_label for label in labels):
        return "", []

    clean_text = _NUMERIC_BRACKETS.sub(lambda match: f"[{match[1].strip()}]", clean_text)
    if re.search(r"\[[1-9][0-9]*\]\(", clean_text):
        return "", []
    if not _all_segments_are_cited(clean_text, {heading.casefold() for heading in headings}):
        return "", []

    return clean_text, [sources_by_label[label] for label in labels]


def _all_segments_are_cited(text: str, headings: set[str]) -> bool:
    has_claim = False
    for line in text.splitlines():
        is_heading = bool(_HEADING.match(line))
        category = line.strip("#*: ").casefold()
        if category in headings or (is_heading and not headings):
            continue

        line = _LIST_PREFIX.sub("", line)
        # Recognize both "Claim [1]." and "Claim. [1]" at sentence boundaries.
        line = _TRAILING_CITATIONS.sub(r"\2\1", line)
        line = _COMMON_ABBREVIATION.sub(lambda match: match[0][:-1], line)
        for segment in _SENTENCE_BOUNDARY.split(line):
            if not any(char.isalnum() for char in _CITATION.sub("", segment)):
                continue
            if not _CITATION.search(segment):
                return False
            has_claim = True

    return has_claim
