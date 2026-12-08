from typing import Any, Final

from intake import ticket as validate_ticket
from routing import HUMAN_ESCALATION, route as route_ticket

STATE_RECEIVED: Final[str] = "received"
STATE_ROUTED: Final[str] = "routed"
STATE_ANSWERED: Final[str] = "answered"
STATE_ESCALATED: Final[str] = "escalated"

TERMINAL_STATES: Final[frozenset[str]] = frozenset(
    {STATE_ANSWERED, STATE_ESCALATED}
)

DEFAULT_ESCALATION_REASON: Final[str] = "Human review required"


def begin(ticket: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(ticket, dict):
        raise ValueError("Ticket must be a dictionary.")

    if "text" in ticket:
        cleaned = validate_ticket(ticket)
        ticket_id = cleaned["id"]
        ticket_text: str | None = cleaned["text"]
    else:
        raw_id = ticket.get("id", ticket.get("ticket_id"))
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError("Ticket id must be a non-empty string.")
        ticket_id = raw_id.strip()
        ticket_text = None

    session: dict[str, Any] = {
        "ticket_id": ticket_id,
        "state": STATE_RECEIVED,
        "route": None,
        "history": [],
        "response": None,
        "escalation_reason": None,
    }
    if ticket_text is not None:
        session["text"] = ticket_text

    return session


def _copy_session(session: dict[str, Any]) -> dict[str, Any]:
    copied = dict(session)
    copied["history"] = [dict(entry) for entry in session["history"]]
    return copied


def _extract_text_payload(payload: Any, fallback: str | None = None) -> str | None:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        for key in ("text", "response", "reason", "escalation_reason"):
            value = payload.get(key)
            if isinstance(value, str):
                return value
    return fallback


def transition(
    session: dict[str, Any],
    event: str,
    payload: Any = None,
) -> dict[str, Any]:
    if not isinstance(session, dict):
        raise ValueError("Session must be a dictionary.")
    if "state" not in session or "history" not in session or not isinstance(
        session["history"], list
    ):
        raise ValueError("Session is missing required state or history fields.")

    current_state = session["state"]

    if current_state in TERMINAL_STATES:
        raise ValueError(
            f"Cannot apply event '{event}' to terminal state '{current_state}'."
        )

    if event == "classify":
        if current_state != STATE_RECEIVED:
            raise ValueError(
                f"Event 'classify' is only valid from '{STATE_RECEIVED}', not '{current_state}'."
            )

        text = _extract_text_payload(payload, fallback=session.get("text"))
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Classification requires non-empty ticket text.")

        selected_route = route_ticket(text)
        next_session = _copy_session(session)
        next_session["route"] = selected_route
        next_session["state"] = STATE_ROUTED
        next_session["history"].append(
            {"event": event, "state": STATE_ROUTED}
        )
        return next_session

    if event == "respond":
        if current_state != STATE_ROUTED:
            raise ValueError(
                f"Event 'respond' requires state '{STATE_ROUTED}', not '{current_state}'."
            )
        if not session.get("route") or session["route"] == HUMAN_ESCALATION:
            raise ValueError(
                "Cannot automatically respond to a ticket routed to human review."
            )

        raw_reply = _extract_text_payload(payload)
        if not isinstance(raw_reply, str) or not raw_reply.strip():
            raise ValueError("Respond event requires non-empty response text.")

        next_session = _copy_session(session)
        next_session["response"] = raw_reply.strip()
        next_session["state"] = STATE_ANSWERED
        next_session["history"].append(
            {"event": event, "state": STATE_ANSWERED}
        )
        return next_session

    if event == "escalate":
        if current_state != STATE_ROUTED:
            raise ValueError(
                f"Event 'escalate' requires state '{STATE_ROUTED}', not '{current_state}'."
            )

        raw_reason = _extract_text_payload(payload)
        reason = (
            raw_reason.strip()
            if isinstance(raw_reason, str) and raw_reason.strip()
            else DEFAULT_ESCALATION_REASON
        )

        next_session = _copy_session(session)
        next_session["escalation_reason"] = reason
        next_session["state"] = STATE_ESCALATED
        next_session["history"].append(
            {"event": event, "state": STATE_ESCALATED}
        )
        return next_session

    raise ValueError(f"Unknown transition event: '{event}'.")