"""Strict JSON parsing and validation for real AI model responses."""

from __future__ import annotations

import json
import re
from typing import Any


class InvalidJSONResponseError(ValueError):
    """Raised when an AI model returns text that cannot be parsed as a valid JSON object."""

    def __init__(self, message: str, raw_response: str | None = None):
        super().__init__(message)
        self.raw_response = raw_response


_FENCE_RE = re.compile(r"^\s*```(?:json|JSON)?\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)


def _extract_balanced_json_object(text: str) -> str | None:
    """Find the first balanced top-level JSON object respecting strings and escapes."""
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False

    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        else:
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]
    return None


def parse_ai_json_response(raw: Any) -> dict[str, Any]:
    """Parse an actual AI model response (dict or string) into a validated JSON dict.

    Never fabricates data or returns mock fallbacks. Raises InvalidJSONResponseError
    if the response is empty, malformed, or not a JSON object.
    """
    return _strip_forbidden_summary_keys(parse_json_object(raw))


def parse_json_object(raw: Any) -> dict[str, Any]:
    """Parse an AI model response into a JSON object without stripping any keys."""
    if isinstance(raw, dict):
        return dict(raw)

    if not isinstance(raw, str):
        raise InvalidJSONResponseError(
            f"AI model returned unexpected response type ({type(raw).__name__}). Expected a JSON object or string.",
            raw_response=str(raw),
        )

    cleaned = raw.strip()
    if not cleaned:
        raise InvalidJSONResponseError("AI model returned an empty response.", raw_response=raw)

    fence_match = _FENCE_RE.match(cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as first_err:
        candidate = _extract_balanced_json_object(cleaned)
        if not candidate:
            raise InvalidJSONResponseError(
                f"AI response is not valid JSON: {first_err.msg} (line {first_err.lineno}, column {first_err.colno}).",
                raw_response=raw,
            ) from first_err
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as second_err:
            raise InvalidJSONResponseError(
                f"AI response contains malformed JSON: {second_err.msg} (line {second_err.lineno}, column {second_err.colno}).",
                raw_response=raw,
            ) from second_err

    if not isinstance(parsed, dict):
        raise InvalidJSONResponseError(
            f"Expected a JSON object at top level, but received {type(parsed).__name__}.",
            raw_response=raw,
        )

    return parsed


def _strip_forbidden_summary_keys(data: dict[str, Any]) -> dict[str, Any]:
    """Ensure top-level summary fields are never surfaced."""
    forbidden = {"summary", "document_summary", "executive_summary", "overview"}
    return {k: v for k, v in data.items() if k.lower() not in forbidden}


def inspect_deed_schema(data: dict[str, Any]) -> dict[str, Any]:
    """Inspect whether AI-generated JSON matches Sale Deed or Gift Deed expected keys.

    Does NOT alter, fill, or fabricate any values in `data`.
    """
    sale_keys = [
        "document_type",
        "seller_name",
        "buyer_name",
        "document_number",
        "registration_date",
        "sale_amount",
        "property_location",
        "survey_number",
        "property_extent",
        "boundaries",
        "previous_owner",
        "current_owner",
        "possession_details",
    ]
    gift_keys = [
        "document_type",
        "donor_name",
        "donee_name",
        "relationship",
        "gift_details",
        "document_number",
        "registration_date",
        "survey_number",
        "property_extent",
        "boundaries",
        "acceptance",
        "ownership_transfer",
        "revocation_clause",
    ]

    doc_type = str(data.get("document_type") or "").strip().lower()
    if "sale" in doc_type:
        expected = sale_keys
        matched_schema = "Sale Deed"
    elif "gift" in doc_type:
        expected = gift_keys
        matched_schema = "Gift Deed"
    else:
        return {
            "matched_schema": None,
            "missing_keys": [],
            "schema_valid": False,
        }

    missing = [k for k in expected if k not in data]
    unexpected = [k for k in data.keys() if k not in expected]
    return {
        "matched_schema": matched_schema,
        "expected_key_count": len(expected),
        "actual_key_count": len(data),
        "missing_keys": missing,
        "unexpected_keys": unexpected,
        "schema_valid": len(missing) == 0 and len(unexpected) == 0,
    }
