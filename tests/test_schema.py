"""Tests for the JSON-Schema-ish validator."""

from __future__ import annotations

from mcp_legal_toolkit.schema import validate


def test_valid_nested_object():
    schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "minLength": 1},
            "terms": {"type": "array", "items": {"type": "string"}, "minItems": 1},
        },
        "required": ["path"],
        "additionalProperties": False,
    }
    assert validate({"path": "a.txt", "terms": ["x"]}, schema) == []


def test_required_and_additional_properties():
    schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
        "additionalProperties": False,
    }
    errors = validate({"extra": 1}, schema)
    assert "$.path: is required" in errors
    assert "$.extra: unexpected property" in errors


def test_bool_is_not_an_integer():
    assert validate(True, {"type": "integer"}) == ["$: expected integer, got bool"]


def test_number_accepts_int():
    assert validate(3, {"type": "number"}) == []


def test_type_list_accepts_either():
    assert validate(None, {"type": ["string", "null"]}) == []


def test_string_length_and_pattern():
    schema = {"type": "string", "minLength": 2, "maxLength": 4, "pattern": "^[a-z]+$"}
    assert validate("abc", schema) == []
    assert validate("a", schema) == ["$: must be at least 2 characters"]
    assert validate("abcde", schema) == ["$: must be at most 4 characters"]
    assert validate("AB", schema) == ["$: must match pattern '^[a-z]+$'"]


def test_enum_and_bounds():
    schema = {"type": "integer", "minimum": 1, "maximum": 3}
    assert validate(0, schema) == ["$: must be >= 1"]
    assert validate(4, schema) == ["$: must be <= 3"]
    assert validate("a", {"enum": ["a", "b"]}) == []


def test_array_item_error_has_index():
    schema = {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1}
    errors = validate([""], schema)
    assert errors == ["$[0]: must be at least 1 characters"]
    assert validate([], schema) == ["$: must contain at least 1 items"]


def test_non_object_type_short_circuits():
    assert validate("x", {"type": "object", "required": ["path"]}) == [
        "$: expected object, got str"
    ]
