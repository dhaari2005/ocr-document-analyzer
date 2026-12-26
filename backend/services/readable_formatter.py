"""Converts validated internal AI-generated deed JSON into human-readable plain text.

Rules:
    - Preserves Tamil and English extracted values verbatim.
    - Displays null / empty / missing fields as "Not Found".
    - Maintains exact Sale Deed and Gift Deed field order.
    - Produces plain text ONLY — zero curly braces, zero JSON quotes, zero
      underscore keys, zero raw JSON syntax.
"""

from __future__ import annotations

from typing import Any


SALE_DEED_FIELDS: list[tuple[str, str]] = [
    ("document_type", "Document Type"),
    ("seller_name", "Seller Name"),
    ("buyer_name", "Buyer Name"),
    ("document_number", "Document Number"),
    ("registration_date", "Registration Date"),
    ("sale_amount", "Sale Amount"),
    ("property_location", "Property Location"),
    ("survey_number", "Survey Number"),
    ("property_extent", "Property Extent"),
    ("boundaries", "Boundaries"),
    ("previous_owner", "Previous Owner"),
    ("current_owner", "Current Owner"),
    ("possession_details", "Possession Details"),
]

GIFT_DEED_FIELDS: list[tuple[str, str]] = [
    ("document_type", "Document Type"),
    ("donor_name", "Donor Name"),
    ("donee_name", "Donee Name"),
    ("relationship", "Relationship"),
    ("gift_details", "Gift Details"),
    ("document_number", "Document Number"),
    ("registration_date", "Registration Date"),
    ("survey_number", "Survey Number"),
    ("property_extent", "Property Extent"),
    ("boundaries", "Boundaries"),
    ("acceptance", "Acceptance"),
    ("ownership_transfer", "Ownership Transfer"),
    ("revocation_clause", "Revocation Clause"),
]


def _humanize_key(key: str) -> str:
    """Convert any snake_case key into a readable Title Case label without underscores."""
    cleaned = key.replace("_", " ").replace("-", " ").strip()
    return " ".join(part.capitalize() for part in cleaned.split()) or "Field"


def _format_value(value: Any) -> str:
    """Format scalar, nested dict, or list values as clean human-readable text."""
    if value is None:
        return "Not Found"

    if isinstance(value, bool):
        return "Yes" if value else "No"

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, str):
        text = value.strip()
        if not text or text.lower() in {"null", "none", "n/a"}:
            return "Not Found"
        # Strip accidental surrounding straight quotes if the model returned them
        if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
            text = text[1:-1].strip()
        return text or "Not Found"

    if isinstance(value, list):
        parts = [_format_value(item) for item in value]
        meaningful = [p for p in parts if p != "Not Found"]
        return "; ".join(meaningful) if meaningful else "Not Found"

    if isinstance(value, dict):
        # Flatten nested objects (e.g., boundaries: {north: ..., south: ...}) cleanly without braces
        items: list[str] = []
        for sub_key, sub_val in value.items():
            label = _humanize_key(str(sub_key))
            formatted_sub = _format_value(sub_val)
            items.append(f"{label}: {formatted_sub}")
        return "; ".join(items) if items else "Not Found"

    return str(value).strip() or "Not Found"


def format_deed_json_to_text(data: dict[str, Any]) -> str:
    """Convert validated Sale Deed or Gift Deed JSON into readable plain text lines."""
    if not isinstance(data, dict):
        raise TypeError("Expected a validated JSON dict for readable text conversion.")

    doc_type = str(data.get("document_type") or "").strip().lower()
    if "sale" in doc_type:
        ordered_fields = SALE_DEED_FIELDS
    elif "gift" in doc_type:
        ordered_fields = GIFT_DEED_FIELDS
    else:
        ordered_fields = [(k, _humanize_key(k)) for k in data.keys()]

    lines: list[str] = []
    seen_keys: set[str] = set()

    for key, label in ordered_fields:
        seen_keys.add(key)
        raw_val = data.get(key)
        formatted = _format_value(raw_val)
        lines.append(f"{label}: {formatted}")

    # Include any extra AI-returned fields safely with humanized labels (no underscores)
    for key, raw_val in data.items():
        if key in seen_keys:
            continue
        label = _humanize_key(str(key))
        formatted = _format_value(raw_val)
        lines.append(f"{label}: {formatted}")

    return "\n".join(lines)
