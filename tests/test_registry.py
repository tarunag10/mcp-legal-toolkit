"""Tests for the registry: specs, validation, dispatch, approval gating, audit."""

from __future__ import annotations

from mcp_legal_toolkit.audit import AuditLog
from mcp_legal_toolkit.registry import ToolAnnotations, ToolRegistry, ToolSpec


def echo_tool(**annotations):
    return ToolSpec(
        name="demo.echo",
        description="Echo text back.",
        input_schema={
            "type": "object",
            "properties": {"text": {"type": "string", "minLength": 1}},
            "required": ["text"],
            "additionalProperties": False,
        },
        handler=lambda args: {"text": args["text"]},
        annotations=ToolAnnotations(**annotations),
    )


def test_list_tools_uses_mcp_style_shape_and_readonly_defaults():
    registry = ToolRegistry()
    registry.register(echo_tool())
    tools = registry.list_tools()
    assert tools[0]["name"] == "demo.echo"
    assert tools[0]["inputSchema"]["required"] == ["text"]
    assert tools[0]["annotations"] == {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }


def test_register_rejects_duplicates_and_bad_names():
    registry = ToolRegistry()
    registry.register(echo_tool())
    try:
        registry.register(echo_tool())
    except ValueError as exc:
        assert "already registered" in str(exc)
    else:
        raise AssertionError("duplicate registration should raise")
    bad = echo_tool()
    bad.name = "Bad Name"
    try:
        registry.register(bad)
    except ValueError as exc:
        assert "invalid tool name" in str(exc)
    else:
        raise AssertionError("invalid name should raise")


def test_call_happy_path_returns_result_hash_and_annotations():
    registry = ToolRegistry()
    registry.register(echo_tool())
    envelope = registry.call("demo.echo", {"text": "hello"})
    assert envelope["ok"] is True
    assert envelope["read_only"] is True
    assert envelope["result"] == {"text": "hello"}
    assert len(envelope["result_sha256"]) == 64
    assert "audit" not in envelope  # no audit log configured


def test_unknown_tool_lists_available_tools():
    registry = ToolRegistry()
    registry.register(echo_tool())
    envelope = registry.call("missing.tool", {})
    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "unknown_tool"
    assert "demo.echo" in envelope["error"]["details"][0]


def test_invalid_arguments_are_actionable():
    registry = ToolRegistry()
    registry.register(echo_tool())
    envelope = registry.call("demo.echo", {"text": "", "extra": True})
    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "invalid_arguments"
    assert "$.text: must be at least 1 characters" in envelope["error"]["details"]
    assert "$.extra: unexpected property" in envelope["error"]["details"]


def test_missing_arguments_defaults_to_empty_object():
    registry = ToolRegistry()
    registry.register(echo_tool())
    envelope = registry.call("demo.echo")
    assert envelope["error"]["code"] == "invalid_arguments"
    assert "$.text: is required" in envelope["error"]["details"]


def test_non_readonly_tool_requires_approval():
    registry = ToolRegistry()
    registry.register(echo_tool(readOnlyHint=False, idempotentHint=False))
    pending = registry.call("demo.echo", {"text": "x"})
    assert pending["ok"] is False
    assert pending["error"]["code"] == "approval_required"
    assert "result" not in pending
    approved = registry.call("demo.echo", {"text": "x"}, approved=True)
    assert approved["ok"] is True
    assert approved["result"] == {"text": "x"}


def test_handler_exception_becomes_tool_error():
    registry = ToolRegistry()
    spec = echo_tool()
    spec.handler = lambda _args: (_ for _ in ()).throw(ValueError("boom"))
    registry.register(spec)
    envelope = registry.call("demo.echo", {"text": "x"})
    assert envelope["ok"] is False
    assert envelope["error"]["code"] == "tool_error"
    assert "ValueError: boom" in envelope["error"]["message"]


def test_every_call_is_audited_with_hashes_not_payloads(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    registry = ToolRegistry(audit_log=log)
    registry.register(echo_tool())
    registry.call("demo.echo", {"text": "secret document text"}, actor="tester")
    registry.call("demo.echo", {"text": ""})  # invalid call still audited
    entries = [line for line in (tmp_path / "audit.jsonl").read_text().splitlines() if line]
    assert len(entries) == 2
    assert log.verify()["entries"] == 2
    first = log._last_entry()
    assert first["tool"] == "demo.echo"
    assert "arguments" not in first
    assert len(first["arguments_sha256"]) == 64


def test_audit_envelope_points_to_entry(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    registry = ToolRegistry(audit_log=log)
    registry.register(echo_tool())
    envelope = registry.call("demo.echo", {"text": "x"})
    assert envelope["audit"]["seq"] == 1
    assert len(envelope["audit"]["hash"]) == 64
