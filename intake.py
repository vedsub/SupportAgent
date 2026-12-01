import re
from typing import Any

MAX_TEXT_LENGTH = 10_000

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
API_KEY_PATTERN = re.compile(r"(?i)(\bapi[_-]?key\s*=\s*)([^\s,;]+)")


def _redact(text: str) -> str:
    cleaned = EMAIL_PATTERN.sub("[email]", text)
    cleaned = API_KEY_PATTERN.sub(r"\1[redacted]", cleaned)
    return cleaned


def ticket(raw: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Ticket payload must be a dictionary.")

    raw_id = raw.get("id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise ValueError("Ticket id must be a non-empty string.")

    raw_text = raw.get("text")
    if not isinstance(raw_text, str):
        raise ValueError("Ticket text must be a string.")

    stripped_text = raw_text.strip()
    if not stripped_text:
        raise ValueError("Ticket text must not be empty.")

    if len(stripped_text) > MAX_TEXT_LENGTH:
        raise ValueError(
            f"Ticket text exceeds maximum length of {MAX_TEXT_LENGTH} characters."
        )

    cleaned_text = _redact(stripped_text)

    return {
        "id": raw_id.strip(),
        "text": cleaned_text,
        "input_length": len(stripped_text),
        "redacted": cleaned_text != stripped_text,
    }