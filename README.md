# Support Agent with Google ADK

A governed customer-support agent built in Python around a **framework-independent policy boundary** that runs before either a deterministic baseline or a **Google ADK `Workflow`** executes.

> **30-Second Interview Pitch:**
> Most LLM agent demos wire raw user input straight into a prompt and trust the model to pick the right tool. This project flips that design: validation, PII/secret redaction, routing, capability authorization, and state transitions all live in a deterministic core *outside* the agent framework. Both the zero-LLM baseline and the Google ADK multi-agent workflow share that exact same gate—so ambiguous tickets escalate with zero model calls, unauthorized tool requests fail fast with `PermissionError`, and raw secrets never cross into a model request.

---

## End-to-End Request Flow

1. **Ingress (`intake.py`)** — Validate ticket ID and length bounds (1–10,000 chars); redact emails (`[email]`) and `api_key=` tokens (`[redacted]`).
2. **Decision (`routing.py`)** — Score distinct whole-word keywords (`billing`, `access`, `platform`); fail closed to `"human"` on ties or unknown topics; authorize tools via an explicit allowlist.
3. **Lifecycle (`handoff.py`)** — Track the ticket through an immutable state machine (`received` → `routed` → `answered` | `escalated`) that retains the actual draft reply or escalation reason.
4. **Execution & Export (`support.py`, `adk_adapter.py`, `main.py`)** — Run the shared `prepare_support()` gate, then either store authored guidance directly (baseline) or execute a 2-agent Google ADK `Workflow` (`triage` → `specialist`), and export `support.json` + HTML-escaped `index.html`.

---

## How to Walk an Interviewer Through the 4 Stages

### Stage 1 — Trust Boundary & Redaction (`intake.py`)
* **What it does:** `ticket(raw)` validates structure (`id`, 1–10,000 char `text`) and strips emails and `api_key=` secrets before any session or model call exists.
* **Why it matters:** Once a secret enters an LLM context window, it leaks into provider logs, session state, and exported reports. Replacing values with typed placeholders (`[email]`, `[redacted]`) preserves ticket intent without exposing sensitive data.
* **Key detail to mention:** Validation errors report *which rule failed*, never the raw input—preventing secrets in oversized payloads from leaking into crash logs.

### Stage 2 — Separating Routing from Authorization (`routing.py`)
* **What it does:** `route(text)` counts **distinct whole-word matches** per domain (`billing`, `access`, `platform`) and requires a unique positive winner. `authorize(specialist, tool)` checks a strict per-specialist read allowlist (`read_invoice`, `read_account`, `read_status`).
* **Why it matters:** Classification is *intent*; authorization is *permission*. A domain label never grants access to every tool.
* **Key details to mention:**
  * Converting tokens to a `set` prevents keyword stuffing (`"invoice invoice invoice login"` still ties 1–1 and escalates to `"human"`).
  * Whole-word regex (`\b\w+\b`) prevents substring bugs (`"repayment"` does not match `"payment"`).
  * `"human"` has zero automated tool permissions.
  * Policy dictionaries (`SPECIALIST_KEYWORDS`, `CAPABILITY_ALLOWLIST`) are decoupled from the scoring logic.

### Stage 3 — Immutable Handoff State Machine (`handoff.py`)
* **What it does:** `begin(ticket)` and `transition(session, event, payload)` enforce legal lifecycle transitions:
  * `received` + `classify` → `routed`
  * `routed` + `respond` → `answered` *(blocked if `route == "human"` or reply is empty)*
  * `routed` + `escalate` → `escalated` *(stores custom reason or `"Human review required"`)*
  * `answered` / `escalated` → terminal *(any further event raises `ValueError`)*
* **Why it matters:** Prevents skipping classification, auto-answering human-routed tickets, or mutating finalized states.
* **Key detail to mention:** Every transition returns a **new dictionary with a copied `history` list**. If a transition raises `ValueError`, the caller's prior session object is guaranteed untouched. The state also retains the actual `response` draft—not just an audit log—so exported artifacts always match verified state.

### Stage 4 — Shared Policy Boundary & Google ADK Integration (`support.py`, `adk_adapter.py`, `main.py`)
* **What it does:**
  * `prepare_support()` composes Stages 1–3, checks `authorize()`, and loads authored local guidance (`billing-receipts`, `access-recovery`, `platform-status`).
  * `support_ticket()` runs the deterministic baseline (0 model calls).
  * `run_adk()` runs the same `prepare_support()` gate first, short-circuits immediately on escalation *before* importing `google.adk`, and otherwise executes a Google ADK `Workflow` with two `LlmAgent` nodes:
    * `triage` (`output_key="route"`) → `specialist` (`output_key="response"`, reading `{route}` from session state).
  * `export_support()` writes `support.json` and an `html.escape()`-sanitized `index.html` review page.
* **Key detail to mention (Provider Injection):** By default, `run_adk()` injects `FixtureSupportLlm` (a custom `BaseLlm` subclass) that runs through the real ADK `Workflow` and `InMemoryRunner` while logging every outgoing `LlmRequest` into `model_requests`. Tests inspect `model_requests` directly to prove raw emails and API keys never crossed the model boundary. Passing `--adk --model <name>` swaps in a live provider with zero workflow changes.

---

## Common Interview Follow-Ups (Short Answers)

* **If we replace the keyword router with an LLM later, can we remove `authorize()`?**
  No. An LLM classifier can still hallucinate tool names or be prompt-injected. Deterministic allowlists remain mandatory at the execution boundary.
* **What would it take to add a write capability (e.g., `issue_refund`)?**
  Authenticated user identity, idempotency keys, policy/amount thresholds, human-in-the-loop approval, and an immutable audit log—not just a keyword route.
* **Is the regex redactor production-ready DLP?**
  No—it is a baseline guardrail for two known patterns. Production requires a dedicated ingress privacy layer (secret scanners, NER/PII detection, and strict log retention).
* **What do the fixture ADK tests prove?**
  They prove graph wiring, state propagation (`route` → `response`), serialization, and redaction boundaries—not live LLM answer quality. All replies remain drafts for review.

---

## Project Layout

| File | Responsibility |
| :--- | :--- |
| `intake.py` | Input validation & email/API-key redaction |
| `routing.py` | Distinct-word router & specialist tool allowlists |
| `handoff.py` | Immutable finite state machine & response retention |
| `support.py` | Shared `prepare_support()` gate, baseline runner, JSON/HTML export |
| `adk_adapter.py` | Event normalization & Google ADK `Workflow` + `FixtureSupportLlm` |
| `main.py` | CLI entrypoint (`baseline`, `adk` fixture, or live `--model`) |
| `fixtures/ticket.json` | Sample ticket with both email and API key for quick testing |
| `tests/` | Unit & integration tests covering all 4 stages |

---

## Quickstart

```bash
# 1. Activate environment & install Google ADK
python3 -m venv .venv
source .venv/bin/activate
pip install google-adk

# 2. Run all tests (Stages 1–4 + ADK boundary tests)
python3 -m unittest discover -s tests -v

# 3. Run deterministic baseline
python3 main.py --ticket fixtures/ticket.json --out support-output

# 4. Run Google ADK Workflow (deterministic fixture model, no API key needed)
python3 main.py --ticket fixtures/ticket.json --out support-output-adk --adk

# 5. Optional: Run with a live Gemini model
export GOOGLE_API_KEY="your-api-key"
python3 main.py --ticket fixtures/ticket.json --out support-output-live --adk --model gemini-2.5-flash
```