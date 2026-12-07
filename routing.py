import re
from typing import Final

HUMAN_ESCALATION: Final[str] = "human"

WORD_TOKEN_PATTERN = re.compile(r"\b\w+\b")

# Policy inputs kept separate from scoring and authorization logic
SPECIALIST_KEYWORDS: Final[dict[str, frozenset[str]]] = {
    "billing": frozenset({"invoice", "refund", "payment"}),
    "access": frozenset({"password", "login", "account"}),
    "platform": frozenset({"outage", "latency", "error"}),
}

CAPABILITY_ALLOWLIST: Final[dict[str, frozenset[str]]] = {
    "billing": frozenset({"read_invoice"}),
    "access": frozenset({"read_account"}),
    "platform": frozenset({"read_status"}),
}


def _extract_tokens(text: str) -> set[str]:
    return set(WORD_TOKEN_PATTERN.findall(text.lower()))


def route(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        return HUMAN_ESCALATION

    tokens = _extract_tokens(text)
    scores: dict[str, int] = {
        specialist: len(tokens & keywords)
        for specialist, keywords in SPECIALIST_KEYWORDS.items()
    }

    best_score = max(scores.values(), default=0)
    if best_score == 0:
        return HUMAN_ESCALATION

    winners = [
        specialist for specialist, score in scores.items() if score == best_score
    ]
    if len(winners) != 1:
        return HUMAN_ESCALATION

    return winners[0]


def authorize(specialist: str, tool: str) -> bool:
    if not isinstance(specialist, str) or not isinstance(tool, str):
        return False

    allowed_tools = CAPABILITY_ALLOWLIST.get(specialist)
    if not allowed_tools:
        return False

    return tool in allowed_tools