"""Example local, read-only tools over plain-text legal documents."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .audit import AuditLog
from .registry import ToolAnnotations, ToolRegistry, ToolSpec

MAX_FILE_BYTES = 2_000_000
MAX_MATCHES = 200


class ToolInputError(ValueError):
    """Raised by a tool handler for a bad path or unreadable input."""


def _resolve(root: Path | None, raw_path: str) -> Path:
    candidate = Path(raw_path).expanduser()
    if root is not None:
        root_path = Path(root).expanduser().resolve()
        candidate = (candidate if candidate.is_absolute() else root_path / candidate).resolve()
        if candidate != root_path and root_path not in candidate.parents:
            raise ToolInputError(f"path {raw_path!r} escapes allowed root {str(root_path)!r}")
    else:
        candidate = candidate.resolve()
    if not candidate.is_file():
        raise ToolInputError(f"file not found: {raw_path}")
    return candidate


def _read_text(path: Path) -> tuple[str, str, bool]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    truncated_bytes = len(raw) > MAX_FILE_BYTES
    return raw[:MAX_FILE_BYTES].decode("utf-8", errors="replace"), digest, truncated_bytes


def _make_read_text(root: Path | None):
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        path = _resolve(root, args["path"])
        text, digest, truncated_bytes = _read_text(path)
        max_chars = int(args.get("max_chars", 20_000))
        truncated = truncated_bytes or len(text) > max_chars
        return {
            "path": str(path),
            "sha256": digest,
            "chars": len(text),
            "truncated": truncated,
            "text": text[:max_chars],
        }

    return handler


def _excerpt(text: str, start: int, end: int, context: int) -> str:
    left = max(0, start - context)
    right = min(len(text), end + context)
    snippet = text[left:right].replace("\r", " ").replace("\n", " ")
    return re.sub(r"\s+", " ", snippet).strip()


def _make_find_terms(root: Path | None):
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        path = _resolve(root, args["path"])
        text, digest, _ = _read_text(path)
        context = int(args.get("context_chars", 60))
        matches: list[dict[str, Any]] = []
        terms = [term for term in args["terms"] if term]
        for term in terms:
            if len(matches) >= MAX_MATCHES:
                break
            for found in re.finditer(re.escape(term), text, re.IGNORECASE):
                matches.append(
                    {
                        "term": term,
                        "offset": found.start(),
                        "end": found.end(),
                        "line": text.count("\n", 0, found.start()) + 1,
                        "excerpt": _excerpt(text, found.start(), found.end(), context),
                    }
                )
                if len(matches) >= MAX_MATCHES:
                    break
        matches.sort(key=lambda item: (item["offset"], item["term"]))
        return {
            "path": str(path),
            "sha256": digest,
            "terms": terms,
            "match_count": len(matches),
            "truncated_matches": len(matches) >= MAX_MATCHES,
            "matches": matches,
        }

    return handler


def _make_append_note(root: Path | None):
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        path = _resolve(root, args["path"])
        note = args["note"].strip()
        if not note:
            raise ToolInputError("note must not be blank")
        before = path.stat().st_size
        prefix = ""
        if before:
            with path.open("rb") as handle:
                handle.seek(-1, 2)
                if handle.read(1) != b"\n":
                    prefix = "\n"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(prefix + note + "\n")
        return {"path": str(path), "bytes_added": len(prefix + note + "\n"), "approved_write": True}

    return handler


def _make_sha256(root: Path | None):
    def handler(args: dict[str, Any]) -> dict[str, Any]:
        path = _resolve(root, args["path"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return {"path": str(path), "bytes": path.stat().st_size, "sha256": digest}

    return handler


DOCUMENTS_READ_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1, "maxLength": 4096},
        "max_chars": {"type": "integer", "minimum": 1, "maximum": 100_000},
    },
    "required": ["path"],
    "additionalProperties": False,
}

DOCUMENTS_FIND_TERMS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1, "maxLength": 4096},
        "terms": {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 200},
            "minItems": 1,
            "maxItems": 25,
        },
        "context_chars": {"type": "integer", "minimum": 0, "maximum": 200},
    },
    "required": ["path", "terms"],
    "additionalProperties": False,
}

DOCUMENTS_APPEND_NOTE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "path": {"type": "string", "minLength": 1, "maxLength": 4096},
        "note": {"type": "string", "minLength": 1, "maxLength": 2000},
    },
    "required": ["path", "note"],
    "additionalProperties": False,
}

DOCUMENTS_SHA256_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"path": {"type": "string", "minLength": 1, "maxLength": 4096}},
    "required": ["path"],
    "additionalProperties": False,
}


def register_document_tools(
    registry: ToolRegistry, *, root: str | Path | None = None
) -> ToolRegistry:
    """Register the bundled read-only tools plus one approval-gated write tool."""
    root_path = None if root is None else Path(root)
    registry.register(
        ToolSpec(
            name="documents.read",
            description="Read a local plain-text document, returning text and SHA-256.",
            input_schema=DOCUMENTS_READ_SCHEMA,
            handler=_make_read_text(root_path),
            annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        )
    )
    registry.register(
        ToolSpec(
            name="documents.find_terms",
            description=(
                "Case-insensitive literal search for terms, with character offsets, "
                "line numbers and excerpts for citation."
            ),
            input_schema=DOCUMENTS_FIND_TERMS_SCHEMA,
            handler=_make_find_terms(root_path),
            annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        )
    )
    registry.register(
        ToolSpec(
            name="documents.sha256",
            description="Return size and SHA-256 of a local file without reading its text.",
            input_schema=DOCUMENTS_SHA256_SCHEMA,
            handler=_make_sha256(root_path),
            annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        )
    )
    registry.register(
        ToolSpec(
            name="documents.append_note",
            description=(
                "Append one line to a local notes file. Write tool: requires explicit "
                "human approval (approved=true) before it runs."
            ),
            input_schema=DOCUMENTS_APPEND_NOTE_SCHEMA,
            handler=_make_append_note(root_path),
            annotations=ToolAnnotations(
                readOnlyHint=False, destructiveHint=False, idempotentHint=False
            ),
        )
    )
    return registry


def build_registry(
    *, audit_log_path: str | Path | None = None, root: str | Path | None = None
) -> ToolRegistry:
    """Create a registry with the bundled tools and an optional audit log."""
    audit_log = None if audit_log_path is None else AuditLog(audit_log_path)
    registry = ToolRegistry(audit_log=audit_log)
    return register_document_tools(registry, root=root)
