"""Read-only example workflow: read a document and cite term matches."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import DISCLAIMER, __version__
from .tools import build_registry

DEFAULT_TERMS = ["confidential", "indemnity", "termination", "governing law"]


def review_document(
    document: str | Path,
    terms: list[str] | None = None,
    *,
    audit_log_path: str | Path | None = None,
    root: str | Path | None = None,
    actor: str = "local-user",
) -> dict[str, Any]:
    """Run ``documents.read`` then ``documents.find_terms`` and return a report.

    The workflow never writes to the source document. If ``audit_log_path`` is
    given, both tool calls are recorded in the hash-chained audit log.
    """
    search_terms = [term for term in (terms or DEFAULT_TERMS) if term and term.strip()]
    search_terms = search_terms or DEFAULT_TERMS
    registry = build_registry(audit_log_path=audit_log_path, root=root)
    read_call = registry.call("documents.read", {"path": str(document)}, actor=actor)
    steps: list[dict[str, Any]] = [
        {"tool": "documents.read", "ok": read_call["ok"], "error": read_call.get("error")}
    ]
    report: dict[str, Any] = {
        "workflow": "document_term_review",
        "workflow_version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "read_only": True,
        "document": {"path": str(document)},
        "terms": search_terms,
        "steps": steps,
        "disclaimer": DISCLAIMER,
        "audit_log": None if audit_log_path is None else str(audit_log_path),
        "term_matches": None,
    }

    if not read_call["ok"]:
        report["ok"] = False
        report["error"] = read_call["error"]
        return report

    result = read_call["result"]
    report["document"].update(
        {
            "path": result["path"],
            "sha256": result["sha256"],
            "chars": result["chars"],
            "truncated": result["truncated"],
        }
    )

    find_call = registry.call(
        "documents.find_terms",
        {"path": str(document), "terms": search_terms or [" "], "context_chars": 80},
        actor=actor,
    )
    steps.append(
        {"tool": "documents.find_terms", "ok": find_call["ok"], "error": find_call.get("error")}
    )
    report["ok"] = find_call["ok"]
    if not find_call["ok"]:
        report["error"] = find_call["error"]
        return report

    found = find_call["result"]
    report["term_matches"] = {
        "match_count": found["match_count"],
        "truncated_matches": found["truncated_matches"],
        "matches": found["matches"],
    }
    return report
