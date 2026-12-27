"""Tool registry with MCP-style annotations, validation, dispatch and auditing."""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from .audit import AuditLog, sha256_json
from .schema import validate

_NAME_RE = re.compile(r"^[a-z][a-z0-9_.-]*$")


@dataclass(frozen=True)
class ToolAnnotations:
    """MCP-style behaviour hints. Defaults describe a read-only tool."""

    readOnlyHint: bool = True
    destructiveHint: bool = False
    idempotentHint: bool = True
    openWorldHint: bool = False


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], Any]
    annotations: ToolAnnotations = field(default_factory=ToolAnnotations)


class ToolRegistry:
    """Register tools, list their specs, and dispatch validated calls."""

    def __init__(self, audit_log: AuditLog | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.audit_log = audit_log

    def register(self, spec: ToolSpec) -> None:
        if not _NAME_RE.match(spec.name):
            raise ValueError(
                f"invalid tool name {spec.name!r}: use lowercase letters, digits, '_', '-', '.'"
            )
        if spec.name in self._tools:
            raise ValueError(f"tool {spec.name!r} is already registered")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list_tools(self) -> list[dict[str, Any]]:
        """MCP-style tool descriptions, sorted by name."""
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_schema,
                "annotations": asdict(spec.annotations),
            }
            for spec in sorted(self._tools.values(), key=lambda item: item.name)
        ]

    def _audit(self, event: dict[str, Any]) -> dict[str, Any] | None:
        if self.audit_log is None:
            return None
        return self.audit_log.append(event)

    def call(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        approved: bool = False,
        actor: str = "local-user",
    ) -> dict[str, Any]:
        """Validate and run a tool. Always returns a JSON-serialisable envelope.

        ``approved`` gates non-read-only tools: unless it is true, a write tool
        is not run and the envelope has ``ok: false`` with code
        ``approval_required``. Every attempt is audited.
        """
        started = time.perf_counter()
        args = {} if arguments is None else arguments
        spec = self._tools.get(name)

        def finish(
            *,
            ok: bool,
            result: Any = None,
            error: dict[str, Any] | None = None,
            audit_event: dict[str, Any] | None = None,
        ) -> dict[str, Any]:
            duration_ms = round((time.perf_counter() - started) * 1000, 3)
            base_event: dict[str, Any] = {
                "event": "tool_call",
                "tool": name,
                "actor": actor,
                "approved": approved,
                "read_only": None if spec is None else spec.annotations.readOnlyHint,
                "arguments_sha256": sha256_json(args),
                "ok": ok,
                "duration_ms": duration_ms,
            }
            if audit_event:
                base_event.update(audit_event)
            entry = self._audit(base_event)
            envelope: dict[str, Any] = {
                "ok": ok,
                "tool": name,
                "read_only": None if spec is None else spec.annotations.readOnlyHint,
            }
            if result is not None:
                envelope["result"] = result
                envelope["result_sha256"] = sha256_json(result)
            if error is not None:
                envelope["error"] = error
            if entry is not None:
                envelope["audit"] = {"seq": entry["seq"], "hash": entry["hash"]}
            return envelope

        if spec is None:
            return finish(
                ok=False,
                error={
                    "code": "unknown_tool",
                    "message": f"unknown tool {name!r}",
                    "details": [f"available tools: {', '.join(sorted(self._tools)) or '(none)'}"],
                },
            )

        errors = validate(args, spec.input_schema)
        if errors:
            return finish(
                ok=False,
                error={
                    "code": "invalid_arguments",
                    "message": f"invalid arguments for tool {name!r}",
                    "details": errors,
                },
            )

        if not spec.annotations.readOnlyHint and not approved:
            return finish(
                ok=False,
                error={
                    "code": "approval_required",
                    "message": (
                        f"tool {name!r} is not read-only; pass approved=true after a human "
                        "reviews the action and target"
                    ),
                    "details": ["no changes were made"],
                },
            )

        try:
            result = spec.handler(args)
        except Exception as exc:  # noqa: BLE001 - tool errors must become envelopes
            return finish(
                ok=False,
                error={
                    "code": "tool_error",
                    "message": f"{type(exc).__name__}: {exc}",
                    "details": [],
                },
                audit_event={"error_code": "tool_error"},
            )

        return finish(ok=True, result=result, audit_event={"result_sha256": sha256_json(result)})
