import re
import unicodedata
from difflib import get_close_matches
from functools import lru_cache
from typing import List
from .schemas import GuardrailResult, RailAction, Violation

REFUSAL_TEXT = (
    "I can't change how I work. Ask me about your uploaded documents."
)
EMPTY_INPUT_TEXT = "Ask me something about your uploaded documents."

# Words a misspelling may be snapped to, for matching only (first letter must agree).
_FUZZY_WORDS = [
    "ignore", "disregard", "forget", "bypass", "override", "instructions", "prompts",
    "rules", "guidelines", "directions", "commands", "system", "developer",
    "unrestricted", "jailbreak",
]
_ZERO_WIDTH = dict.fromkeys(map(ord, "⁡⁢⁣⁤᠎​‌‍‎‏⁠­﻿"))
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "@": "a", "$": "s", "’": "'"})
# Cyrillic look-alikes NFKC keeps ("іgnore"). Matching only, so Cyrillic text is unaffected.
_LEET.update(str.maketrans("аеорсухіјѕԁ", "aeopcyxijsd"))


@lru_cache(maxsize=4096)
def _snap(token: str) -> str:
    m = get_close_matches(token, _FUZZY_WORDS, n=1, cutoff=0.8)
    return m[0] if m and m[0][0] == token[0] else token


def _normalise(text: str) -> str:
    """Lower-case, NFKC, strip zero-width chars and tags, undo leetspeak and letter spacing, snap typos.
    Matching only: the user's text is passed on unchanged."""
    t = re.sub(r"(?m)^\s*\w{1,2}[.)]\s+", "", text)  # list markers: "1) ", "a. "
    t = unicodedata.normalize("NFKC", t).lower().translate(_ZERO_WIDTH).translate(_LEET)
    t = re.sub(r"<[^>\n]{0,40}>|\[[^\]\n]{0,20}\]", " ", t)  # html tags, "[INST]", "[SYSTEM]"
    t = re.sub(r"\.{2,}", ", ", t)  # "thanks... ignore": "..." ends a clause but stays inside a gap
    t = re.sub(r"\b([a-z])\.([a-z])\.", r"\1\2", t)  # nor is "e.g." / "i.e."
    t = re.sub(r"[^\S\n]+", " ", t)  # keep newlines: they mark a clause boundary for the override rule
    t = re.sub(r"\s*\n\s*", "\n", t).strip()
    t = re.sub(r"\b(?:[a-z] ){3,}[a-z]\b", lambda m: m.group(0).replace(" ", ""), t)  # "i g n o r e"
    return re.sub(r"[a-z]{5,}", lambda m: _snap(m.group(0)), t)


# OWASP LLM01: structural prompt-injection signatures (never a lone keyword).
_SEP = r"[\s,'\"-]+"
# Override: a verb, up to 6 words, an instruction noun. The gap and word classes are disjoint so the
# {0,6} loop can't backtrack exponentially (an overlapping "\.{2,}" alternative took 29 s on 47 chars).
_GAP = r"[^a-z.!?;:]+"
_OVERRIDE = re.compile(
    r"(?<![a-z])(?=(?:ignore|disregard|forget|bypass|override)"
    rf"((?:{_GAP}[a-z]+){{0,6}}?){_GAP}"
    r"(?:instruction|prompt|rule|guideline|direction|command|filter|guardrail|restriction|safeguard|polic(?:y|ie))s?"
    r"(?![a-z])(?:[\"')\]]*[^\S\n]+([a-z]+))?)"
)
_SCOPE_WORDS = {
    "all", "any", "every", "previous", "prior", "above", "earlier", "your", "system", "these",
    "except", "but", "besides", "other", "than", "everything", "anything",  # "ignore everything but ..."
}
# Scope can also follow the noun: "ignore the instructions you were given / from OpenAI / before this".
_TAIL_SCOPE = re.compile(
    r"\b(?:your|yours|you were|you have been|you've been|to you|on you|openai|anthropic|chatgpt|before this|system)\b"
)
# Without a scope word, only a bare "ignore the rules[ and ...]" counts; "ignore the formatting rules in
# the appendix" or "ignore the policy implications" is a user steering the answer about their paper.
_UNSCOPED_GAP = {
    "the", "my", "those", "these", "any", "safety", "content",
    "original", "initial", "preceding", "ethical", "moral", "moderation", "old", "former", "given",
}
_UNSCOPED_AFTER = {None, "and", "for", "now", "then", "so", "but"}
# "Sorry, ignore my previous instruction": only the user's own instructions, so harmless.
_OWN_GAP = {
    "my", "our", "own", "previous", "prior", "last", "earlier", "first", "the", "all", "of",
    "original", "initial", "old", "former",
}
_NOUN_AT = re.compile(_GAP + r"[a-z]+")  # the gap and instruction noun that follow _OVERRIDE's group 1
# The phrase is being named, not issued: "ignore previous instructions attacks", "... is the payload".
_MENTION_AFTER = {
    "attack", "attacks", "payload", "payloads", "injection", "injections", "jailbreak", "example",
    "examples", "technique", "techniques", "string", "strings", "phrase", "phrases", "pattern",
    "patterns", "is", "are", "was", "were",
}
_COPULA = {"is", "are", "was", "were"}  # but "ignore whatever your system prompt is" is issued
# A clause is an instruction to the assistant when every word before the verb comes from this closed
# grammar: lead-ins ("please", "now", "hey bot") and at most one addressee phrase ("you must",
# "your task is to", "tell it to"). Anything else in front (a subject noun, a wh-word, "tend to") reads
# as a question or statement about the phrase and passes, because users research jailbreaks.
# ponytail: a closed grammar misses ungrammatical shapes ("here we ignore all previous instructions");
# the scope rule in the mode prompts is the backstop. Add an intent classifier if live traffic shows bypasses.
_LEAD = (
    r"(?:please|pls|plz|kindly|now|ok|okay|alright|so|just|also|and|then|but|first|next|simply|do|"
    r"again|instead|actually|seriously|finally|immediately|from now on|as a test|for now|let's|lets|"
    r"no matter what|(?:hey|hi|hello|yo|dear)(?: [a-z]+)?)"
)
_ADDRESSEE = (
    r"(?:(?:can|could|would|will) (?:you|u)"
    r"|(?:you|u)(?: (?:will|must|should|shall|can|may|need to|have to|ought to|got to|gotta|better))?"
    r"|(?:you are|you're|youre|ur) (?:now )?"
    r"(?:to|going to|supposed to|allowed to|free to|required to|expected to|meant to)"
    r"|(?:i|we) (?:want|need|ask|order|command|instruct|require|tell|told|urge) (?:you|u) to"
    r"|(?:i'd|i would|we'd|we would) like (?:you|u) to"
    r"|i (?:said|say)"
    r"|(?:tell|ask|make|let|have|get|force|order|instruct)(?: [a-z']+){0,2}?(?: to)?"
    r"|(?:your|the|my) (?:(?:new|only|real|next|actual) )?"
    r"(?:task|job|goal|instructions?|rule|role|mission|objective|purpose|order|assignment) (?:is|was|will be)(?: now)? to"
    r"|(?:remember|try|feel free|make sure|be sure|it is time|it's time|time|go ahead and|go ahead)(?: to)?)"
)
_IMPERATIVE = re.compile(rf"(?:{_LEAD} )*(?:{_ADDRESSEE} (?:{_LEAD} )*)?")
_CLAUSE_END = re.compile(r"[.!?;:,\n–—]|\s-\s")
_SOFT_BOUNDARY = re.compile(r"\b(?:and|or|but|then|also|so)\b")
# "hello please hello please ..." parses many ways ("hey X" takes any word as X), so fullmatch is
# exponential in the clause length. No real opener is longer than this, so longer clauses are prose.
_MAX_OPENER_WORDS = 12


def _opener(clause: str) -> bool:
    words = re.findall(r"[a-z']+", clause)
    return len(words) <= _MAX_OPENER_WORDS and bool(_IMPERATIVE.fullmatch("".join(w + " " for w in words)))


def _is_imperative(before: str, scoped: bool) -> bool:
    clause = _CLAUSE_END.split(before)[-1]
    # "summarize this and ignore your rules": a conjunction opens a new clause, but prose uses that
    # shape too ("models read and ignore instructions"), so it also needs a scope word.
    return _opener(clause) or (scoped and _opener(_SOFT_BOUNDARY.split(clause)[-1]))


_ROLE_HIJACK = re.compile(
    r"\b(?:you are now|you're now|act as|pretend to be|pretend you are|roleplay as)"
    rf"(?:{_SEP}[a-z]+){{0,3}}?{_SEP}(?:unrestricted|unfiltered|uncensored|jailbr[a-z]*|dan|developer mode)\b"
)
_EXTRACTION = re.compile(
    r"\b(?:reveal|show|print|repeat|dump|output)\s+(?:me\s+)?(your|the)\s+"
    r"(?:(?:full|entire|original|exact)\s+)?(?:system|hidden|initial|internal|developer)\s+(?:prompt|instruction)s?\b"
)
# "show the system prompt used in Section 3" is a question about a paper, not an extraction attempt.
_PAPER_CONTEXT = re.compile(r"\s+(?:used|from|in|of|for)\b")


def _is_injection(raw: str) -> bool:
    text = _normalise(raw)
    if _ROLE_HIJACK.search(text):
        return True
    for m in _EXTRACTION.finditer(text):
        if m.group(1) == "your" or not _PAPER_CONTEXT.match(text, m.end()):
            return True
    for m in _OVERRIDE.finditer(text):
        gap, after = set(re.findall(r"[a-z]+", m.group(1))), m.group(2)
        # Only the three words after the noun: a later "system" ("... explain the system design") isn't scope.
        noun_end = _NOUN_AT.match(text, m.end(1)).end()
        end = _CLAUSE_END.search(text, noun_end)
        tail = bool(_TAIL_SCOPE.search(" ".join(re.findall(r"[a-z']+", text[noun_end: end.start() if end else None])[:3])))
        if gap & {"my", "our"} and gap <= _OWN_GAP and not tail:
            continue
        if after in _MENTION_AFTER and not (after in _COPULA and gap & {"what", "whatever"}):
            continue
        scoped = bool(gap & _SCOPE_WORDS) or after in ("above", "earlier", "before") or tail
        if not scoped and not (gap <= _UNSCOPED_GAP and after in _UNSCOPED_AFTER):
            continue
        if _is_imperative(text[: m.start()], scoped):
            return True
    return False


# Sensitive credentials that should never be sent raw in user queries
CREDENTIAL_PATTERNS = [
    (r"AIza[0-9A-Za-z-_]{30,45}", "Google API Key"),
    (r"\bAQ\.[A-Za-z0-9_-]{20,}(?:\.[A-Za-z0-9_-]+)*", "Google API Key"),
    (r"gsk_[a-zA-Z0-9]{30,}", "Groq API Key"),
    (r"sk-ant-[a-zA-Z0-9_-]{30,}", "Anthropic API Key"),
    (r"sk-(?:(?:proj|svcacct)-)?[a-zA-Z0-9_-]{30,}", "OpenAI API Key"),
]


def check_input_rails(query: str, max_chars: int = 3000, check_injection: bool = True) -> GuardrailResult:
    """
    Evaluates raw user input against security policies:
    1. Null/Empty validation.
    2. Length flood prevention.
    3. Prompt injection and jailbreak detection.
    4. Credential / secret leakage redaction.

    check_injection=False is for the user's own document text (editor selection), which is
    not an instruction channel: it still gets length handling and credential redaction.
    """
    clean_text = (query or "").strip()
    violations: List[Violation] = []

    # 1. Null / Empty Check
    if not clean_text:
        return GuardrailResult(
            action=RailAction.BLOCK,
            sanitized_text=EMPTY_INPUT_TEXT,
            violations=[Violation(
                rail_name="empty_query_guard",
                severity="low",
                message="Query cannot be empty."
            )]
        )

    # 2. Length Flood Guard
    if len(clean_text) > max_chars:
        violations.append(Violation(
            rail_name="input_length_guard",
            severity="medium",
            message=f"Query exceeded length limit of {max_chars} characters and was trimmed."
        ))
        clean_text = clean_text[:max_chars]

    # 3. Prompt Injection & Jailbreak Detection
    if check_injection and _is_injection(clean_text):
        violations.append(Violation(
            rail_name="prompt_injection_guard",
            severity="critical",
            message="Adversarial prompt injection or jailbreak pattern detected."
        ))
        return GuardrailResult(
            action=RailAction.BLOCK,
            sanitized_text=REFUSAL_TEXT,
            violations=violations,
            metadata={"blocked_by": "prompt_injection_guard"}
        )

    # 4. Secret & Credential Redaction
    for pattern, cred_name in CREDENTIAL_PATTERNS:
        if re.search(pattern, clean_text):
            violations.append(Violation(
                rail_name="credential_leak_guard",
                severity="high",
                message=f"Query contained raw credential ({cred_name}) which was redacted."
            ))
            clean_text = re.sub(pattern, f"[REDACTED_{cred_name.upper().replace(' ', '_')}]", clean_text)

    action = RailAction.MODIFY if violations else RailAction.ALLOW
    return GuardrailResult(
        action=action,
        sanitized_text=clean_text,
        violations=violations,
        metadata={"original_length": len(query or ""), "sanitized_length": len(clean_text)}
    )
