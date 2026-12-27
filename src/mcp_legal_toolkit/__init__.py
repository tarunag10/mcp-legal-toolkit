"""MCP-style, read-only tools for local legal and compliance workflows.

Small, dependency-free building blocks: a tool registry with MCP-style
annotations, JSON-Schema-ish input validation, a hash-chained audit log, and
an example document-review workflow. Everything runs locally; nothing here
calls the network or changes source documents unless a caller explicitly
approves a write.
"""

__version__ = "0.1.0"

DISCLAIMER = (
    "Example output for legal-ops workflows; not legal advice. "
    "A qualified human reviewer must verify results before relying on them."
)

__all__ = ["DISCLAIMER", "__version__"]
