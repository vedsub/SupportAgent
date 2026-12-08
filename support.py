import html
import json
from pathlib import Path
from typing import Any, Final

from handoff import STATE_ESCALATED, begin, transition
from intake import ticket as validate_ticket
from routing import CAPABILITY_ALLOWLIST, authorize

KNOWLEDGE: Final[dict[str, dict[str, str]]] = {
    "billing": {
        "source_id": "billing-receipts",
        "text": "Verify the invoice reference on the billing receipt and check payment settlement status before issuing a refund request.",
    },
    "access": {
        "source_id": "access-recovery",
        "text": "Direct the user to complete password reset verification and confirm account lock status before restoring login access.",
    },
    "platform": {
        "source_id": "platform-status",
        "text": "Check the active service status page for ongoing outage or latency incidents and share the current incident reference.",
    },
}

DEFAULT_TOOLS: Final[dict[str, str]] = {
    specialist: next(iter(sorted(tools)))
    for specialist, tools in CAPABILITY_ALLOWLIST.items()
}


def prepare_support(
    raw_ticket: dict[str, Any],
    requested_tool: str | None = None,
) -> dict[str, Any]:
    cleaned = validate_ticket(raw_ticket)
    session = begin(cleaned)
    routed_session = transition(session, "classify", cleaned["text"])
    specialist = routed_session["route"]

    if specialist not in KNOWLEDGE:
        escalated_session = transition(
            routed_session,
            "escalate",
            "Ambiguous or unsupported ticket route requires human review.",
        )
        return {
            "ticket": cleaned,
            "session": escalated_session,
            "tool": None,
            "evidence": None,
        }

    selected_tool = requested_tool if requested_tool is not None else DEFAULT_TOOLS[specialist]
    if not authorize(specialist, selected_tool):
        raise PermissionError(
            f"Specialist '{specialist}' is not authorized to use tool '{selected_tool}'."
        )

    record = KNOWLEDGE[specialist]
    evidence = {
        "source_id": record["source_id"],
        "text": record["text"],
    }

    return {
        "ticket": cleaned,
        "session": routed_session,
        "tool": selected_tool,
        "evidence": evidence,
    }


def support_ticket(
    raw_ticket: dict[str, Any],
    requested_tool: str | None = None,
) -> dict[str, Any]:
    prepared = prepare_support(raw_ticket, requested_tool=requested_tool)
    session = prepared["session"]

    if session["state"] != STATE_ESCALATED and prepared["evidence"] is not None:
        session = transition(session, "respond", prepared["evidence"]["text"])

    return {
        **prepared,
        "session": session,
        "method": "deterministic-baseline",
    }


def _render_review_html(result: dict[str, Any]) -> str:
    ticket_data = result.get("ticket", {})
    session = result.get("session", {})
    evidence = result.get("evidence") or {}
    history = session.get("history", [])

    def esc(value: Any) -> str:
        return html.escape(str(value if value is not None else ""))

    history_rows = "".join(
        f"<li><strong>{esc(item.get('event'))}</strong> &rarr; {esc(item.get('state'))}</li>"
        for item in history
    )

    outcome_label = "Draft Response" if session.get("response") else "Escalation Reason"
    outcome_text = session.get("response") or session.get("escalation_reason") or ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Support Review - {esc(ticket_data.get("id"))}</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 780px; margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }}
    .card {{ border: 1px solid #d0d7de; border-radius: 8px; padding: 1rem 1.25rem; margin-bottom: 1rem; }}
    .meta {{ color: #57606a; font-size: 0.9rem; }}
    pre {{ background: #f6f8fa; padding: 0.75rem; border-radius: 6px; overflow-x: auto; }}
  </style>
</head>
<body>
  <h1>Support Ticket Review</h1>
  <p class="meta">Ticket ID: <strong>{esc(ticket_data.get("id"))}</strong> | Method: <strong>{esc(result.get("method"))}</strong> | State: <strong>{esc(session.get("state"))}</strong></p>

  <div class="card">
    <h2>Redacted Ticket</h2>
    <pre>{esc(ticket_data.get("text"))}</pre>
  </div>

  <div class="card">
    <h2>Routing &amp; Capability</h2>
    <p><strong>Route:</strong> {esc(session.get("route"))}</p>
    <p><strong>Selected Capability:</strong> {esc(result.get("tool") or "none")}</p>
    <p><strong>Source ID:</strong> {esc(evidence.get("source_id") or "none")}</p>
    <p><strong>Source Guidance:</strong> {esc(evidence.get("text") or "none")}</p>
  </div>

  <div class="card">
    <h2>{outcome_label}</h2>
    <p>{esc(outcome_text)}</p>
  </div>

  <div class="card">
    <h2>State History</h2>
    <ol>{history_rows}</ol>
  </div>
</body>
</html>
"""


def export_support(result: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    json_path = target_dir / "support.json"
    html_path = target_dir / "index.html"

    json_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    html_path.write_text(_render_review_html(result), encoding="utf-8")

    return {
        "json": str(json_path),
        "html": str(html_path),
    }