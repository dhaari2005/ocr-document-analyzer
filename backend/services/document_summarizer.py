"""Deterministic, AI-free block-based extractive summarizer for cleaned OCR text.

The goal is to reduce cleaned OCR text size (and therefore AI token usage) without
calling any external service. The document is split into page/section blocks,
lines are broken into sentence units, units are scored with legal/property cue
words, dates, amounts and survey/document identifiers, and the best units are
selected per block under a character budget. Selected units are re-assembled in
original reading order so the result stays coherent for downstream AI extraction.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_DEFAULT_TARGET_RATIO = 0.55
_DEFAULT_MAX_CHARS = 18000
_DEFAULT_MIN_CHARS = 1200
_MIN_BLOCK_CHARS = 200

_PAGE_BREAK_SENTINEL = "__SUMMARIZER_PAGE_BREAK__"
_PAGE_MARKER_RE = re.compile(
    r"^\s*[-–—=_*|]{0,4}\s*(?:page|பக்கம்|பக்க)\s*(?:no\.?|number|எண்)?\s*[:\-]?\s*\d+"
    r"(?:\s*(?:of|/)\s*\d+)?\s*[-–—=_*|]{0,4}\s*$",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?।])\s+(?=[A-Z\u0B80-\u0BFF0-9\"'(])")

_DATE_RE = re.compile(
    r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b"
    r"|\b(?:\d{1,2}\s+)?(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{2,4}\b",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)\s*[\d,]+(?:\.\d{1,2})?", re.IGNORECASE)
_SURVEY_RE = re.compile(r"(?<![a-z])(?:survey|s\.?\s*no\.?|sy\.?\s*no\.?)(?![a-z])|சர்வே", re.IGNORECASE)
_ID_RE = re.compile(
    r"\b(?:doc(?:ument)?\s*(?:no|number)|reg(?:istration)?\s*(?:no|number)|"
    r"patta\s*(?:no|number)|ts\s*no|token)\b|ஆவண\s*எண்|பட்டா\s*எண்",
    re.IGNORECASE,
)

_CUE_TOKENS: tuple[str, ...] = (
    "sale",
    "gift",
    "deed",
    "patta",
    "chitta",
    "adangal",
    "fmb",
    "registration",
    "registered",
    "document",
    "doc no",
    "number",
    "date",
    "dated",
    "amount",
    "rs",
    "inr",
    "₹",
    "value",
    "survey",
    "extent",
    "boundary",
    "boundaries",
    "village",
    "taluk",
    "district",
    "property",
    "schedule",
    "owner",
    "seller",
    "buyer",
    "vendor",
    "purchaser",
    "donor",
    "donee",
    "witness",
    "clause",
    "lease",
    "rent",
    "mortgage",
    "partition",
    "settlement",
    "release",
    "power",
    "attorney",
    "certificate",
    "receipt",
    "tax",
    "encumbrance",
    "period",
    "right",
    "share",
    "name",
    "address",
    "loan",
    "agreement",
    "பத்திரம்",
    "ஆவணம்",
    "பதிவு",
    "எண்",
    "தேதி",
    "தொகை",
    "பெயர்",
    "ஊர்",
    "கிராமம்",
    "வட்டம்",
    "மாவட்டம்",
    "சர்வே",
    "எல்லை",
    "பரப்பு",
    "உரிமை",
    "விற்பனை",
    "தானம்",
    "பட்டா",
    "சிட்டா",
    "அடங்கல்",
    "குத்தகை",
    "வாடகை",
    "அடமானம்",
    "பாகப்பிரிவினை",
)


def _build_cue_patterns(tokens: tuple[str, ...]) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    for token in tokens:
        if token.isascii() and any(ch.isalnum() for ch in token):
            escaped = re.escape(token)
            patterns.append(re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])"))
        else:
            patterns.append(re.compile(re.escape(token)))
    return patterns


_CUE_PATTERNS = _build_cue_patterns(_CUE_TOKENS)


def _normalize_text(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    return normalized.replace("\f", f"\n{_PAGE_BREAK_SENTINEL}\n")


def _merge_paragraphs(paragraphs: list[list[str]], min_block_chars: int = _MIN_BLOCK_CHARS) -> list[list[str]]:
    blocks: list[list[str]] = []
    buffer: list[str] = []
    buffer_len = 0
    for para in paragraphs:
        para_len = sum(len(line) for line in para) + max(0, len(para) - 1)
        if buffer and buffer_len >= min_block_chars:
            blocks.append(buffer)
            buffer = []
            buffer_len = 0
        if buffer:
            buffer.extend(para)
            buffer_len += para_len + 1
        else:
            buffer = list(para)
            buffer_len = para_len
    if buffer:
        blocks.append(buffer)
    return blocks


def _split_blocks(normalized_text: str) -> list[list[str]]:
    pages: list[list[list[str]]] = [[]]
    current_para: list[str] = []

    def close_para() -> None:
        nonlocal current_para
        if current_para:
            pages[-1].append(current_para)
            current_para = []

    for raw_line in normalized_text.split("\n"):
        line = raw_line.strip()
        if line == _PAGE_BREAK_SENTINEL or _PAGE_MARKER_RE.match(line):
            close_para()
            if pages[-1]:
                pages.append([])
            continue
        if not line:
            close_para()
            continue
        current_para.append(line)
    close_para()

    blocks: list[list[str]] = []
    for paragraphs in pages:
        if paragraphs:
            blocks.extend(_merge_paragraphs(paragraphs))
    return blocks


def _score_unit(text: str) -> float:
    lower = text.lower()
    length = len(text)
    score = min(length, 200) / 200.0

    cue_hits = sum(1 for pattern in _CUE_PATTERNS if pattern.search(lower))
    score += min(cue_hits, 8) * 1.1

    if _DATE_RE.search(text):
        score += 1.4
    if _AMOUNT_RE.search(text):
        score += 1.4
    if _SURVEY_RE.search(text):
        score += 1.2
    if _ID_RE.search(text):
        score += 1.2
    if re.search(r"\d", text):
        score += 0.25

    letters = sum(1 for ch in text if ch.isalpha())
    if length and letters / length < 0.25:
        score -= 1.0
    if length < 8:
        score -= 0.8
    if text.isupper() and length >= 8:
        score += 0.4
    return max(score, 0.05)


def _build_units(blocks: list[list[str]]) -> tuple[list[list[dict[str, Any]]], int]:
    units_by_block: list[list[dict[str, Any]]] = []
    seen_norms: set[str] = set()
    total_units = 0

    for lines in blocks:
        block_units: list[dict[str, Any]] = []
        for line_idx, line in enumerate(lines):
            sentences = [part.strip() for part in _SENTENCE_SPLIT_RE.split(line) if part.strip()]
            for sentence in sentences or [line]:
                norm = " ".join(sentence.casefold().split())
                if not norm or norm in seen_norms:
                    continue
                seen_norms.add(norm)
                block_units.append(
                    {
                        "text": sentence,
                        "line_id": line_idx,
                        "local_id": len(block_units),
                        "score": _score_unit(sentence),
                    }
                )
        total_units += len(block_units)
        units_by_block.append(block_units)
    return units_by_block, total_units


def _select_units(
    units_by_block: list[list[dict[str, Any]]],
    block_char_counts: list[int],
    target_chars: int,
) -> set[tuple[int, int]]:
    selected: set[tuple[int, int]] = set()
    used_chars = 0
    total_chars = sum(block_char_counts) or 1

    for block_idx, block_units in enumerate(units_by_block):
        if not block_units:
            continue
        budget = max(1, int(target_chars * block_char_counts[block_idx] / total_chars))
        block_used = 0
        ranked = sorted(
            enumerate(block_units),
            key=lambda item: (-item[1]["score"], item[0]),
        )
        for _, unit in ranked:
            cost = len(unit["text"]) + 1
            if used_chars + cost > target_chars or block_used + cost > budget:
                continue
            selected.add((block_idx, unit["local_id"]))
            used_chars += cost
            block_used += cost

    remaining = [
        (block_idx, unit)
        for block_idx, block_units in enumerate(units_by_block)
        for unit in block_units
        if (block_idx, unit["local_id"]) not in selected
    ]
    remaining.sort(key=lambda item: (-item[1]["score"], item[0], item[1]["local_id"]))
    for block_idx, unit in remaining:
        cost = len(unit["text"]) + 1
        if used_chars + cost <= target_chars:
            selected.add((block_idx, unit["local_id"]))
            used_chars += cost

    return selected


def _assemble_selected(
    units_by_block: list[list[dict[str, Any]]],
    selected: set[tuple[int, int]],
) -> str:
    block_texts: list[str] = []
    for block_idx, block_units in enumerate(units_by_block):
        out_lines: list[str] = []
        current_line_id: int | None = None
        current_parts: list[str] = []
        for unit in block_units:
            if (block_idx, unit["local_id"]) not in selected:
                continue
            if current_line_id == unit["line_id"] and current_parts:
                current_parts.append(unit["text"])
            else:
                if current_parts:
                    out_lines.append(" ".join(current_parts))
                current_line_id = unit["line_id"]
                current_parts = [unit["text"]]
        if current_parts:
            out_lines.append(" ".join(current_parts))
        if out_lines:
            block_texts.append("\n".join(out_lines))
    return "\n\n".join(block_texts).strip()


def summarize_ocr_text(
    cleaned_text: str,
    *,
    target_ratio: float = _DEFAULT_TARGET_RATIO,
    max_chars: int = _DEFAULT_MAX_CHARS,
    min_chars: int = _DEFAULT_MIN_CHARS,
) -> dict[str, Any]:
    """Deterministically reduce cleaned OCR text while keeping high-value facts."""
    if not isinstance(cleaned_text, str):
        raise TypeError("cleaned_text must be a string.")

    normalized_text = _normalize_text(cleaned_text).strip()
    if not normalized_text:
        return {
            "summary_text": "",
            "stats": {
                "original_char_count": 0,
                "summary_char_count": 0,
                "reduction_percent": 0.0,
                "block_count": 0,
                "unit_count": 0,
                "selected_unit_count": 0,
                "target_char_count": 0,
            },
        }

    try:
        safe_ratio = min(1.0, max(0.1, float(target_ratio)))
    except (TypeError, ValueError):
        safe_ratio = _DEFAULT_TARGET_RATIO
    try:
        safe_max_chars = max(200, int(max_chars))
    except (TypeError, ValueError):
        safe_max_chars = _DEFAULT_MAX_CHARS
    try:
        safe_min_chars = max(0, int(min_chars))
    except (TypeError, ValueError):
        safe_min_chars = _DEFAULT_MIN_CHARS
    safe_min_chars = min(safe_min_chars, safe_max_chars)

    blocks = _split_blocks(normalized_text)
    if not blocks:
        return {
            "summary_text": "",
            "stats": {
                "original_char_count": len(normalized_text),
                "summary_char_count": 0,
                "reduction_percent": 100.0,
                "block_count": 0,
                "unit_count": 0,
                "selected_unit_count": 0,
                "target_char_count": 0,
            },
        }

    block_char_counts = [
        sum(len(line) for line in lines) + max(0, len(lines) - 1) for lines in blocks
    ]
    total_chars = sum(block_char_counts)
    target_chars = int(round(total_chars * safe_ratio))
    target_chars = max(safe_min_chars, min(safe_max_chars, target_chars))

    units_by_block, total_units = _build_units(blocks)
    all_selected_ids = {
        (block_idx, unit["local_id"])
        for block_idx, block_units in enumerate(units_by_block)
        for unit in block_units
    }
    full_text = _assemble_selected(units_by_block, all_selected_ids)

    if target_chars >= total_chars:
        summary = full_text
        selected_ids = all_selected_ids
    else:
        selection_budget = min(target_chars, max(1, safe_max_chars - 2 * max(0, len(blocks) - 1)))
        selected_ids = _select_units(units_by_block, block_char_counts, selection_budget)
        summary = _assemble_selected(units_by_block, selected_ids)

    if len(summary) > safe_max_chars and selected_ids:
        drop_order = sorted(
            [
                (block_idx, unit)
                for block_idx, block_units in enumerate(units_by_block)
                for unit in block_units
                if (block_idx, unit["local_id"]) in selected_ids
            ],
            key=lambda item: (item[1]["score"], -item[1]["local_id"], item[0]),
        )
        for block_idx, unit in drop_order:
            if len(summary) <= safe_max_chars:
                break
            selected_ids = selected_ids - {(block_idx, unit["local_id"])}
            summary = _assemble_selected(units_by_block, selected_ids)

    original_char_count = len(normalized_text)
    summary_char_count = len(summary)
    reduction_percent = (
        round(max(0.0, (1.0 - summary_char_count / original_char_count) * 100.0), 1)
        if original_char_count
        else 0.0
    )

    return {
        "summary_text": summary,
        "stats": {
            "original_char_count": original_char_count,
            "summary_char_count": summary_char_count,
            "reduction_percent": reduction_percent,
            "block_count": len(blocks),
            "unit_count": total_units,
            "selected_unit_count": len(selected_ids),
            "target_char_count": target_chars,
        },
    }
