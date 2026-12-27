"""Tests for the example workflow and the CLI."""

from __future__ import annotations

import json

from mcp_legal_toolkit import DISCLAIMER
from mcp_legal_toolkit.audit import AuditLog
from mcp_legal_toolkit.cli import main
from mcp_legal_toolkit.workflows import review_document

SAMPLE = "CONFIDENTIALITY\nKeep confidential information secret.\nTERMINATION\nEither party may terminate.\n"


def test_review_document_is_read_only_and_cites_matches(tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    report = review_document(doc, ["confidential", "termination"])
    assert report["ok"] is True
    assert report["read_only"] is True
    assert report["disclaimer"] == DISCLAIMER
    assert report["document"]["sha256"]
    assert report["term_matches"]["match_count"] == 3
    for match in report["term_matches"]["matches"]:
        assert SAMPLE[match["offset"] : match["end"]].lower() == match["term"].lower()
    assert doc.read_text(encoding="utf-8") == SAMPLE
    assert [step["tool"] for step in report["steps"]] == [
        "documents.read",
        "documents.find_terms",
    ]


def test_review_document_records_both_calls_in_audit_log(tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    audit = tmp_path / "audit.jsonl"
    report = review_document(doc, ["confidential"], audit_log_path=audit)
    assert report["ok"] is True
    assert AuditLog(audit).verify()["entries"] == 2
    assert report["audit_log"] == str(audit)


def test_review_document_missing_file_is_reported(tmp_path):
    report = review_document(tmp_path / "missing.txt")
    assert report["ok"] is False
    assert report["error"]["code"] == "tool_error"
    assert report["term_matches"] is None
    assert report["disclaimer"] == DISCLAIMER


def test_review_document_defaults_terms_when_given_blank(tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    report = review_document(doc, ["", "  "])
    assert report["terms"] == ["confidential", "indemnity", "termination", "governing law"]


def test_cli_list_tools(capsys):
    assert main(["list-tools"]) == 0
    payload = json.loads(capsys.readouterr().out)
    names = [tool["name"] for tool in payload["tools"]]
    assert names == [
        "documents.append_note",
        "documents.find_terms",
        "documents.read",
        "documents.sha256",
    ]
    assert payload["tools"][0]["annotations"]["readOnlyHint"] is False


def test_cli_call_valid_and_invalid(capsys, tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    rc = main(["call", "documents.read", "--args", json.dumps({"path": str(doc)})])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["result"]["chars"] == len(SAMPLE)

    rc = main(["call", "documents.read", "--args", "{}"])
    assert rc == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "invalid_arguments"


def test_cli_call_write_requires_approved_flag(capsys, tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("", encoding="utf-8")
    args = json.dumps({"path": str(notes), "note": "done"})
    assert main(["call", "documents.append_note", "--args", args]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "approval_required"
    assert main(["call", "documents.append_note", "--args", args, "--approved"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    assert notes.read_text(encoding="utf-8") == "done\n"


def test_cli_call_rejects_non_object_args(capsys):
    try:
        main(["call", "documents.read", "--args", "[1, 2]"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("argparse should exit 2 for non-object args")


def test_cli_audit_verify_and_tamper(capsys, tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    audit = tmp_path / "audit.jsonl"
    args = json.dumps({"path": str(doc)})
    assert main(["call", "documents.read", "--args", args, "--audit-log", str(audit)]) == 0
    capsys.readouterr()
    assert main(["audit-verify", str(audit)]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True

    audit.write_text(audit.read_text().replace("documents.read", "documents.fake"), encoding="utf-8")
    assert main(["audit-verify", str(audit)]) == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


def test_cli_workflow(capsys, tmp_path):
    doc = tmp_path / "sample.txt"
    doc.write_text(SAMPLE, encoding="utf-8")
    audit = tmp_path / "audit.jsonl"
    rc = main(
        [
            "workflow",
            "review-document",
            str(doc),
            "--term",
            "confidential",
            "--audit-log",
            str(audit),
        ]
    )
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True
    assert report["term_matches"]["match_count"] == 2
    assert report["disclaimer"] == DISCLAIMER
    assert AuditLog(audit).verify()["entries"] == 2


def test_cli_version(capsys):
    try:
        main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    else:
        raise AssertionError("--version should exit")
    assert "mcp-legal-toolkit 0.1.0" in capsys.readouterr().out
