# Safety Model

`mcp-legal-toolkit` is for local legal and compliance workflows where documents
may be privileged, confidential, or personal. The default posture is read-only,
with explicit human approval before any write and a verifiable audit trail.

This file is written for both users and maintainers. It resolves the project's
safety documentation issue (#3).

## Read-only defaults

- Every bundled tool is read-only except `documents.append_note`, and each tool
  declares it: `annotations.readOnlyHint`, `destructiveHint`, `idempotentHint`,
  `openWorldHint` (MCP-style). The registry defaults to read-only annotations.
- Read-only tools return data and hashes; they never edit source documents.
- Write tools are gated in the registry: calling one without `approved=true`
  returns `ok: false`, `error.code: "approval_required"`, and changes nothing.
  The CLI exposes the same gate as `--approved`.
- The example workflow is read-only. The only optional output is the audit log
  when `--audit-log` is passed.
- No hidden outbound network calls: the package uses only the standard library
  and performs no network I/O.

## Human review requirements

Require explicit approval before:

- editing or appending to notes, documents, or records;
- uploading files, posting comments, or opening/updating issues or PRs;
- changing labels, statuses, assignees, or review decisions;
- any action whose target or effect a reviewer has not seen.

Approval is specific to the action, target, and arguments: `--approved` applies
to one call. Broad approval should not be reused for later or unrelated writes.
The registry records `approved` and `actor` in the audit entry.

## Audit logs

- `AuditLog` appends one JSON object per line to a local JSONL file. Entries
  are hash-chained (`prev_hash` -> `hash`, SHA-256 over canonical JSON) with a
  sequence number and UTC timestamp.
- Each tool call records: `tool`, `actor`, `approved`, `read_only`,
  `arguments_sha256`, `result_sha256`, `ok`, `duration_ms`, and the sequence
  number/hash of the entry. Invalid calls are audited too, including the error
  code.
- Payloads are hashed by default rather than copied, so the log is evidence
  without becoming a second copy of confidential text.
- Verify with `mcp-legal-toolkit audit-verify <file>` or
  `AuditLog(path).verify()`. Editing, reordering, or dropping a line is
  reported with the entry where the chain first breaks.
- The chain is tamper-evident, not tamper-proof: protect the file with normal
  permissions; anyone who can rewrite the whole file can rebuild the chain.

## Sensitive data boundaries

Treat as sensitive unless a local policy says otherwise: privileged or
confidential legal material; personal, health, financial, employment, and
government-identifier data; credentials and secrets; investigations, filings,
and audit evidence.

The toolkit minimises exposure by design:

- local files only, no network, no telemetry;
- optional `--root` sandbox rejects paths that escape the allowed directory;
- bounded reads (`MAX_FILE_BYTES`, `max_chars`) and bounded match counts;
- hashes in audit entries instead of full payloads;
- outputs are JSON, safe to inspect before sharing.

Do not paste real client documents into public issues; fixtures in `evals/` are
illustrative examples, not legal content.

## Failure behaviour

- Validation errors are structured: `error.code`, `message`, and per-field
  `details` (for example `$.terms: must contain at least 1 items`).
- Missing files, escaped paths, and unreadable input become `tool_error`
  envelopes with a message; no partial writes occur before validation.
- An audit log is only written when one is configured; if configured, every
  call is recorded, including failures.
- Unknown tools list the available tools.

## How this repository implements the safety issue

| Requirement | Implementation |
| ----------- | -------------- |
| Read-only defaults for legal documents and records | `ToolAnnotations.readOnlyHint=True` default; three read-only tools; workflow never writes the source |
| Explicit approval before edits/uploads/comments/PRs | Registry approval gate `approved=true`; CLI `--approved`; `approval_required` error |
| Audit logs for tool calls and generated outputs | `AuditLog` hash-chained JSONL; `arguments_sha256`, `result_sha256`; `audit-verify` |
| Clear boundaries for privileged/confidential/personal data | Local-only reads, `--root` sandbox, bounded reads, hashed audit payloads, docs above |

## Maintainer expectations

- Document whether a new tool is read-only; choose annotations deliberately.
- Write tools must be gated and covered by a test proving the write does not
  happen without approval.
- Keep outputs JSON-serialisable and keep the "not legal advice" disclaimer in
  reports.
- Add tests or evals for new safety behaviour.
- Do not add network calls or runtime dependencies without a clear reason.
