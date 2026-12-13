"""Route chat turns between conversation, document retrieval, and follow-ups."""

import re


_CASUAL = re.compile(
    r"^(?:hi|hello|hey|good morning|good afternoon|good evening|thanks|thank you|"
    r"thx|bye|goodbye|okay|ok|got it|makes sense|understood|cool|nice|"
    r"who are you|what can you do)[.!?\s]*$",
    re.IGNORECASE,
)
_DOCUMENT_TARGET = (
    r"(?:(?:all|both) )?(?:(?:this|that|the|these|those|my|our) )?"
    r"(?:(?:uploaded|company|project) )*"
    r"(?:documents?|documetn|documnet|documnt|docs?|files?|pdfs?|reports?|proposals?|sops?)"
)
_OVERVIEW_CUES = re.compile(
    rf"\b(?:what (?:is|are) {_DOCUMENT_TARGET} about|"
    rf"summari[sz]e {_DOCUMENT_TARGET}|(?:summary|overview) of {_DOCUMENT_TARGET})\b"
    r"(?!['’]s|\s+(?:about|on|sections?|chapters?|pages?)\b)",
    re.IGNORECASE,
)
_FOLLOW_UP_CUES = re.compile(
    r"^(?:please )?(?:tell me more|elaborate|clarify|explain (?:that|it|this)|"
    r"what do you mean|what does that mean|why is that|how so|"
    r"give (?:me )?an example|more details|go on|continue|expand on (?:that|it|this)|"
    r"what about (?:it|that|this)|and then|why|how|and why)[?!.,\s]*$",
    re.IGNORECASE,
)
_REFERENTS = re.compile(
    r"\b(?:(?-i:it|It)|they|them|their|its)\b|"
    r"\b(?:this|that|these|those)\b(?=\s*(?:[.!?,]|$)|\s+(?:mean|is|are|work|apply)\b)",
    re.IGNORECASE,
)


def classify_query(question: str, history: list[dict] | None = None) -> str:
    """Classify the question locally using explicit cues and recent context."""
    text = question.strip()
    if _CASUAL.fullmatch(text):
        return "CONVERSATIONAL"
    if _OVERVIEW_CUES.search(text):
        return "DOCUMENT_OVERVIEW"
    if history and (_FOLLOW_UP_CUES.search(text) or _REFERENTS.search(text) and len(text.split()) <= 12):
        return "FOLLOW_UP"
    return "DOCUMENT_QUERY"


def contextualize_follow_up(question: str, history: list[dict]) -> str:
    """Add the most recent answered topic to a short follow-up retrieval query."""
    previous = next(
        (item for item in reversed(history) if item.get("answer") and item.get("action", "chat") == "chat"),
        None,
    )
    if not previous:
        return question
    prior_question = " ".join(str(previous.get("question", "")).split())[:300]
    prior_answer = re.sub(r"\[\d+\]", "", str(previous.get("answer", "")))
    prior_answer = " ".join(prior_answer.split())[:600]
    return "\n".join(part for part in (question, prior_question, prior_answer) if part)


def conversation_reply(question: str) -> str:
    lowered = question.strip().lower().rstrip(".!? ")
    if lowered in {"thanks", "thank you", "thx"}:
        return "You're welcome. Ask me anything about the documents in this chat."
    if lowered in {"bye", "goodbye"}:
        return "Goodbye. I'll be here when you need to search your documents."
    if lowered in {"who are you", "what can you do"}:
        return "I'm SM Digital's document assistant. I can search and answer questions using files uploaded to this chat."
    if lowered in {"okay", "ok", "got it", "makes sense", "understood", "cool", "nice"}:
        return "Okay. Ask me anything about the documents in this chat."
    return "Hi! I can answer questions using the documents uploaded to this chat."
