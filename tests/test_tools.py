"""Tests for the bundled document tools and path sandboxing."""

from __future__ import annotations

import hashlib
from pathlib import Path

from mcp_legal_toolkit.tools import build_registry

SAMPLE = (
    "MASTER SERVICES AGREEMENT\n"
    "1. Confidentiality\n"
    "Each party keeps Confidential Information secret.\n"
    "2. Indemnity\n"
    "The supplier provides an indemnity for third-party claims.\n"
)


def write_sample(tmp_path: Path) -> Path:
    path = tmp_path / "contract.txt"
    path.write_text(SAMPLE, encoding="utf-8")
    return path


def test_read_returns_text_and_digest(tmp_path):
    write_sample(tmp_path)
    registry = build_registry(root=tmp_path)
    envelope = registry.call("documents.read", {"path": "contract.txt"})
    assert envelope["ok"] is True
    result = envelope["result"]
    assert result["text"] == SAMPLE
    assert result["sha256"] == hashlib.sha256(SAMPLE.encode()).hexdigest()
    assert result["truncated"] is False
    assert result["chars"] == len(SAMPLE)


def test_read_truncates_by_max_chars(tmp_path):
    write_sample(tmp_path)
    registry = build_registry(root=tmp_path)
    result = registry.call("documents.read", {"path": "contract.txt", "max_chars": 10})["result"]
    assert result["truncated"] is True
    assert result["text"] == SAMPLE[:10]


def test_missing_file_becomes_tool_error(tmp_path):
    registry = build_registry(root=tmp_path)
    envelope = registry.call("documents.read", {"path": "nope.txt"})
    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "tool_error"
    assert "file not found" in envelope["error"]["message"]


def test_root_sandbox_rejects_traversal(tmp_path):
    (tmp_path / "inside").mkdir()
    doc = tmp_path / "inside" / "contract.txt"
    doc.write_text("inside", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    registry = build_registry(root=tmp_path / "inside")
    ok = registry.call("documents.read", {"path": "contract.txt"})
    assert ok["ok"] is True
    escaped = registry.call("documents.read", {"path": "../outside.txt"})
    assert escaped["ok"] is False
    assert "escapes allowed root" in escaped["error"]["message"]


def test_find_terms_returns_offsets_line_and_excerpt(tmp_path):
    write_sample(tmp_path)
    registry = build_registry(root=tmp_path)
    envelope = registry.call(
        "documents.find_terms", {"path": "contract.txt", "terms": ["indemnity", "Confidential"]}
    )
    assert envelope["ok"] is True
    result = envelope["result"]
    assert result["match_count"] == 4
    first = result["matches"][0]
    assert first["term"] == "Confidential"
    assert first["offset"] == SAMPLE.lower().index("confidential")
    assert SAMPLE[first["offset"] : first["end"]].lower() == "confidential"
    assert first["line"] == SAMPLE.count("\n", 0, first["offset"]) + 1
    assert "Confidential Information" in first["excerpt"]
    # Offsets are sorted and point at the right text for every match.
    offsets = [match["offset"] for match in result["matches"]]
    assert offsets == sorted(offsets)
    for match in result["matches"]:
        assert SAMPLE[match["offset"] : match["end"]].lower() == match["term"].lower()


def test_find_terms_requires_non_empty_terms(tmp_path):
    write_sample(tmp_path)
    registry = build_registry(root=tmp_path)
    error = registry.call("documents.find_terms", {"path": "contract.txt", "terms": []})
    assert error["error"]["code"] == "invalid_arguments"
    assert "$.terms: must contain at least 1 items" in error["error"]["details"]


def test_sha256_tool(tmp_path):
    path = write_sample(tmp_path)
    registry = build_registry(root=tmp_path)
    result = registry.call("documents.sha256", {"path": "contract.txt"})["result"]
    assert result["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result["bytes"] == path.stat().st_size


def test_append_note_is_gated_until_approved(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("existing\n", encoding="utf-8")
    registry = build_registry(root=tmp_path)
    pending = registry.call("documents.append_note", {"path": "notes.txt", "note": "reviewed"})
    assert pending["ok"] is False
    assert pending["error"]["code"] == "approval_required"
    assert path.read_text(encoding="utf-8") == "existing\n"

    approved = registry.call(
        "documents.append_note", {"path": "notes.txt", "note": "reviewed"}, approved=True
    )
    assert approved["ok"] is True
    assert path.read_text(encoding="utf-8") == "existing\nreviewed\n"


def test_append_note_rejects_blank_note(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("", encoding="utf-8")
    registry = build_registry(root=tmp_path)
    envelope = registry.call("documents.append_note", {"path": "notes.txt", "note": "   "}, approved=True)
    assert envelope["ok"] is False
    assert "note must not be blank" in envelope["error"]["message"]
    assert path.read_text(encoding="utf-8") == ""
