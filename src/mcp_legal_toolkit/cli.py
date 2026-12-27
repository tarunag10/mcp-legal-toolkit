"""Command-line interface: ``python -m mcp_legal_toolkit``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .audit import AuditLog
from .tools import build_registry
from .workflows import review_document


def _emit(payload: Any, stream: Any = None) -> None:
    target = stream or sys.stdout
    json.dump(payload, target, indent=2, sort_keys=False, ensure_ascii=False)
    target.write("\n")


def _parse_object(raw: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise argparse.ArgumentTypeError(f"--args must be valid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("--args must be a JSON object, e.g. '{\"path\": \"a.txt\"}'")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-legal-toolkit",
        description="MCP-style read-only tools and examples for local legal workflows.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list-tools", help="print MCP-style tool specs as JSON")

    call = sub.add_parser("call", help="validate and call one tool")
    call.add_argument("tool", help="tool name, e.g. documents.read")
    call.add_argument("--args", type=_parse_object, default={}, help="JSON object of arguments")
    call.add_argument("--root", help="restrict file paths to this directory")
    call.add_argument("--audit-log", help="append hash-chained audit entries to this JSONL file")
    call.add_argument("--approved", action="store_true", help="human approval for non-read-only tools")
    call.add_argument("--actor", default="local-user", help="name recorded in the audit log")

    workflow = sub.add_parser("workflow", help="example workflows")
    workflow.add_argument("workflow_name", choices=["review-document"])
    workflow.add_argument("document", help="path to a plain-text document")
    workflow.add_argument(
        "--term",
        action="append",
        dest="terms",
        help="term to cite (repeatable); defaults to confidential, indemnity, termination, governing law",
    )
    workflow.add_argument("--root", help="restrict file paths to this directory")
    workflow.add_argument("--audit-log", help="append hash-chained audit entries to this JSONL file")
    workflow.add_argument("--actor", default="local-user", help="name recorded in the audit log")

    audit = sub.add_parser("audit-verify", help="verify a hash-chained audit log")
    audit.add_argument("path", help="path to the JSONL audit log")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "list-tools":
        registry = build_registry()
        _emit({"ok": True, "tools": registry.list_tools()})
        return 0

    if args.command == "call":
        registry = build_registry(audit_log_path=args.audit_log, root=args.root)
        envelope = registry.call(
            args.tool, args.args, approved=args.approved, actor=args.actor
        )
        _emit(envelope)
        return 0 if envelope["ok"] else 2

    if args.command == "workflow":
        report = review_document(
            args.document,
            args.terms,
            audit_log_path=args.audit_log,
            root=args.root,
            actor=args.actor,
        )
        _emit(report)
        return 0 if report["ok"] else 2

    if args.command == "audit-verify":
        result = AuditLog(Path(args.path)).verify()
        _emit(result)
        return 0 if result["ok"] else 1

    parser.error(f"unknown command {args.command!r}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
