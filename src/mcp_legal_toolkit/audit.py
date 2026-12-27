"""Append-only, hash-chained JSONL audit log.

Each entry is one JSON object on one line. Entries are chained with SHA-256:
``hash = sha256(canonical_json(entry without "hash"))`` and the next entry
stores the previous entry's hash. Truncating, reordering, or editing a line
breaks verification, which is enough to spot accidental tampering in a local
workflow log.

Only hashes of tool arguments and results are recorded by default, so the log
is useful evidence without becoming a second copy of confidential material.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

GENESIS_HASH = "0" * 64


def canonical_json(value: Any) -> str:
    """Deterministic JSON used for hashing (sorted keys, no whitespace)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AuditLog:
    """Append JSONL audit entries to ``path`` with a hash chain."""

    def __init__(self, path: str | Path, clock: Callable[[], str] | None = None) -> None:
        self.path = Path(path)
        self._clock = clock or _utc_now

    def _last_entry(self) -> dict[str, Any] | None:
        if not self.path.exists():
            return None
        last_line = ""
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    last_line = line
        if not last_line:
            return None
        return json.loads(last_line)

    def append(self, event: dict[str, Any]) -> dict[str, Any]:
        """Append ``event`` as the next chained entry and return the entry."""
        reserved = {"hash", "seq", "prev_hash"}
        payload = {key: value for key, value in event.items() if key not in reserved}
        last = self._last_entry()
        seq = 1 if last is None else int(last.get("seq", 0)) + 1
        prev_hash = GENESIS_HASH if last is None else str(last.get("hash", GENESIS_HASH))
        entry: dict[str, Any] = {
            "seq": seq,
            "timestamp": self._clock(),
            "prev_hash": prev_hash,
            **payload,
        }
        entry["hash"] = sha256_json(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(canonical_json(entry) + "\n")
            handle.flush()
        return entry

    def verify(self) -> dict[str, Any]:
        """Verify the chain. Returns ``{ok, entries, broken_at, reason}``."""
        if not self.path.exists():
            return {"ok": True, "entries": 0, "broken_at": None, "reason": None}
        prev_hash = GENESIS_HASH
        entries = 0
        with self.path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                entries += 1
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    return {
                        "ok": False,
                        "entries": entries,
                        "broken_at": entries,
                        "reason": f"line {line_number}: invalid JSON",
                    }
                if entry.get("seq") != entries:
                    return {
                        "ok": False,
                        "entries": entries,
                        "broken_at": entries,
                        "reason": f"line {line_number}: unexpected seq {entry.get('seq')!r}",
                    }
                if entry.get("prev_hash") != prev_hash:
                    return {
                        "ok": False,
                        "entries": entries,
                        "broken_at": entries,
                        "reason": f"line {line_number}: prev_hash mismatch",
                    }
                expected = entry.get("hash")
                body = {key: value for key, value in entry.items() if key != "hash"}
                if expected != sha256_json(body):
                    return {
                        "ok": False,
                        "entries": entries,
                        "broken_at": entries,
                        "reason": f"line {line_number}: hash mismatch",
                    }
                prev_hash = str(expected)
        return {"ok": True, "entries": entries, "broken_at": None, "reason": None}
