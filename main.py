import argparse
import json
from pathlib import Path

from adk_adapter import run_adk
from support import export_support, support_ticket


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the governed support agent (deterministic baseline or Google ADK)."
    )
    parser.add_argument(
        "--ticket",
        required=True,
        help="Path to the input ticket JSON file.",
    )
    parser.add_argument(
        "--out",
        default="support-output",
        help="Directory to write support.json and index.html.",
    )
    parser.add_argument(
        "--tool",
        default=None,
        help="Optional explicit read capability to request.",
    )
    parser.add_argument(
        "--adk",
        action="store_true",
        help="Run the Google ADK Workflow path instead of the deterministic baseline.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional live ADK model name (requires --adk and provider credentials).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    raw_ticket = json.loads(Path(args.ticket).read_text(encoding="utf-8"))

    if args.adk:
        result = run_adk(raw_ticket, requested_tool=args.tool, model=args.model)
    else:
        result = support_ticket(raw_ticket, requested_tool=args.tool)

    paths = export_support(result, args.out)
    print(json.dumps({"state": result["session"]["state"], "method": result["method"], "outputs": paths}, indent=2))


if __name__ == "__main__":
    main()