# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-27

### Added

- `ToolRegistry` with MCP-style tool specs and annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`).
- JSON-Schema-ish input validation with actionable errors.
- Hash-chained JSONL audit log with verification.
- Bundled tools: `documents.read`, `documents.find_terms`, `documents.sha256`, approval-gated `documents.append_note`.
- Read-only example workflow `review-document` and a `list-tools` CLI.

### Documentation

- Rewrote README with overview, install, usage, safety model, scope, and
  "not legal advice" notice.
- Added SAFETY.md, ROADMAP.md, CONTRIBUTING.md, SECURITY.md,
  CODE_OF_CONDUCT.md, AGENTS.md.
- Added issue templates, PR template, Dependabot config, and CI
  (Python 3.10-3.13 with ruff, pytest, and evals).

### Tests

- `pytest` suite covering happy paths, invalid input, and safety behaviour.
- Deterministic eval cases under `evals/` with a runner (no network, no LLM).
