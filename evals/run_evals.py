"""Deterministic evals for mcp-legal-toolkit (no network, no LLM).

Run from the repo root::

    python evals/run_evals.py

Each case in ``evals/cases/*.json`` is checked against the real library/CLI.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from mcp_legal_toolkit import DISCLAIMER  # noqa: E402
from mcp_legal_toolkit.audit import AuditLog  # noqa: E402
from mcp_legal_toolkit.cli import main  # noqa: E402
from mcp_legal_toolkit.tools import build_registry  # noqa: E402
from mcp_legal_toolkit.workflows import review_document  # noqa: E402

MISSING = object()


def matches(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        if set(expected) == {"$contains"}:
            needle = expected["$contains"]
            if isinstance(actual, str):
                return isinstance(needle, str) and needle in actual
            if isinstance(actual, list):
                if isinstance(needle, str):
                    return any(isinstance(item, str) and needle in item for item in actual)
                return any(matches(item, needle) for item in actual)
            return False
        if set(expected) == {"$len"}:
            try:
                return len(actual) == expected["$len"]
            except TypeError:
                return False
        if set(expected) == {"$gte"}:
            return isinstance(actual, (int, float)) and actual >= expected["$gte"]
        if not isinstance(actual, dict):
            return False
        return all(matches(actual.get(key, MISSING), value) for key, value in expected.items())
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(matches(a, e) for a, e in zip(actual, expected, strict=True))
        )
    return actual == expected


def _copy_fixture(tmp: Path, fixture: str) -> Path:
    target = tmp / Path(fixture).name
    shutil.copyfile(ROOT / "evals" / "fixtures" / fixture, target)
    return target


def run_case(case: dict[str, Any], tmp: Path) -> tuple[bool, str]:
    kind = case["kind"]
    fixture = case.get("fixture")
    if fixture:
        _copy_fixture(tmp, fixture)

    if kind == "call":
        registry = build_registry(root=tmp)
        envelope = registry.call(case["tool"], case.get("arguments", {}), approved=case.get("approved", False))
        ok = matches(envelope, case["expect"])
        return ok, json.dumps(envelope, sort_keys=True)[:400]

    if kind == "workflow":
        report = review_document(
            tmp / Path(case["fixture"]).name,
            case.get("terms"),
            audit_log_path=case.get("audit_log"),
            root=tmp,
        )
        ok = matches(report, case["expect"])
        return ok, json.dumps(report, sort_keys=True)[:400]

    if kind == "cli":
        args = [
            arg.replace("{tmp}", str(tmp)).replace("{fixture}", str(tmp / Path(case.get("fixture", "x")).name))
            for arg in case["args"]
        ]
        import io
        from contextlib import redirect_stdout

        buffer = io.StringIO()
        with redirect_stdout(buffer):
            exit_code = main(args)
        output = buffer.getvalue()
        ok = exit_code == case["expect_exit"]
        detail = output.strip()[:400]
        if ok and case.get("expect_json") is not None:
            payload = json.loads(output)
            ok = ok and matches(payload, case["expect_json"])
    elif kind == "audit_tamper":
        audit_path = tmp / "audit.jsonl"
        registry = build_registry(audit_log_path=audit_path, root=tmp)
        registry.call("documents.read", {"path": Path(case["fixture"]).name})
        lines = audit_path.read_text(encoding="utf-8").splitlines()
        entry = json.loads(lines[0])
        entry["tool"] = "documents.tampered"
        lines[0] = json.dumps(entry)
        audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        result = AuditLog(audit_path).verify()
        ok = matches(result, case["expect"])
        detail = json.dumps(result, sort_keys=True)
    else:
        raise ValueError(f"unknown eval kind {kind!r}")
    return ok, detail


def main_evals() -> int:
    import tempfile

    cases_dir = ROOT / "evals" / "cases"
    failures = 0
    total = 0
    for case_file in sorted(cases_dir.glob("*.json")):
        case = json.loads(case_file.read_text(encoding="utf-8"))
        total += 1
        with tempfile.TemporaryDirectory() as tmp_name:
            try:
                ok, detail = run_case(case, Path(tmp_name))
            except Exception as exc:  # noqa: BLE001
                ok, detail = False, f"{type(exc).__name__}: {exc}"
        status = "PASS" if ok else "FAIL"
        print(f"{status} {case['name']}" + ("" if ok else f" :: {detail}"))
        if not ok:
            failures += 1
    print(f"\n{total - failures}/{total} eval cases passed; disclaimer={DISCLAIMER[:40]!r}...")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main_evals())
