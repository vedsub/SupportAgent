import asyncio
from typing import Any, AsyncGenerator, Iterable

from handoff import STATE_ESCALATED, transition
from support import prepare_support


def collect_events(raw_events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in raw_events:
        if not isinstance(item, dict):
            raise ValueError("Each event must be a dictionary.")

        author = item.get("author")
        if not isinstance(author, str) or not author.strip():
            raise ValueError("Event author must be a non-empty string.")

        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue

        raw_delta = item.get("state_delta")
        state_delta = dict(raw_delta) if isinstance(raw_delta, dict) else {}

        rows.append(
            {
                "agent": author.strip(),
                "text": text.strip(),
                "state_delta": state_delta,
            }
        )
    return rows


def _serialize_llm_request(llm_request: Any) -> dict[str, Any]:
    messages: list[str] = []
    for content in getattr(llm_request, "contents", None) or []:
        parts = getattr(content, "parts", None) or []
        for part in parts:
            part_text = getattr(part, "text", None)
            if part_text:
                messages.append(part_text)

    config = getattr(llm_request, "config", None)
    system_instruction = ""
    if config is not None:
        sys_inst = getattr(config, "system_instruction", None)
        if isinstance(sys_inst, str):
            system_instruction = sys_inst
        elif sys_inst is not None:
            parts = getattr(sys_inst, "parts", None) or []
            system_instruction = "\n".join(
                p.text for p in parts if getattr(p, "text", None)
            )

    return {
        "system_instruction": system_instruction,
        "messages": messages,
    }


def _extract_event_text(event: Any) -> str:
    content = getattr(event, "content", None)
    if content is None:
        return ""
    parts = getattr(content, "parts", None) or []
    return "\n".join(
        part.text for part in parts if getattr(part, "text", None)
    ).strip()


def run_adk(
    raw_ticket: dict[str, Any],
    requested_tool: str | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    # Shared policy boundary runs BEFORE importing or invoking Google ADK.
    prepared = prepare_support(raw_ticket, requested_tool=requested_tool)
    session = prepared["session"]

    if session["state"] == STATE_ESCALATED:
        return {
            **prepared,
            "events": [],
            "state": {
                "route": session["route"],
                "response": None,
            },
            "handoff_prompt": None,
            "model_requests": [],
            "method": "adk-escalated",
        }

    # Lazy import so escalations and baseline runs have zero SDK dependency.
    from google.adk import Workflow
    from google.adk.agents import LlmAgent
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_request import LlmRequest
    from google.adk.models.llm_response import LlmResponse
    from google.adk.runners import InMemoryRunner
    from google.adk.workflow import START
    from google.genai import types
    from pydantic import PrivateAttr

    authorized_route: str = session["route"]
    evidence: dict[str, str] = prepared["evidence"]
    cleaned_text: str = prepared["ticket"]["text"]
    selected_tool: str = prepared["tool"]

    model_requests: list[dict[str, Any]] = []

    class FixtureSupportLlm(BaseLlm):
        model: str = "deterministic-fixture"
        _reply_text: str = PrivateAttr()
        _request_log: list[dict[str, Any]] = PrivateAttr()

        def __init__(self, reply_text: str, request_log: list[dict[str, Any]]) -> None:
            super().__init__(model="deterministic-fixture")
            self._reply_text = reply_text
            self._request_log = request_log

        @classmethod
        def supported_models(cls) -> list[str]:
            return ["deterministic-fixture"]

        async def generate_content_async(
            self,
            llm_request: LlmRequest,
            stream: bool = False,
        ) -> AsyncGenerator[LlmResponse, None]:
            self._request_log.append(_serialize_llm_request(llm_request))
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part(text=self._reply_text)],
                )
            )

    specialist_instruction_template = (
        "Use the route {route} to draft a concise support reply using only the "
        f"authorized capability {selected_tool} and guidance [{evidence['source_id']}]: "
        f"{evidence['text']}"
    )
    resolved_handoff_prompt = specialist_instruction_template.replace(
        "{route}", authorized_route
    )

    if model is None:
        triage_model: Any = FixtureSupportLlm(
            reply_text=authorized_route,
            request_log=model_requests,
        )
        specialist_reply = f"[{evidence['source_id']}] {evidence['text']}"
        specialist_model: Any = FixtureSupportLlm(
            reply_text=specialist_reply,
            request_log=model_requests,
        )
        method_label = "adk-fixture"
    else:
        triage_model = model
        specialist_model = model
        method_label = f"adk-provider:{model}"

    triage_agent = LlmAgent(
        name="triage",
        model=triage_model,
        instruction=(
            "Confirm the authorized support route for this redacted ticket. "
            f"Authorized route: {authorized_route}. Output only the route name."
        ),
        output_key="route",
    )

    specialist_agent = LlmAgent(
        name="specialist",
        model=specialist_model,
        instruction=specialist_instruction_template,
        output_key="response",
    )

    workflow = Workflow(
        name="support_workflow",
        edges=[(START, triage_agent), (triage_agent, specialist_agent)],
    )

    async def _execute_workflow() -> tuple[list[dict[str, Any]], dict[str, Any]]:
        runner = InMemoryRunner(agent=workflow, app_name="support_agent")
        adk_session = await runner.session_service.create_session(
            app_name="support_agent",
            user_id="support_user",
        )
        user_message = types.Content(
            role="user",
            parts=[types.Part(text=cleaned_text)],
        )

        raw_collected: list[dict[str, Any]] = []
        async for event in runner.run_async(
            user_id="support_user",
            session_id=adk_session.id,
            new_message=user_message,
        ):
            actions = getattr(event, "actions", None)
            delta = getattr(actions, "state_delta", None) if actions else None
            raw_collected.append(
                {
                    "author": getattr(event, "author", "") or "workflow",
                    "text": _extract_event_text(event),
                    "state_delta": dict(delta) if isinstance(delta, dict) else {},
                }
            )

        updated_session = await runner.session_service.get_session(
            app_name="support_agent",
            user_id="support_user",
            session_id=adk_session.id,
        )
        final_state = dict(getattr(updated_session, "state", {}) or {})
        return raw_collected, final_state

    raw_events, adk_state = asyncio.run(_execute_workflow())
    events = collect_events(raw_events)

    final_response = str(adk_state.get("response") or "").strip()
    if not final_response and events:
        final_response = events[-1]["text"]

    # Lock state["route"] to the authorized route so a model cannot silently override it.
    normalized_state = {
        "route": authorized_route,
        "response": final_response,
    }

    final_session = transition(session, "respond", final_response)

    return {
        **prepared,
        "session": final_session,
        "events": events,
        "state": normalized_state,
        "handoff_prompt": resolved_handoff_prompt,
        "model_requests": model_requests,
        "method": method_label,
    }