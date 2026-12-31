"""Intelligent Multi-Document Boundary Detection & Logical PDF Splitting.

Key guarantees:
  - Supports ANY number of documents in a single PDF (1, 2, 5, 10, 20, or more).
  - Never assumes 1 page = 1 document and never assumes fixed page counts.
  - Combines strong legal/property document structural heuristics (English + Tamil
    headings, document/registration numbers, page-number resets, continuation cues)
    with AI-assisted boundary refinement using a compact per-page digest (efficient
    even on large PDFs).
  - Validates and normalizes final segments so EVERY page 1..N is covered exactly
    once in original order — zero skipped pages, zero duplicate segments.
  - Flags uncertain boundaries clearly so users can review or manually adjust them.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from services.json_validator import parse_ai_json_response

logger = logging.getLogger("ocr_pipeline.document_splitter")

# Batch size for AI boundary detection so large PDFs never blow prompt limits
AI_BOUNDARY_BATCH_PAGES = 35
AI_BOUNDARY_OVERLAP_PAGES = 2
UNCERTAIN_CONFIDENCE_THRESHOLD = 0.7

# Known document heading patterns (English & Tamil). Order does not impose a fixed doc count.
_DOC_HEADING_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Sale Deed", re.compile(r"\b(?:absolute\s+)?sale\s+deed\b|\bdeed\s+of\s+sale\b|விற்பனைப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Gift Deed", re.compile(r"\b(?:settlement\s+)?gift\s+deed\b|\bdeed\s+of\s+gift\b|தானப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Encumbrance Certificate", re.compile(r"\bencumbrance\s+certificate\b|\bcertificate\s+of\s+encumbrance\b|வில்லங்கச்?\s*சான்றிதழ்", re.IGNORECASE)),
    ("Patta and Chitta", re.compile(r"\bpatta\s*(?:&|and|/)\s*chitta\b|\bpatta\s+pass\s*book\b|\bchitta\s+extract\b|பட்டா\s*(?:மற்றும்|/)?\s*சிட்டா|\bextract\s+from\s+patta\b", re.IGNORECASE)),
    ("Patta", re.compile(r"\bpatta\s+no\b|\bland\s+patta\b|^\s*patta\s*$|பட்டா\s*எண்|பட்டா\s*விவரம்", re.IGNORECASE | re.MULTILINE)),
    ("Chitta / Adangal", re.compile(r"\badangal\b|\ba[- ]?register\b|அடங்கல்|சிட்டா", re.IGNORECASE)),
    ("Property Tax Receipt", re.compile(r"\bproperty\s+tax\s*(?:receipt|bill|demand|assessment)\b|\bhouse\s+tax\s+receipt\b|\bmunicipal\s+tax\s+receipt\b|சொத்து\s*வரி\s*ரசீது", re.IGNORECASE)),
    ("Partition Deed", re.compile(r"\bpartition\s+deed\b|\bdeed\s+of\s+partition\b|பாகப்?\s*பிரிவினைப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Settlement Deed", re.compile(r"\bsettlement\s+deed\b|\bdeed\s+of\s+settlement\b|செட்டில்மென்ட்\s*பத்திரம்", re.IGNORECASE)),
    ("Release Deed", re.compile(r"\brelease\s+deed\b|\bdeed\s+of\s+release\b|\brelinquishment\s+deed\b|விடுதலைப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Rectification Deed", re.compile(r"\brectification\s+deed\b|திருத்தப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Mortgage Deed", re.compile(r"\bmortgage\s+deed\b|\bmemorandum\s+of\s+deposit\s+of\s+title\s+deeds?\b|\bmodt\b|அடமானப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Power of Attorney", re.compile(r"\bpower\s+of\s+attorney\b|\bgeneral\s+power\b|\bspecial\s+power\b|பொது\s*அதிகாரப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Lease / Rental Agreement", re.compile(r"\b(?:rental|lease|tenancy)\s+(?:agreement|deed)\b|வாடகை\s*ஒப்பந்தம்|குத்தகைப்?\s*பத்திரம்", re.IGNORECASE)),
    ("Court Document", re.compile(r"\bin\s+the\s+(?:high\s+)?court\s+of\b|\bjudgment\b|\bdecree\b|\bcourt\s+order\b|\bplaint\b|\boriginal\s+suit\b|\bw\.?p\.?\s*no\.?\b|\bo\.?s\.?\s*no\.?\b|\bcivil\s+court\b|நீதிமன்ற\s*உத்தரவு|தீர்ப்பு", re.IGNORECASE)),
    ("Previous Ownership Document", re.compile(r"\b(?:previous\s+ownership\s+(?:document|deed)|parent\s+deed|prior\s+(?:sale|title)\s+deed|antecedent\s+(?:deed|document)|link\s+document|chain\s+of\s+title)\b|முன்\s*ஆவணம்|தாய்\s*பத்திரம்", re.IGNORECASE)),
    ("Legal Heir Certificate", re.compile(r"\blegal\s+heir\s+certificate\b|வாரிசு\s*சான்றிதழ்", re.IGNORECASE)),
    ("Death Certificate", re.compile(r"\bdeath\s+certificate\b|இறப்புச்?\s*சான்றிதழ்", re.IGNORECASE)),
    ("Will / Testament", re.compile(r"\blast\s+will\s+and\s+testament\b|\bwill\s+deed\b|உயில்\s*பத்திரம்", re.IGNORECASE)),
    ("Construction / Sale Agreement", re.compile(r"\bagreement\s+(?:of|for)\s+sale\b|\bconstruction\s+agreement\b|விற்பனை\s*ஒப்பந்தம்", re.IGNORECASE)),
    ("Planning / Building Approval", re.compile(r"\bplanning\s+permission\b|\bbuilding\s+(?:permit|approval|plan)\b|\bcmda\b|\bdtcp\b", re.IGNORECASE)),
    ("Electricity / Utility Bill", re.compile(r"\belectricity\s+(?:bill|receipt)\b|\btangedco\b|\bwater\s+tax\b|\bmetrowater\b", re.IGNORECASE)),
    ("Loan Document", re.compile(r"\bloan\s+(?:application|agreement|sanction\s+letter)\b|\bsanction\s+letter\b", re.IGNORECASE)),
    ("Bank Statement", re.compile(r"\bbank\s+statement\b|\baccount\s+statement\b|\bstatement\s+of\s+account\b", re.IGNORECASE)),
    ("Affidavit", re.compile(r"\baffidavit\b|உறுதிமொழிப்?\s*பத்திரம்", re.IGNORECASE)),
]

# Document / registration / receipt identifier extractors
_ID_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(?:document|doc|reg(?:istration)?|deed)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,28})", re.IGNORECASE),
    re.compile(r"\b(?:ec|certificate|cert)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,28})", re.IGNORECASE),
    re.compile(r"\b(?:patta|receipt|assessment|bill)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,28})", re.IGNORECASE),
    re.compile(r"\b(?:o\.?s\.?|w\.?p\.?|case|suit|c\.?s\.?)\s*(?:no\.?|number)\s*[:\-]?\s*([A-Z0-9][A-Z0-9/\-]{2,28})", re.IGNORECASE),
]

# Document date & party name extractors (used as contextual boundary signals)
_DATE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.](?:19|20)\d{2})\b"),
    re.compile(r"\b((?:19|20)\d{2}[/\-.]\d{1,2}[/\-.]\d{1,2})\b"),
    re.compile(
        r"\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[,\s]+(?:19|20)\d{2})\b",
        re.IGNORECASE,
    ),
]
_PARTY_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\b(?:seller|vendor|buyer|purchaser|donor|donee|settlor|settlee|executant|claimant|mortgagor|mortgagee|landlord|tenant|petitioner|respondent|plaintiff|defendant|paid\s+by|owner)\s*[:\-]\s*([^\n,;]{2,48})",
        re.IGNORECASE,
    ),
]

_PAGE_NUM_RESET_RE = re.compile(
    r"(?:\bpage\s*1\s*(?:of|/)\s*\d+\b|\bsheet\s*1\s*(?:of|/)\s*\d+\b|^\s*1\s*/\s*\d+\s*$|பக்கம்\s*1\s*(?:/|ல்))",
    re.IGNORECASE | re.MULTILINE,
)
_PAGE_NUM_CONTINUATION_RE = re.compile(
    r"(?:\bpage\s*(?:[2-9]|\d{2,})\s*(?:of|/)\s*\d+\b|\bsheet\s*(?:[2-9]|\d{2,})\s*(?:of|/)\s*\d+\b|^\s*(?:[2-9]|\d{2,})\s*/\s*\d+\s*$|பக்கம்\s*(?:[2-9]|\d{2,})\s*(?:/|ல்))",
    re.IGNORECASE | re.MULTILINE,
)
_CONTINUATION_SECTION_RE = re.compile(
    r"(?:\bschedule\s+(?:of\s+property|a|b|c|property)\b|\bboundaries\s*[:\-]|\bin\s+witness\s+whereof\b|\bwitness(?:es)?\s*[:\-]|\bexecutant\b|\bcontinued\s+from\b|\bsignature\s+of\s+(?:the\s+)?(?:vendor|purchaser|seller|buyer|donor|donee)\b)",
    re.IGNORECASE,
)
_NEW_DOC_OPENER_RE = re.compile(
    r"(?:\bindia\s+non\s+judicial\b|\be[- ]?stamp\b|\bcertificate\s+no\.?\s*:\s*IN-|\bgovernment\s+of\s+(?:tamil\s*nadu|india|karnataka|kerala|andhra|telangana|maharashtra)\b|\bsub[- ]?registrar(?:'s)?\s+office\b|\bdepartment\s+of\s+registration\b|\bregistration\s+department\b|\brevenue\s+department\b|\bthis\s+(?:deed|indenture|agreement)\s+(?:of\s+\w+\s+)?is\s+(?:made|executed)\b)",
    re.IGNORECASE,
)

BOUNDARY_SYSTEM_INSTRUCTION = (
    "You are a legal/property PDF document boundary detection expert. "
    "You are given a sequential digest of pages from ONE uploaded PDF that may contain "
    "1, 2, 5, 10, 20, or more distinct documents (e.g., Sale Deed, Gift Deed, Encumbrance "
    "Certificate, Patta and Chitta, Property Tax Receipt, Previous Ownership Deeds, Court "
    "Documents, etc.). Each document may span 1 page or many pages.\n"
    "YOUR JOB:\n"
    "  - Group consecutive pages belonging to the SAME individual document.\n"
    "  - Start a NEW segment ONLY when a genuinely new document begins (new document heading, "
    "new registration/e-stamp/certificate header, new document number, page numbering reset to "
    "Page 1, or clearly different document type/parties).\n"
    "  - DO NOT split a single multi-page document just because a later page has Schedule of "
    "Property, Boundaries, Signatures, Witnesses, Stamp endorsement, Registration certificate "
    "endorsement, or mentions another document type in body clauses (e.g., a Sale Deed mentioning "
    "a prior Sale Deed or Encumbrance Certificate is STILL part of the Sale Deed!).\n"
    "  - DO NOT assume 1 page = 1 document.\n"
    "  - DO NOT skip any page. Every page in the provided range must belong to exactly one segment.\n"
    "  - DO NOT create overlapping or duplicate segments.\n"
    "  - If a boundary is uncertain (e.g., unreadable/blank page or ambiguous transition), mark "
    "uncertain: true and confidence < 0.7 with a concise reason.\n"
    "  - Return ONLY raw valid JSON matching the requested schema."
)


def _extract_doc_ids(text: str) -> list[str]:
    found: list[str] = []
    # Prioritize top portion where official document headers live
    head = (text or "")[:1500]
    for pattern in _ID_PATTERNS:
        for match in pattern.finditer(head):
            val = match.group(1).strip().upper().rstrip(".,;:")
            # Ignore trivial numbers like "1" or "OF"
            if len(val) >= 3 and any(ch.isdigit() for ch in val) and val not in found:
                found.append(val)
    return found[:4]


def _extract_doc_dates(text: str) -> list[str]:
    found: list[str] = []
    head = (text or "")[:1500]
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(head):
            val = re.sub(r"\s+", " ", match.group(1).strip())
            if val and val not in found:
                found.append(val)
    return found[:3]


def _extract_party_names(text: str) -> list[str]:
    found: list[str] = []
    head = (text or "")[:1800]
    for pattern in _PARTY_PATTERNS:
        for match in pattern.finditer(head):
            val = re.sub(r"\s+", " ", match.group(1).strip()).rstrip(".,;:")
            if len(val) >= 2 and val.lower() not in {p.lower() for p in found}:
                found.append(val)
    return found[:4]


def _extract_heading_types(text: str) -> tuple[list[str], list[str]]:
    """Return (heading_hits_in_top_lines, body_hits_in_full_text)."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    top_text = "\n".join(lines[:14])[:1200]
    heading_hits: list[str] = []
    for label, pattern in _DOC_HEADING_PATTERNS:
        if pattern.search(top_text):
            heading_hits.append(label)

    # Also detect secondary types across full page just for digest context
    body_hits: list[str] = []
    sample_body = (text or "")[:3000]
    for label, pattern in _DOC_HEADING_PATTERNS:
        if label not in heading_hits and pattern.search(sample_body):
            body_hits.append(label)

    return heading_hits, body_hits


def _analyze_page_signals(page: dict[str, Any]) -> dict[str, Any]:
    text = page.get("text") or ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    top_text = "\n".join(lines[:12])[:900]
    full_head = text[:1800]

    heading_hits, body_hits = _extract_heading_types(text)
    doc_ids = _extract_doc_ids(text)
    doc_dates = _extract_doc_dates(text)
    parties = _extract_party_names(text)
    has_page_reset = bool(_PAGE_NUM_RESET_RE.search(top_text) or _PAGE_NUM_RESET_RE.search(text[-400:]))
    has_page_cont = bool(_PAGE_NUM_CONTINUATION_RE.search(top_text) or _PAGE_NUM_CONTINUATION_RE.search(text[-400:]))
    has_cont_section = bool(_CONTINUATION_SECTION_RE.search(full_head))
    has_new_doc_opener = bool(_NEW_DOC_OPENER_RE.search(top_text))

    opening_preview = "\n".join(lines[:8])[:550]
    closing_preview = "\n".join(lines[-4:])[:280] if len(lines) > 8 else ""

    return {
        "page_number": int(page["page_number"]),
        "source": page.get("source", "digital"),
        "readable": bool(page.get("readable", False)),
        "char_count": len(text),
        "heading_hits": heading_hits,
        "body_hits": body_hits[:3],
        "doc_ids": doc_ids,
        "doc_dates": doc_dates,
        "parties": parties,
        "has_page_reset": has_page_reset,
        "has_page_cont": has_page_cont,
        "has_cont_section": has_cont_section,
        "has_new_doc_opener": has_new_doc_opener,
        "opening_preview": opening_preview,
        "closing_preview": closing_preview,
        "warning": page.get("warning"),
    }


def _heuristic_segment_pages(pages: list[dict[str, Any]], signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Conservative heuristic segmentation when AI boundary refinement is unavailable or fails."""
    if not pages:
        return []
    if len(pages) == 1:
        hint = signals[0]["heading_hits"][0] if signals[0]["heading_hits"] else (
            signals[0]["body_hits"][0] if signals[0]["body_hits"] else "Document"
        )
        return [
            {
                "start_page": 1,
                "end_page": 1,
                "detected_type_hint": hint,
                "confidence": 0.9 if signals[0]["readable"] else 0.4,
                "uncertain": not signals[0]["readable"],
                "reason": "Single-page PDF." if signals[0]["readable"] else "Single page with limited readability.",
            }
        ]

    segments: list[dict[str, Any]] = []
    cur_start = signals[0]["page_number"]
    cur_type = signals[0]["heading_hits"][0] if signals[0]["heading_hits"] else (
        signals[0]["body_hits"][0] if signals[0]["body_hits"] else "Unknown Document"
    )
    cur_ids = set(signals[0]["doc_ids"])
    cur_dates = set(signals[0]["doc_dates"])
    cur_parties = {p.lower() for p in signals[0]["parties"]}
    cur_reason = "Start of PDF."
    cur_confidence = 0.85 if signals[0]["readable"] else 0.5
    cur_uncertain = not signals[0]["readable"]

    for idx in range(1, len(signals)):
        sig = signals[idx]
        prev_sig = signals[idx - 1]
        pn = sig["page_number"]

        # Never start a new document on a blank or unreadable page
        if not sig["readable"] or sig["source"] == "blank":
            cur_uncertain = True
            cur_confidence = min(cur_confidence, 0.55)
            continue

        new_heading = sig["heading_hits"][0] if sig["heading_hits"] else None
        new_ids = set(sig["doc_ids"])
        new_dates = set(sig["doc_dates"])
        new_parties = {p.lower() for p in sig["parties"]}
        shared_id = bool(cur_ids and new_ids and cur_ids.intersection(new_ids))
        conflicting_id = bool(cur_ids and new_ids and not shared_id)
        shared_party = bool(cur_parties and new_parties and cur_parties.intersection(new_parties))
        conflicting_parties = bool(cur_parties and new_parties and not shared_party)
        conflicting_dates = bool(cur_dates and new_dates and not cur_dates.intersection(new_dates))

        score = 0.0
        reasons: list[str] = []

        # Strong continuation protections
        if shared_id:
            score -= 3.0
        if sig["has_page_cont"]:
            score -= 2.5
        if sig["has_cont_section"] and not new_heading and not sig["has_new_doc_opener"]:
            score -= 2.0

        # Strong new-document indicators
        if sig["has_page_reset"] and not (prev_sig["has_page_reset"] and not new_heading):
            score += 2.2
            reasons.append("page numbering reset to Page 1")

        if sig["has_new_doc_opener"]:
            score += 1.8
            reasons.append("new official/registration header detected")

        if new_heading:
            if new_heading != cur_type:
                score += 2.4
                reasons.append(f"new document heading '{new_heading}'")
            elif conflicting_id or sig["has_page_reset"] or sig["has_new_doc_opener"]:
                # Same type (e.g., two separate Sale Deeds / previous ownership deeds)
                score += 2.0
                reasons.append(f"new '{new_heading}' with distinct identifiers/header")

        if conflicting_id:
            score += 1.6
            reasons.append(f"document ID changed ({', '.join(sorted(new_ids)[:2])})")

        if conflicting_parties and (conflicting_dates or new_heading or sig["has_new_doc_opener"]):
            score += 0.9
            reasons.append("different party names detected")
        elif conflicting_dates and new_heading:
            score += 0.6
            reasons.append("different document date detected")

        # Do NOT split purely on a heading if continuation cue dominates unless score is clearly strong
        if score >= 2.0:
            segments.append(
                {
                    "start_page": cur_start,
                    "end_page": prev_sig["page_number"],
                    "detected_type_hint": cur_type,
                    "confidence": round(cur_confidence, 2),
                    "uncertain": cur_uncertain or cur_confidence < UNCERTAIN_CONFIDENCE_THRESHOLD,
                    "reason": cur_reason,
                }
            )
            cur_start = pn
            cur_type = new_heading or (sig["body_hits"][0] if sig["body_hits"] else "Unknown Document")
            cur_ids = set(new_ids)
            cur_dates = set(new_dates)
            cur_parties = set(new_parties)
            cur_reason = f"New document started at page {pn}: " + "; ".join(reasons) + "."
            cur_confidence = min(0.92, 0.55 + score * 0.08)
            cur_uncertain = score < 2.8
        else:
            if cur_type == "Unknown Document" and new_heading:
                cur_type = new_heading
            cur_ids.update(new_ids)
            cur_dates.update(new_dates)
            cur_parties.update(new_parties)
            if 0.8 <= score < 2.0:
                # Ambiguous transition worth flagging for manual check
                cur_uncertain = True
                cur_confidence = min(cur_confidence, 0.65)

    segments.append(
        {
            "start_page": cur_start,
            "end_page": signals[-1]["page_number"],
            "detected_type_hint": cur_type,
            "confidence": round(cur_confidence, 2),
            "uncertain": cur_uncertain or cur_confidence < UNCERTAIN_CONFIDENCE_THRESHOLD,
            "reason": cur_reason,
        }
    )
    return segments


def _build_boundary_prompt(batch_signals: list[dict[str, Any]], total_pages: int) -> str:
    start_p = batch_signals[0]["page_number"]
    end_p = batch_signals[-1]["page_number"]
    digest_lines: list[dict[str, Any]] = []
    for sig in batch_signals:
        digest_lines.append(
            {
                "page": sig["page_number"],
                "source": sig["source"],
                "readable": sig["readable"],
                "chars": sig["char_count"],
                "headings": sig["heading_hits"],
                "other_terms": sig["body_hits"],
                "ids": sig["doc_ids"],
                "dates": sig["doc_dates"],
                "parties": sig["parties"],
                "page_reset_to_1": sig["has_page_reset"],
                "page_continuation": sig["has_page_cont"],
                "continuation_section": sig["has_cont_section"],
                "official_opener": sig["has_new_doc_opener"],
                "top_text": sig["opening_preview"],
                "bottom_text": sig["closing_preview"],
            }
        )

    schema = {
        "documents": [
            {
                "start_page": start_p,
                "end_page": end_p,
                "detected_type_hint": "Sale Deed",
                "confidence": 0.92,
                "uncertain": False,
                "reason": "Starts with Sale Deed heading and e-stamp certificate; continues through schedule and witnesses.",
            }
        ]
    }
    return (
        f"PDF has {total_pages} total pages. Analyze pages {start_p} to {end_p} below and return "
        f"ONLY the individual document segments covering pages {start_p} through {end_p} in order.\n\n"
        f"Return ONLY valid JSON matching:\n{json.dumps(schema, indent=2)}\n\n"
        f"Page Digest ({start_p}–{end_p}):\n{json.dumps(digest_lines, ensure_ascii=False, indent=2)}"
    )


def _ai_detect_boundaries(
    signals: list[dict[str, Any]],
    total_pages: int,
    provider: Any,
) -> list[dict[str, Any]]:
    """Use the existing AI provider on compact page digests (batched for large PDFs)."""
    all_raw: list[dict[str, Any]] = []
    if len(signals) <= AI_BOUNDARY_BATCH_PAGES:
        raw, _ = provider.generate_with_prompt(
            BOUNDARY_SYSTEM_INSTRUCTION,
            _build_boundary_prompt(signals, total_pages),
        )
        parsed = parse_ai_json_response(raw)
        docs = parsed.get("documents")
        if not isinstance(docs, list) or not docs:
            raise ValueError("AI boundary detector returned an empty or invalid 'documents' list.")
        return docs

    # Batched sliding windows for very large PDFs
    step = AI_BOUNDARY_BATCH_PAGES - AI_BOUNDARY_OVERLAP_PAGES
    start_idx = 0
    while start_idx < len(signals):
        end_idx = min(len(signals), start_idx + AI_BOUNDARY_BATCH_PAGES)
        batch = signals[start_idx:end_idx]
        raw, _ = provider.generate_with_prompt(
            BOUNDARY_SYSTEM_INSTRUCTION,
            _build_boundary_prompt(batch, total_pages),
        )
        parsed = parse_ai_json_response(raw)
        docs = parsed.get("documents")
        if not isinstance(docs, list) or not docs:
            raise ValueError(f"AI boundary detector returned invalid output for pages {batch[0]['page_number']}–{batch[-1]['page_number']}.")

        batch_start_page = batch[0]["page_number"]
        batch_end_page = batch[-1]["page_number"]

        for entry in docs:
            if not isinstance(entry, dict):
                continue
            try:
                sp = int(entry.get("start_page"))
                ep = int(entry.get("end_page"))
            except (TypeError, ValueError):
                continue
            # Merge overlap carefully: if this entry starts inside the previous window's tail
            if all_raw and sp <= all_raw[-1]["end_page"] and sp >= batch_start_page:
                prev = all_raw[-1]
                prev_hint = str(prev.get("detected_type_hint") or "").strip().lower()
                cur_hint = str(entry.get("detected_type_hint") or "").strip().lower()
                if prev_hint and prev_hint == cur_hint:
                    prev["end_page"] = max(prev["end_page"], min(ep, batch_end_page))
                    continue
                sp = prev["end_page"] + 1
            if sp > ep or sp > batch_end_page:
                continue
            all_raw.append(
                {
                    **entry,
                    "start_page": max(batch_start_page, sp),
                    "end_page": min(batch_end_page, ep),
                }
            )

        if end_idx >= len(signals):
            break
        start_idx += step

    return all_raw


def validate_and_normalize_segments(
    raw_segments: list[dict[str, Any]],
    total_pages: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Guarantee exact, non-overlapping, gap-free coverage of pages 1..total_pages.

    Returns (normalized_segments, warnings).
    """
    if total_pages <= 0:
        return [], []

    warnings: list[str] = []
    parsed: list[dict[str, Any]] = []
    seen_ranges: set[tuple[int, int]] = set()

    for item in raw_segments or []:
        if not isinstance(item, dict):
            continue
        try:
            sp = int(item.get("start_page"))
            ep = int(item.get("end_page"))
        except (TypeError, ValueError):
            warnings.append("Ignored an invalid boundary segment with non-numeric page numbers.")
            continue

        if sp > ep:
            sp, ep = ep, sp
        sp = max(1, min(total_pages, sp))
        ep = max(1, min(total_pages, ep))

        if (sp, ep) in seen_ranges:
            warnings.append(f"Removed duplicate document boundary detected for pages {format_page_range(sp, ep)}.")
            continue
        seen_ranges.add((sp, ep))

        conf_raw = item.get("confidence", 0.8)
        try:
            conf = float(conf_raw)
            conf = max(0.0, min(1.0, conf))
        except (TypeError, ValueError):
            conf = 0.7

        hint = str(item.get("detected_type_hint") or item.get("label") or "Document").strip() or "Document"
        reason = str(item.get("reason") or "").strip()
        uncertain = bool(item.get("uncertain", False)) or conf < UNCERTAIN_CONFIDENCE_THRESHOLD

        parsed.append(
            {
                "start_page": sp,
                "end_page": ep,
                "detected_type_hint": hint,
                "confidence": round(conf, 2),
                "uncertain": uncertain,
                "reason": reason,
            }
        )

    if not parsed:
        warnings.append("Could not determine distinct document boundaries; grouped entire PDF as a single document.")
        return [
            {
                "document_index": 1,
                "start_page": 1,
                "end_page": total_pages,
                "page_numbers": list(range(1, total_pages + 1)),
                "page_range_label": format_page_range(1, total_pages),
                "detected_type_hint": "Document",
                "confidence": 0.5,
                "uncertain": True,
                "reason": "Fallback single-document grouping covering all pages.",
            }
        ], warnings

    parsed.sort(key=lambda s: (s["start_page"], s["end_page"]))

    fixed: list[dict[str, Any]] = []
    expected_next = 1

    for seg in parsed:
        sp = seg["start_page"]
        ep = seg["end_page"]

        # Resolve gap before current segment (never skip pages!)
        if sp > expected_next:
            gap_start = expected_next
            gap_end = sp - 1
            gap_label = format_page_range(gap_start, gap_end)
            warnings.append(
                f"Page(s) {gap_label} were not assigned by boundary detection and were preserved automatically. "
                "Please verify boundaries if needed."
            )
            if fixed:
                fixed[-1]["end_page"] = gap_end
                fixed[-1]["uncertain"] = True
                fixed[-1]["confidence"] = min(fixed[-1]["confidence"], 0.6)
            else:
                fixed.append(
                    {
                        "start_page": gap_start,
                        "end_page": gap_end,
                        "detected_type_hint": "Unclassified Section",
                        "confidence": 0.45,
                        "uncertain": True,
                        "reason": f"Automatically preserved unassigned leading page(s) {gap_label}.",
                    }
                )
            expected_next = sp

        # Resolve overlap (never duplicate pages across documents!)
        if sp < expected_next:
            if ep < expected_next:
                warnings.append(
                    f"Skipped overlapping duplicate segment ({format_page_range(sp, ep)}) already covered by an earlier document."
                )
                continue
            warnings.append(
                f"Adjusted overlapping start page from {sp} to {expected_next} to avoid duplicating page content."
            )
            sp = expected_next
            seg["uncertain"] = True

        fixed.append({**seg, "start_page": sp, "end_page": ep})
        expected_next = ep + 1

    # Preserve any trailing unassigned pages
    if expected_next <= total_pages:
        tail_label = format_page_range(expected_next, total_pages)
        warnings.append(
            f"Trailing page(s) {tail_label} were not assigned by boundary detection and were attached to the last document."
        )
        fixed[-1]["end_page"] = total_pages
        fixed[-1]["uncertain"] = True
        fixed[-1]["confidence"] = min(fixed[-1]["confidence"], 0.6)

    normalized: list[dict[str, Any]] = []
    for idx, seg in enumerate(fixed, start=1):
        sp = seg["start_page"]
        ep = seg["end_page"]
        page_nums = list(range(sp, ep + 1))
        entry = {
            "document_index": idx,
            "start_page": sp,
            "end_page": ep,
            "page_numbers": page_nums,
            "page_range_label": format_page_range(sp, ep),
            "detected_type_hint": seg["detected_type_hint"],
            "confidence": seg["confidence"],
            "uncertain": seg["uncertain"],
            "reason": seg["reason"] or f"Pages {format_page_range(sp, ep)}.",
        }
        if entry["uncertain"]:
            warnings.append(
                f"Document {idx} (Pages {entry['page_range_label']}): boundary is uncertain — manual review recommended."
            )
        normalized.append(entry)

    return normalized, _dedupe_strings(warnings)


def _dedupe_strings(items: list[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        if item and item not in out:
            out.append(item)
    return out


def format_page_range(start_page: int, end_page: int) -> str:
    if start_page == end_page:
        return f"{start_page}"
    return f"{start_page}–{end_page}"


def detect_document_boundaries(
    pages: list[dict[str, Any]],
    provider: Any | None = None,
) -> dict[str, Any]:
    """Detect individual document boundaries inside an extracted PDF page list.

    Returns:
        {
            "segments": [...],
            "boundary_method": "ai" | "single_page" | "heuristic" | "heuristic_fallback",
            "warnings": [...],
            "signals": [...],
        }
    """
    total_pages = len(pages)
    if total_pages == 0:
        return {"segments": [], "boundary_method": "empty", "warnings": [], "signals": []}

    signals = [_analyze_page_signals(p) for p in pages]
    warnings: list[str] = []

    if total_pages == 1:
        raw = _heuristic_segment_pages(pages, signals)
        segments, val_warnings = validate_and_normalize_segments(raw, total_pages)
        return {
            "segments": segments,
            "boundary_method": "single_page",
            "warnings": val_warnings,
            "signals": signals,
        }

    # Try AI-assisted boundary detection when a configured provider is available
    provider_ready = False
    if provider is not None:
        try:
            provider_ready, _ = provider.is_configured()
        except Exception:
            provider_ready = False

    boundary_method = "heuristic"
    raw_segments: list[dict[str, Any]] | None = None

    if provider_ready:
        try:
            raw_segments = _ai_detect_boundaries(signals, total_pages, provider)
            boundary_method = "ai"
        except Exception as exc:
            logger.warning("AI boundary detection failed; falling back to heuristic splitter: %s", exc)
            warnings.append(
                f"AI boundary detection was unavailable ({exc}); used structural heuristics instead. "
                "Please review detected boundaries."
            )
            boundary_method = "heuristic_fallback"

    if raw_segments is None:
        raw_segments = _heuristic_segment_pages(pages, signals)

    segments, val_warnings = validate_and_normalize_segments(raw_segments, total_pages)
    return {
        "segments": segments,
        "boundary_method": boundary_method,
        "warnings": _dedupe_strings(warnings + val_warnings),
        "signals": signals,
    }


def group_pages_into_documents(
    pages: list[dict[str, Any]],
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group extracted page texts into independent logical documents preserving page order."""
    page_map = {int(p["page_number"]): p for p in pages}
    grouped: list[dict[str, Any]] = []

    for idx, seg in enumerate(segments, start=1):
        sp = int(seg["start_page"])
        ep = int(seg["end_page"])
        doc_pages = [page_map[pn] for pn in range(sp, ep + 1) if pn in page_map]

        text_blocks: list[str] = []
        raw_plain_blocks: list[str] = []
        page_warnings: list[str] = []
        unreadable_pages: list[int] = []
        sources: set[str] = set()

        for p in doc_pages:
            pn = int(p["page_number"])
            p_text = (p.get("text") or "").strip()
            sources.add(str(p.get("source") or "digital"))
            if not p.get("readable", False):
                unreadable_pages.append(pn)
            if p.get("warning"):
                page_warnings.append(str(p["warning"]))
            if p_text:
                text_blocks.append(f"--- Original PDF Page {pn} ---\n{p_text}")
                raw_plain_blocks.append(p_text)

        grouped.append(
            {
                "document_index": idx,
                "start_page": sp,
                "end_page": ep,
                "page_numbers": [int(p["page_number"]) for p in doc_pages],
                "page_range_label": format_page_range(sp, ep),
                "page_count": len(doc_pages),
                "detected_type_hint": seg.get("detected_type_hint") or "Document",
                "confidence": float(seg.get("confidence", 0.8)),
                "uncertain": bool(seg.get("uncertain", False)) or bool(unreadable_pages),
                "boundary_reason": seg.get("reason") or "",
                "sources": sorted(sources),
                "unreadable_pages": unreadable_pages,
                "page_warnings": page_warnings,
                "combined_text": "\n\n".join(raw_plain_blocks),
                "traceable_text": "\n\n".join(text_blocks),
                "char_count": sum(len(b) for b in raw_plain_blocks),
            }
        )

    return grouped
