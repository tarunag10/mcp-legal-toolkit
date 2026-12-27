# mcp-legal-toolkit

[![CI](https://github.com/tarunag10/mcp-legal-toolkit/actions/workflows/ci.yml/badge.svg)](https://github.com/tarunag10/mcp-legal-toolkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

MCP tools and examples for safe, local-first legal and compliance workflows.

A small, dependency-free starter kit: a tool registry with MCP-style
annotations, JSON-Schema-ish input validation, a hash-chained audit log, and a
read-only document review workflow. Everything runs locally on plain text with
Python 3.10+ and the standard library.

## What this is

- An **MCP-style tool registry** (`ToolRegistry`) with tool specs, annotations
  (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`),
  input validation, dispatch envelopes, and audit hooks.
- A **read-only document toolkit**: read a text file, search terms with
  character offsets and excerpts, hash a file, and an approval-gated note
  writer.
- A **hash-chained audit log** (append-only JSONL) with a `verify` command.
- An **example workflow**, `review-document`, that chains tools and returns a
  JSON report with citations and a "not legal advice" disclaimer.

## What this is not

- Not an MCP server (yet): the registry exposes MCP-shaped tool specs and
  dispatch, so wrapping it in a server is a thin adapter, but no stdio server is
  bundled.
- Not a document management system, e-discovery tool, or matter system.
- Not legal advice and not a compliance determination.
- No network calls, no database, no LLM, no third-party runtime dependencies.

## Install

Requires Python 3.10 or newer.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

Or with uv:

```bash
uv venv
uv pip install -e ".[dev]"
```

You can also run without installing: `PYTHONPATH=src python3 -m mcp_legal_toolkit list-tools`.

## Usage

### List tools (MCP-style specs)

```bash
mcp-legal-toolkit list-tools
```

```json
{
  "ok": true,
  "tools": [
    {
      "name": "documents.append_note",
      "description": "Append one line to a local notes file. Write tool: requires explicit human approval (approved=true) before it runs.",
      "inputSchema": {
        "type": "object",
        "properties": {
          "path": {"type": "string", "minLength": 1, "maxLength": 4096},
          "note": {"type": "string", "minLength": 1, "maxLength": 2000}
        },
        "required": ["path", "note"],
        "additionalProperties": false
      },
      "annotations": {
        "readOnlyHint": false,
        "destructiveHint": false,
        "idempotentHint": false,
        "openWorldHint": false
      }
    }
  ]
}
```

### Call a read-only tool

```bash
mcp-legal-toolkit call documents.find_terms \
  --args '{"path": "evals/fixtures/contract.txt", "terms": ["confidential", "indemnity"]}'
```

```json
{
  "ok": true,
  "tool": "documents.find_terms",
  "read_only": true,
  "result": {
    "path": "/path/to/evals/fixtures/contract.txt",
    "sha256": "394a6884...",
    "terms": ["confidential", "indemnity"],
    "match_count": 5,
    "truncated_matches": false,
    "matches": [
      {
        "term": "confidential",
        "offset": 22,
        "end": 34,
        "line": 3,
        "excerpt": "SERVICE AGREEMENT 1. Confidentiality The parties shall keep Confidential Information confidential. 2. Terminatio"
      }
    ]
  },
  "result_sha256": "…"
}
```

Offsets are character positions in the original file, so a reviewer can jump
straight to the citation. Invalid or unexpected arguments return
`error.code: "invalid_arguments"` with per-field details and exit code 2.

### Run the example workflow

```bash
mcp-legal-toolkit workflow review-document evals/fixtures/contract.txt \
  --term confidential --audit-log audit.jsonl
```

The report records both tool calls, document hash, matches with offsets, and a
disclaimer; the source document is not modified. `--audit-log` writes the
hash-chained log (omit it to stay purely read-only). Use `--root DIR` to
sandbox file paths under a directory.

```json
{
  "workflow": "document_term_review",
  "read_only": true,
  "document": {"path": "…/contract.txt", "sha256": "394a6884…", "chars": 237, "truncated": false},
  "term_matches": {"match_count": 3, "matches": [{"term": "confidential", "offset": 22, "line": 3}]},
  "disclaimer": "Example output for legal-ops workflows; not legal advice. A qualified human reviewer must verify results before relying on them."
}
```

### Audit log

```bash
mcp-legal-toolkit audit-verify audit.jsonl
# {"ok": true, "entries": 2, "broken_at": null, "reason": null}
```

Every entry has `seq`, `timestamp`, `prev_hash`, `hash`, tool name, actor,
`approved`, `read_only`, `arguments_sha256`, `result_sha256`, `ok`, and
`duration_ms`. Payloads are hashed, not copied. Editing, reordering, or
dropping a line breaks verification (`audit-verify` exits 1).

### Approval-gated write

`documents.append_note` is the one write tool. It does nothing until
`--approved` is passed:

```bash
mcp-legal-toolkit call documents.append_note \
  --args '{"path": "notes.txt", "note": "reviewed by A. Lawyer"}'
# ok: false, error.code: "approval_required", notes.txt unchanged

mcp-legal-toolkit call documents.append_note \
  --args '{"path": "notes.txt", "note": "reviewed by A. Lawyer"}' --approved
# ok: true
```

### Library

```python
from mcp_legal_toolkit.tools import build_registry

registry = build_registry(audit_log_path="audit.jsonl", root="documents")
print(registry.list_tools())
envelope = registry.call(
    "documents.find_terms",
    {"path": "contract.txt", "terms": ["indemnity"]},
    actor="legal-ops",
)
print(envelope["result"]["matches"])
```

Register your own tool with `ToolSpec(...)` and `registry.register(...)`; the
same validation, approval gate, and audit trail apply.

## Tools

| Tool | Read-only | Purpose |
| ---- | --------- | ------- |
| `documents.read` | yes | Read local text, return SHA-256, optional `max_chars` preview |
| `documents.find_terms` | yes | Case-insensitive literal search with offsets, line, excerpt |
| `documents.sha256` | yes | Size and SHA-256 without returning text |
| `documents.append_note` | no (approval) | Append one line to a notes file with explicit approval |

## Safety model

Read-only by default; explicit human approval before the one write tool runs;
every call can be audited in a hash-chained log; no hidden network calls; file
access can be sandboxed with `--root`. See [SAFETY.md](SAFETY.md) for the full
model, including data boundaries and failure behaviour.

## Scope and limitations

- Plain-text input only (UTF-8, undecodable bytes replaced). No PDF/DOCX parsing.
- Term search is literal and case-insensitive, not stemming, fuzzy, or semantic.
- The audit chain detects edits to individual entries and reordering; it is not
  tamper-proof against someone rewriting the whole file.
- A single-process local tool: no concurrency locking on the audit log.
- `max_chars` truncates previews; citation offsets always refer to the full file.
- Examples and fixtures are illustrative patterns, not legal content.

## Not legal advice

Outputs are workflow examples, not legal advice. A qualified human reviewer
must check citations, context, and conclusions before relying on them.

## Development

```bash
ruff check .
pytest
python evals/run_evals.py
```

CI runs the same commands on Python 3.10-3.13. See [CONTRIBUTING.md](CONTRIBUTING.md),
[ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md), and [AGENTS.md](AGENTS.md).

## License

MIT - see [LICENSE](LICENSE).
