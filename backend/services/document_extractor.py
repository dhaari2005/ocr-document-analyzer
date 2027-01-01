"""Document type detection and generic structured JSON extraction for any document type.

The AI (via an AIProvider) returns a JSON object describing the document. This
module owns the canonical document-type list, the extraction prompt, and a
deterministic normalizer that turns the AI output into a stable, predictable
JSON structure used by the case pipeline and the user interface.
"""

from __future__ import annotations

import json
from typing import Any

from services.json_validator import parse_json_object

CANONICAL_DOCUMENT_TYPES: tuple[str, ...] = (
    "Sale Deed",
    "Gift Deed",
    "Patta",
    "Patta and Chitta",
    "Chitta / Adangal",
    "Encumbrance Certificate",
    "Property Tax Receipt",
    "Partition Deed",
    "Settlement Deed",
    "Release Deed",
    "Rectification Deed",
    "Mortgage Deed",
    "Power of Attorney",
    "Lease / Rental Agreement",
    "Sale Agreement",
    "Court Document",
    "Legal Heir Certificate",
    "Death Certificate",
    "Will",
    "Affidavit",
    "Planning / Building Approval",
    "Utility Bill",
    "Loan Document",
    "Bank Statement",
    "Identity Proof",
    "Other",
)

_EXACT_TYPE_ALIASES: dict[str, str] = {
    "ec": "Encumbrance Certificate",
    "e.c.": "Encumbrance Certificate",
    "e.c": "Encumbrance Certificate",
    "ec certificate": "Encumbrance Certificate",
    "poa": "Power of Attorney",
    "patta chitta": "Patta and Chitta",
    "patta & chitta": "Patta and Chitta",
    "adangal": "Chitta / Adangal",
    "chitta": "Chitta / Adangal",
    "a register": "Chitta / Adangal",
    "a-register": "Chitta / Adangal",
    "rental agreement": "Lease / Rental Agreement",
    "rent agreement": "Lease / Rental Agreement",
    "lease agreement": "Lease / Rental Agreement",
    "lease deed": "Lease / Rental Agreement",
    "rental": "Lease / Rental Agreement",
    "lease": "Lease / Rental Agreement",
    "sale": "Sale Deed",
    "gift": "Gift Deed",
    "partition": "Partition Deed",
    "settlement": "Settlement Deed",
    "release": "Release Deed",
    "mortgage": "Mortgage Deed",
    "rectification": "Rectification Deed",
    "will": "Will",
    "affidavit": "Affidavit",
    "patta passbook": "Patta",
    "house tax receipt": "Property Tax Receipt",
    "tax receipt": "Property Tax Receipt",
    "electricity bill": "Utility Bill",
    "water bill": "Utility Bill",
    "passbook": "Bank Statement",
    "aadhaar": "Identity Proof",
    "aadhar": "Identity Proof",
    "pan card": "Identity Proof",
    "passport": "Identity Proof",
    "voter id": "Identity Proof",
    "driving licence": "Identity Proof",
    "driving license": "Identity Proof",
}

_TYPE_MATCH_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Patta and Chitta",
        (
            "patta and chitta",
            "patta & chitta",
            "patta-chitta",
            "patta chitta",
            "பட்டா சிட்டா",
            "பட்டா மற்றும் சிட்டா",
        ),
    ),
    (
        "Chitta / Adangal",
        ("chitta", "adangal", "a-register", "a register", "சிட்டா", "அடங்கல்", "நில அடங்கல்"),
    ),
    ("Patta", ("patta", "patta passbook", "பட்டா", "பட்டா புத்தகம்")),
    (
        "Encumbrance Certificate",
        ("encumbrance", "ec certificate", "வில்லங்கம்", "வில்லங்கச் சான்று", "வில்லங்க சான்றிதழ்"),
    ),
    (
        "Sale Agreement",
        (
            "sale agreement",
            "agreement of sale",
            "agreement to sell",
            "agreement for sale",
            "விற்பனை ஒப்பந்தம்",
            "விற்பனை ஒப்பந்தப் பத்திரம்",
        ),
    ),
    (
        "Sale Deed",
        (
            "sale deed",
            "deed of sale",
            "absolute sale",
            "conveyance deed",
            "விற்பனைப் பத்திரம்",
            "விற்பனை பத்திரம்",
            "விற்பனை",
        ),
    ),
    ("Gift Deed", ("gift deed", "deed of gift", "தானப் பத்திரம்", "தான பத்திரம்", "தானம்")),
    ("Partition Deed", ("partition deed", "deed of partition", "partition", "பாகப்பிரிவினை")),
    (
        "Settlement Deed",
        ("settlement deed", "deed of settlement", "settlement", "உடன்பாட்டுப் பத்திரம்", "சமரசப் பத்திரம்"),
    ),
    ("Release Deed", ("release deed", "deed of release", "release", "விடுவிப்புப் பத்திரம்")),
    ("Rectification Deed", ("rectification deed", "rectification", "திருத்தப் பத்திரம்")),
    ("Mortgage Deed", ("mortgage deed", "mortgage", "simple mortgage", "அடமானம்", "அடமானப் பத்திரம்")),
    (
        "Power of Attorney",
        ("power of attorney", "general power of attorney", "special power of attorney", "பொது அதிகாரப் பத்திரம்"),
    ),
    (
        "Lease / Rental Agreement",
        ("lease deed", "lease agreement", "rental agreement", "rent agreement", "lease", "rental", "குத்தகை", "வாடகை"),
    ),
    (
        "Court Document",
        ("court", "petition", "judgment", "decree", "plaint", "written statement", "நீதிமன்றம்", "வழக்கு", "தீர்ப்பு"),
    ),
    (
        "Legal Heir Certificate",
        ("legal heir", "heir certificate", "legal heirs", "வாரிசு சான்றிதழ்", "வாரிசுதாரர்"),
    ),
    ("Death Certificate", ("death certificate", "இறப்புச் சான்றிதழ்", "இறப்பு சான்றிதழ்")),
    ("Will", ("will deed", "last will", "testament", "உயில்", "உயில் பத்திரம்")),
    ("Affidavit", ("affidavit", "பிரமாணப் பத்திரம்", "பிரமாணம்")),
    (
        "Planning / Building Approval",
        (
            "building plan",
            "building approval",
            "planning permission",
            "layout approval",
            "plan approval",
            "கட்டிட அனுமதி",
            "கட்டிட வரைபடம்",
        ),
    ),
    (
        "Utility Bill",
        ("electricity bill", "water bill", "eb bill", "current bill", "utility bill", "மின் கட்டணம்", "குடிநீர் கட்டணம்"),
    ),
    (
        "Loan Document",
        ("loan agreement", "loan document", "sanction letter", "hypothecation", "loan account", "கடன்", "கடன் ஒப்பந்தம்"),
    ),
    ("Bank Statement", ("bank statement", "account statement", "passbook", "வங்கி அறிக்கை", "வங்கிக் கணக்கு")),
    (
        "Identity Proof",
        ("aadhaar", "aadhar", "passport", "pan card", "voter id", "driving licence", "driving license", "identity card", "அடையாள அட்டை"),
    ),
    ("Property Tax Receipt", ("property tax", "house tax", "tax receipt", "சொத்து வரி", "வரி ரசீது")),
)

_TYPE_DETECTION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Patta and Chitta",
        ("patta and chitta", "patta chitta", "பட்டா சிட்டா", "பட்டா மற்றும் சிட்டா"),
    ),
    ("Chitta / Adangal", ("chitta", "adangal", "a-register", "சிட்டா", "அடங்கல்")),
    ("Patta", ("patta", "பட்டா", "patta passbook", "patta number")),
    ("Encumbrance Certificate", ("encumbrance certificate", "encumbrance", "ec certificate", "வில்லங்கச் சான்று", "வில்லங்கம்")),
    (
        "Sale Agreement",
        ("sale agreement", "agreement of sale", "agreement to sell", "agreement for sale", "விற்பனை ஒப்பந்தம்"),
    ),
    ("Sale Deed", ("sale deed", "deed of sale", "conveyance deed", "absolute sale", "விற்பனைப் பத்திரம்", "விற்பனை பத்திரம்")),
    ("Gift Deed", ("gift deed", "deed of gift", "தானப் பத்திரம்", "தான பத்திரம்")),
    ("Partition Deed", ("partition deed", "deed of partition", "பாகப்பிரிவினை")),
    ("Settlement Deed", ("settlement deed", "deed of settlement", "உடன்பாட்டுப் பத்திரம்")),
    ("Release Deed", ("release deed", "deed of release", "விடுவிப்புப் பத்திரம்")),
    ("Rectification Deed", ("rectification deed", "திருத்தப் பத்திரம்")),
    ("Mortgage Deed", ("mortgage deed", "simple mortgage", "அடமானப் பத்திரம்")),
    ("Power of Attorney", ("power of attorney", "general power of attorney", "பொது அதிகாரப் பத்திரம்")),
    ("Lease / Rental Agreement", ("lease deed", "lease agreement", "rental agreement", "rent agreement", "குத்தகை", "வாடகை")),
    ("Court Document", ("court", "petition", "judgment", "decree", "plaint", "நீதிமன்றம்", "வழக்கு")),
    ("Legal Heir Certificate", ("legal heir", "heir certificate", "வாரிசு சான்றிதழ்")),
    ("Death Certificate", ("death certificate", "இறப்புச் சான்றிதழ்")),
    ("Will", ("last will", "will deed", "testament", "உயில்")),
    ("Affidavit", ("affidavit", "பிரமாணப் பத்திரம்")),
    ("Planning / Building Approval", ("building plan", "building approval", "planning permission", "layout approval", "கட்டிட அனுமதி")),
    ("Utility Bill", ("electricity bill", "water bill", "eb bill", "current bill", "மின் கட்டணம்")),
    ("Loan Document", ("loan agreement", "sanction letter", "hypothecation", "கடன் ஒப்பந்தம்")),
    ("Bank Statement", ("bank statement", "account statement", "வங்கி அறிக்கை")),
    ("Identity Proof", ("aadhaar", "aadhar", "passport", "pan card", "voter id", "driving licence", "driving license")),
    ("Property Tax Receipt", ("property tax", "house tax", "tax receipt", "சொத்து வரி", "வரி ரசீது")),
)

DOCUMENT_JSON_SCHEMA: dict[str, Any] = {
    "document_type": "",
    "document_title": None,
    "document_number": None,
    "document_date": None,
    "registration_date": None,
    "owner_name": None,
    "parties": [{"name": None, "role": None, "details": None}],
    "property": {
        "description": None,
        "location": None,
        "village": None,
        "taluk": None,
        "district": None,
        "survey_number": None,
        "patta_number": None,
        "extent": None,
        "boundaries": {"north": None, "south": None, "east": None, "west": None},
    },
    "amounts": [{"label": None, "value": None}],
    "identifiers": [{"label": None, "value": None}],
    "dates": [{"label": None, "value": None}],
    "other_details": {},
    "summary": "",
}

SYSTEM_INSTRUCTION = (
    "You are a legal and land-records document extraction model. "
    "You receive cleaned OCR text of one document and must return ONLY a valid JSON object. "
    "Rules: "
    "(1) Return the exact top-level keys and nesting of the provided schema; never omit keys. "
    "(2) Do NOT invent or guess values. Use null for genuinely missing values and [] for empty lists. "
    "(3) Copy names, numbers, dates, survey numbers, patta numbers, extents, boundaries and amounts "
    "verbatim from the text, preserving Tamil or English exactly as written. "
    "(4) Choose document_type from the allowed list; pick 'Other' when none fits. "
    "(5) Keep summary factual, based only on the text, and under 60 words. "
    "(6) If the document spans multiple blocks or pages, analyze the entire text and return ONE merged JSON object. "
    "(7) Do NOT wrap the output in markdown code fences or add any commentary."
)

_CANONICAL_TOP_LEVEL_KEYS: tuple[str, ...] = (
    "document_type",
    "document_title",
    "document_number",
    "document_date",
    "registration_date",
    "owner_name",
    "parties",
    "property",
    "amounts",
    "identifiers",
    "dates",
    "other_details",
    "summary",
)

_TOP_LEVEL_ALIASES: dict[str, tuple[str, ...]] = {
    "document_type": ("document_type", "doc_type", "type", "document_category"),
    "document_title": ("document_title", "doc_title", "title"),
    "document_number": ("document_number", "document_no", "doc_no", "doc_number", "deed_number"),
    "document_date": ("document_date", "date_of_document", "deed_date", "execution_date"),
    "registration_date": ("registration_date", "date_of_registration", "registered_date"),
    "owner_name": ("owner_name", "current_owner", "property_owner", "land_owner", "patta_holder"),
    "summary": ("summary", "document_summary", "executive_summary", "overview"),
}

_PARTY_ALIASES: tuple[tuple[str, str], ...] = (
    ("seller_name", "Seller"),
    ("vendor_name", "Seller"),
    ("executant", "Seller"),
    ("transferor", "Seller"),
    ("buyer_name", "Buyer"),
    ("purchaser_name", "Buyer"),
    ("transferee", "Buyer"),
    ("donor_name", "Donor"),
    ("donee_name", "Donee"),
    ("landlord_name", "Landlord"),
    ("tenant_name", "Tenant"),
    ("lessor_name", "Lessor"),
    ("lessee_name", "Lessee"),
    ("mortgagor_name", "Mortgagor"),
    ("mortgagee_name", "Mortgagee"),
    ("lender_name", "Lender"),
    ("borrower_name", "Borrower"),
)

_AMOUNT_ALIASES: tuple[tuple[str, str], ...] = (
    ("sale_amount", "Sale Amount"),
    ("consideration_amount", "Consideration Amount"),
    ("loan_amount", "Loan Amount"),
    ("tax_amount", "Tax Amount"),
    ("market_value", "Market Value"),
    ("total_amount", "Total Amount"),
    ("rent_amount", "Rent Amount"),
    ("deposit_amount", "Deposit Amount"),
    ("advance_amount", "Advance Amount"),
)

_IDENTIFIER_ALIASES: tuple[tuple[str, str], ...] = (
    ("document_number", "Document Number"),
    ("registration_number", "Registration Number"),
    ("survey_number", "Survey Number"),
    ("patta_number", "Patta Number"),
    ("property_tax_number", "Property Tax Number"),
    ("application_number", "Application Number"),
    ("reference_number", "Reference Number"),
    ("account_number", "Account Number"),
    ("loan_account_number", "Loan Account Number"),
    ("aadhaar_number", "Aadhaar Number"),
    ("pan_number", "PAN Number"),
    ("gstin", "GSTIN"),
)

_DATE_ALIASES: tuple[tuple[str, str], ...] = (
    ("document_date", "Document Date"),
    ("registration_date", "Registration Date"),
    ("execution_date", "Execution Date"),
    ("issue_date", "Issue Date"),
    ("expiry_date", "Expiry Date"),
)

_PROPERTY_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "description": ("description", "property_description", "property_details", "details"),
    "location": ("location", "property_location", "address", "property_address"),
    "village": ("village", "property_village", "gramam"),
    "taluk": ("taluk", "taluk_name", "property_taluk", "taluka"),
    "district": ("district", "district_name", "property_district"),
    "survey_number": ("survey_number", "survey_no", "survey_numbers", "sy_no", "sy.no", "s_no", "s.no"),
    "patta_number": ("patta_number", "patta_no", "patta_numbers"),
    "extent": ("extent", "property_extent", "area", "land_extent"),
}

_PROPERTY_CONSUMED_KEYS: frozenset[str] = frozenset(
    key for aliases in _PROPERTY_FIELD_ALIASES.values() for key in aliases
) | frozenset(
    {
        "property",
        "boundaries",
        "boundary",
        "property_bounds",
        "property_boundaries",
        "gramam",
    }
)

_CONSUMED_KEYS: frozenset[str] = (
    frozenset(alias for aliases in _TOP_LEVEL_ALIASES.values() for alias in aliases)
    | _PROPERTY_CONSUMED_KEYS
    | frozenset(alias for alias, _ in _PARTY_ALIASES)
    | frozenset(alias for alias, _ in _AMOUNT_ALIASES)
    | frozenset(alias for alias, _ in _IDENTIFIER_ALIASES)
    | frozenset(alias for alias, _ in _DATE_ALIASES)
    | frozenset(
        {
            "parties",
            "amounts",
            "identifiers",
            "dates",
            "other_details",
            "extra_details",
            "additional_details",
            "remarks",
            "notes",
        }
    )
)

_MISSING_MARKERS: frozenset[str] = frozenset(
    {"", "null", "none", "n/a", "na", "nil", "not available", "not found", "unknown", "-", "--"}
)


def normalize_document_type(raw_type: Any) -> str:
    """Map any AI/heuristic document type text to a canonical document type."""
    if raw_type is None:
        return "Other"
    text = " ".join(str(raw_type).strip().split())
    if not text:
        return "Other"
    folded = text.casefold()

    for canonical in CANONICAL_DOCUMENT_TYPES:
        if folded == canonical.casefold():
            return canonical

    alias = _EXACT_TYPE_ALIASES.get(folded)
    if alias:
        return alias

    for canonical, keywords in _TYPE_MATCH_RULES:
        if any(keyword in folded for keyword in keywords):
            return canonical
    return "Other"


def detect_document_type_hint(text: str) -> str:
    """Heuristically detect the document type from the text without any AI call."""
    if not text or not text.strip():
        return "Other"
    lower = text.casefold()
    head = lower[:600]
    best_type = "Other"
    best_score = 0.0

    for doc_type, keywords in _TYPE_DETECTION_KEYWORDS:
        score = 0.0
        for keyword in keywords:
            count = lower.count(keyword)
            if not count:
                continue
            score += min(count, 2)
            if keyword in head:
                score += 2.0
        if score > best_score:
            best_score = score
            best_type = doc_type
    return best_type


def build_document_prompt(text: str, *, type_hint: str = "Other", filename: str = "") -> str:
    schema_json = json.dumps(DOCUMENT_JSON_SCHEMA, indent=2, ensure_ascii=False)
    allowed = ", ".join(CANONICAL_DOCUMENT_TYPES)
    hint = normalize_document_type(type_hint)
    lines = [
        f"Allowed document_type values: {allowed}",
        f"Detected document type hint (verify against the full text): {hint}",
    ]
    if filename:
        lines.append(f"Source file name: {filename}")
    lines.extend(
        [
            "",
            "Return EXACTLY this JSON structure (same keys and nesting):",
            schema_json,
            "",
            "Document text:",
            '"""',
            text,
            '"""',
        ]
    )
    return "\n".join(lines)


def _clean_str(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        text = " ".join(value.split()).strip()
        if not text or text.casefold() in _MISSING_MARKERS:
            return None
        return text
    return None


def _stringify_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return _clean_str(value)
    if isinstance(value, dict):
        if not value:
            return None
        try:
            return _clean_str(json.dumps(value, ensure_ascii=False))
        except (TypeError, ValueError):
            return _clean_str(str(value))
    if isinstance(value, list):
        if not value:
            return None
        scalar_parts: list[str] = []
        all_scalar = True
        for item in value:
            if isinstance(item, (dict, list)):
                all_scalar = False
                break
            part = _stringify_value(item)
            if part is None:
                all_scalar = False
                break
            scalar_parts.append(part)
        if all_scalar and scalar_parts:
            return "; ".join(scalar_parts)
        try:
            return _clean_str(json.dumps(value, ensure_ascii=False))
        except (TypeError, ValueError):
            return _clean_str(str(value))
    return _clean_str(str(value))


def _first_value(mapping: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if key not in mapping:
            continue
        candidate = mapping[key]
        if candidate is None:
            continue
        if isinstance(candidate, str) and not candidate.strip():
            continue
        return candidate
    return None


def _lowered_mapping(data: dict[str, Any]) -> dict[str, Any]:
    return {str(key).strip().casefold(): value for key, value in data.items()}


def _normalize_boundaries(value: Any) -> dict[str, str] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        result: dict[str, str] = {}
        for key, item in value.items():
            key_text = str(key).strip()
            if not key_text:
                continue
            string_value = _stringify_value(item)
            if string_value:
                result[key_text.casefold()] = string_value
        return result or None
    if isinstance(value, list):
        parts = [part for part in (_stringify_value(item) for item in value) if part]
        return {"description": "; ".join(parts)} if parts else None
    text = _stringify_value(value)
    return {"description": text} if text else None


def _normalize_parties(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        items: list[Any] = [value]
    elif isinstance(value, list):
        items = value
    else:
        items = []

    parties: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    known_keys = {
        "name",
        "party_name",
        "full_name",
        "role",
        "capacity",
        "party_type",
        "details",
        "detail",
        "address",
        "relation",
    }

    for item in items:
        name: str | None = None
        role: str | None = None
        details: str | None = None
        if isinstance(item, str):
            name = _clean_str(item)
        elif isinstance(item, dict):
            lowered = _lowered_mapping(item)
            name = _clean_str(lowered.get("name") or lowered.get("party_name") or lowered.get("full_name"))
            role = _clean_str(lowered.get("role") or lowered.get("capacity") or lowered.get("party_type"))
            details = _stringify_value(
                lowered.get("details") or lowered.get("detail") or lowered.get("address") or lowered.get("relation")
            )
            extras: list[str] = []
            for key, raw_value in lowered.items():
                if key in known_keys:
                    continue
                string_value = _stringify_value(raw_value)
                if string_value:
                    extras.append(f"{key}: {string_value}")
            if extras:
                details = "; ".join(part for part in [details, *extras] if part)
        if not (name or role or details):
            continue
        dedupe_key = ((name or "").casefold(), (role or "").casefold())
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        parties.append({"name": name, "role": role, "details": details})
    return parties


def _normalize_entry_list(
    value: Any,
    *,
    default_label: str,
    label_keys: tuple[str, ...] = ("label", "name", "type", "field", "key", "description", "title", "category"),
    value_keys: tuple[str, ...] = ("value", "amount", "number", "no", "detail", "details", "date", "period", "extent"),
) -> list[dict[str, str]]:
    if value is None:
        return []
    if isinstance(value, list):
        items = value
    else:
        items = [value]

    entries: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for item in items:
        label: str | None = None
        entry_value: str | None = None
        extras: list[str] = []
        if isinstance(item, dict):
            lowered = _lowered_mapping(item)
            label = _stringify_value(_first_value(lowered, label_keys))
            entry_value = _stringify_value(_first_value(lowered, value_keys))
            if entry_value is None:
                remaining = [(k, v) for k, v in lowered.items() if k not in label_keys and k not in value_keys]
                if len(remaining) == 1:
                    remaining_key, remaining_value = remaining[0]
                    if label is None:
                        label = remaining_key
                    entry_value = _stringify_value(remaining_value)
                else:
                    for key, raw_value in remaining:
                        string_value = _stringify_value(raw_value)
                        if string_value:
                            extras.append(f"{key}: {string_value}")
                    if extras:
                        entry_value = "; ".join(extras)
        else:
            entry_value = _stringify_value(item)

        if entry_value is None:
            continue
        if not label:
            label = default_label
        dedupe_key = (label.casefold(), entry_value.casefold())
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        entries.append({"label": label, "value": entry_value})
    return entries


def _append_derived_entries(
    entries: list[dict[str, str]],
    lowered: dict[str, Any],
    aliases: tuple[tuple[str, str], ...],
) -> list[dict[str, str]]:
    existing_values = {entry["value"].casefold() for entry in entries}
    for key, label in aliases:
        value = _stringify_value(_first_value(lowered, (key,)))
        if not value or value.casefold() in existing_values:
            continue
        entries.append({"label": label, "value": value})
        existing_values.add(value.casefold())
    return entries


def _normalize_property(lowered: dict[str, Any]) -> dict[str, Any]:
    nested_raw = lowered.get("property")
    nested = _lowered_mapping(nested_raw) if isinstance(nested_raw, dict) else {}

    result: dict[str, Any] = {}
    for field_name, aliases in _PROPERTY_FIELD_ALIASES.items():
        raw_value = _first_value(nested, aliases)
        if raw_value is None:
            raw_value = _first_value(lowered, aliases)
        result[field_name] = _stringify_value(raw_value)

    boundaries_raw = _first_value(nested, ("boundaries", "boundary")) if nested else None
    if boundaries_raw is None:
        boundaries_raw = _first_value(lowered, ("boundaries", "boundary", "property_bounds", "property_boundaries"))
    result["boundaries"] = _normalize_boundaries(boundaries_raw)

    if result["description"] is None and isinstance(nested_raw, str):
        result["description"] = _clean_str(nested_raw)
    return result


def _unwrap_payload(data: dict[str, Any]) -> dict[str, Any]:
    lowered_keys = {str(key).strip().casefold() for key in data}
    known = set(_CANONICAL_TOP_LEVEL_KEYS) | set(_CONSUMED_KEYS)
    if lowered_keys & known:
        return data
    for wrapper in ("document", "data", "result", "extracted_data", "document_details", "extraction"):
        if wrapper in lowered_keys:
            for key, value in data.items():
                if str(key).strip().casefold() == wrapper and isinstance(value, dict):
                    return value
    return data


def normalize_extracted_document(
    data: dict[str, Any],
    *,
    fallback_type_hint: str = "Other",
) -> dict[str, Any]:
    """Normalize AI-extracted JSON into the canonical per-document structure."""
    payload = _unwrap_payload(data) if isinstance(data, dict) else {}
    lowered = _lowered_mapping(payload)

    raw_type = _first_value(lowered, _TOP_LEVEL_ALIASES["document_type"])
    normalized_type = normalize_document_type(raw_type)
    if normalized_type == "Other" and not _clean_str(raw_type):
        normalized_type = normalize_document_type(fallback_type_hint)

    document: dict[str, Any] = {
        "document_type": normalized_type,
        "document_title": _stringify_value(_first_value(lowered, _TOP_LEVEL_ALIASES["document_title"])),
        "document_number": _stringify_value(_first_value(lowered, _TOP_LEVEL_ALIASES["document_number"])),
        "document_date": _stringify_value(_first_value(lowered, _TOP_LEVEL_ALIASES["document_date"])),
        "registration_date": _stringify_value(_first_value(lowered, _TOP_LEVEL_ALIASES["registration_date"])),
        "owner_name": _stringify_value(_first_value(lowered, _TOP_LEVEL_ALIASES["owner_name"])),
    }

    parties = _normalize_parties(lowered.get("parties"))
    existing_party_names = {
        (party["name"] or "").casefold() for party in parties if party.get("name")
    }
    for alias, role in _PARTY_ALIASES:
        name = _stringify_value(_first_value(lowered, (alias,)))
        if not name or name.casefold() in existing_party_names:
            continue
        parties.append({"name": name, "role": role, "details": None})
        existing_party_names.add(name.casefold())
    document["parties"] = parties

    document["property"] = _normalize_property(lowered)

    amounts = _normalize_entry_list(lowered.get("amounts"), default_label="Amount")
    amounts = _append_derived_entries(amounts, lowered, _AMOUNT_ALIASES)
    document["amounts"] = amounts

    identifiers = _normalize_entry_list(lowered.get("identifiers"), default_label="Identifier")
    identifiers = _append_derived_entries(identifiers, lowered, _IDENTIFIER_ALIASES)
    document["identifiers"] = identifiers

    dates = _normalize_entry_list(lowered.get("dates"), default_label="Date")
    dates = _append_derived_entries(dates, lowered, _DATE_ALIASES)
    document["dates"] = dates

    other_details: dict[str, Any] = {}
    for extra_key in ("other_details", "extra_details", "additional_details", "remarks", "notes"):
        extra_raw = lowered.get(extra_key)
        if isinstance(extra_raw, dict):
            for key, value in extra_raw.items():
                cleaned_key = str(key).strip()
                if cleaned_key and cleaned_key.casefold() not in _CONSUMED_KEYS:
                    other_details[cleaned_key] = value
        else:
            string_value = _stringify_value(extra_raw)
            if string_value:
                other_details[extra_key] = string_value
    for key, value in lowered.items():
        if key in _CONSUMED_KEYS or key.startswith("_"):
            continue
        if value is None:
            continue
        if isinstance(value, str):
            value = _clean_str(value)
            if value is None:
                continue
        elif isinstance(value, (list, dict)) and not value:
            continue
        if key not in {k.casefold() for k in other_details}:
            other_details[key] = value
    document["other_details"] = other_details

    document["summary"] = _clean_str(_first_value(lowered, _TOP_LEVEL_ALIASES["summary"])) or ""
    return document


def extract_document_json(
    summarized_text: str,
    provider: Any,
    *,
    filename: str = "",
    type_hint: str = "Other",
) -> dict[str, Any]:
    """Run one AI extraction call for a document and return its normalized JSON."""
    if not isinstance(summarized_text, str) or not summarized_text.strip():
        raise ValueError("Document text is empty; cannot extract JSON.")

    hint = normalize_document_type(type_hint)
    if hint == "Other":
        detected = detect_document_type_hint(summarized_text)
        if detected != "Other":
            hint = detected

    raw_output, model_used = provider.generate_with_prompt(
        SYSTEM_INSTRUCTION,
        build_document_prompt(summarized_text, type_hint=hint, filename=filename),
    )
    parsed = parse_json_object(raw_output)
    document = normalize_extracted_document(parsed, fallback_type_hint=hint)
    return {
        "document": document,
        "model": model_used,
        "type_hint": hint,
        "raw_fields_count": len(parsed),
    }
