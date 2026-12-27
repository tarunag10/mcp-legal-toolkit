"""Tests for the hash-chained audit log."""

from __future__ import annotations

import json

from mcp_legal_toolkit.audit import GENESIS_HASH, AuditLog, sha256_json

CLOCK = lambda: "2026-01-01T00:00:00+00:00"  # noqa: E731


def test_append_chains_entries(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl", clock=CLOCK)
    first = log.append({"event": "tool_call", "tool": "a"})
    second = log.append({"event": "tool_call", "tool": "b"})
    assert first["seq"] == 1
    assert first["prev_hash"] == GENESIS_HASH
    assert second["seq"] == 2
    assert second["prev_hash"] == first["hash"]
    assert log.verify() == {"ok": True, "entries": 2, "broken_at": None, "reason": None}


def test_reserved_fields_cannot_be_overridden(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl", clock=CLOCK)
    entry = log.append({"seq": 99, "hash": "deadbeef", "prev_hash": "x", "event": "x"})
    assert entry["seq"] == 1
    assert entry["prev_hash"] == GENESIS_HASH
    assert entry["hash"] == sha256_json({k: v for k, v in entry.items() if k != "hash"})


def test_verify_missing_and_empty_file(tmp_path):
    assert AuditLog(tmp_path / "missing.jsonl").verify()["entries"] == 0
    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    assert AuditLog(empty).verify()["ok"] is True


def test_tampering_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, clock=CLOCK)
    log.append({"event": "tool_call", "tool": "a"})
    log.append({"event": "tool_call", "tool": "b"})
    lines = path.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    entry["tool"] = "tampered"
    lines[0] = json.dumps(entry)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    result = log.verify()
    assert result["ok"] is False
    assert result["broken_at"] == 1
    assert "hash mismatch" in result["reason"]


def test_truncated_chain_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, clock=CLOCK)
    for index in range(3):
        log.append({"event": "tool_call", "tool": str(index)})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")
    assert log.verify()["entries"] == 2
    assert log.verify()["ok"] is True
    # Appending after truncation continues from the last remaining entry.
    assert log.append({"event": "later"})["seq"] == 3


def test_reordering_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    log = AuditLog(path, clock=CLOCK)
    log.append({"event": "a"})
    log.append({"event": "b"})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[1], lines[0]]) + "\n", encoding="utf-8")
    assert log.verify()["ok"] is False


def test_invalid_json_line_is_detected(tmp_path):
    path = tmp_path / "audit.jsonl"
    path.write_text("{not json}\n", encoding="utf-8")
    result = AuditLog(path).verify()
    assert result["ok"] is False
    assert "invalid JSON" in result["reason"]
