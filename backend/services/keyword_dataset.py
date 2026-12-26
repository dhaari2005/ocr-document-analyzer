"""Reusable JSON dataset loader and context-aware Tamil/English keyword matcher.

Design rules:
    - All unwanted keywords, phrases, regex patterns, and protected legal terms
      are loaded dynamically from `backend/data/unwanted_keywords.json` (never
      hardcoded inside Python functions).
    - Editing `unwanted_keywords.json` automatically reloads the dataset on the
      next clean request (via file mtime check) — no code edits required.
    - Supports Tamil and English case-insensitive matching with OCR spacing
      variations (collapsed whitespace, hyphens, zero-width chars).
    - Context-aware protection: NEVER removes an entire meaningful legal sentence
      merely because it contains a single matching keyword.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_DATASET_PATH = Path(__file__).resolve().parent.parent / "data" / "unwanted_keywords.json"

_ZERO_WIDTH_RE = re.compile(r"[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\u00AD]")
_SPACE_SEP_RE = re.compile(r"[\s\-–—_]+")


def normalize_for_matching(text: str) -> str:
    """Normalize Tamil/English/Hindi text for case-insensitive, OCR-spacing-tolerant matching."""
    if not text:
        return ""
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    cleaned = cleaned.lower()
    cleaned = _SPACE_SEP_RE.sub(" ", cleaned).strip()
    return cleaned


def _compile_phrase_regex(phrase: str) -> re.Pattern[str]:
    """Compile an OCR-spacing-tolerant regex for a Tamil, English, or Hindi phrase.

    - Allows arbitrary whitespace/hyphens between words.
    - Uses ASCII word boundaries around Latin words so partial substrings inside
      larger legal words do not trigger false matches.
    - Works seamlessly with Tamil/Devanagari Unicode scripts where \\b is unreliable.
    """
    tokens = [tok for tok in _SPACE_SEP_RE.split(_ZERO_WIDTH_RE.sub("", phrase.strip())) if tok]
    if not tokens:
        return re.compile(r"(?!)")  # never matches

    joined = r"[\s\-–—_]+".join(re.escape(tok) for tok in tokens)
    starts_ascii_alnum = tokens[0][0].isascii() and tokens[0][0].isalnum()
    ends_ascii_alnum = tokens[-1][-1].isascii() and tokens[-1][-1].isalnum()

    prefix = r"(?<![A-Za-z0-9])" if starts_ascii_alnum else r""
    suffix = r"(?![A-Za-z0-9])" if ends_ascii_alnum else r""
    return re.compile(f"{prefix}{joined}{suffix}", re.IGNORECASE)


@dataclass
class CompiledPattern:
    name: str
    description: str
    regex: re.Pattern[str]


@dataclass
class KeywordDataset:
    path: Path
    version: str
    description: str
    languages: list[str]
    mtime: float

    header_footer_phrases: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)
    transcription_notes: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)
    transaction_phrases: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)
    inline_removable_phrases: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)
    repeated_office_phrases: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)

    line_patterns: list[CompiledPattern] = field(default_factory=list)
    inline_patterns: list[CompiledPattern] = field(default_factory=list)

    protected_keywords: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)
    protected_amount_contexts: list[tuple[str, re.Pattern[str]]] = field(default_factory=list)

    def to_summary(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "description": self.description,
            "languages": self.languages,
            "path": str(self.path),
            "counts": {
                "header_footer_phrases": len(self.header_footer_phrases),
                "transcription_notes": len(self.transcription_notes),
                "transaction_phrases": len(self.transaction_phrases),
                "inline_removable_phrases": len(self.inline_removable_phrases),
                "repeated_office_header_phrases": len(self.repeated_office_phrases),
                "line_remove_patterns": len(self.line_patterns),
                "inline_remove_patterns": len(self.inline_patterns),
                "protected_keywords": len(self.protected_keywords),
                "protected_amount_contexts": len(self.protected_amount_contexts),
            },
        }

    def has_protected_legal_content(self, line: str) -> bool:
        """Return True if the line contains any protected Tamil/English deed keyword."""
        return any(regex.search(line) for _, regex in self.protected_keywords)

    def has_protected_amount_context(self, line: str) -> bool:
        """Return True if the line refers to a meaningful amount (sale amount, value, etc.)."""
        return any(regex.search(line) for _, regex in self.protected_amount_contexts)

    def is_repeated_office_header(self, line: str) -> bool:
        """Return True if the line matches an office header phrase defined in the dataset."""
        return any(regex.search(line) for _, regex in self.repeated_office_phrases)

    def match_line_rule(self, line: str, skip_devanagari: bool = False) -> tuple[str | None, str | None]:
        """Check if a line matches a dataset removal rule.

        Returns (bucket, matched_keyword_or_pattern_name), or (None, None).
        Enforces context-aware protection: lines containing protected legal terms
        or meaningful amount contexts are NEVER removed wholesale.
        """
        stripped = line.strip()
        if not stripped:
            return None, None

        # Regex line patterns (page numbers, printed/downloaded metadata, unrelated Cost/Rate)
        for compiled in self.line_patterns:
            if compiled.regex.search(stripped):
                # Protect meaningful amount lines (e.g., Sale Amount, Market Value) even if a pattern overlaps
                if compiled.name in {"unrelated_cost_or_rate_line", "paid_towards_fee_line"}:
                    if self.has_protected_amount_context(stripped):
                        continue
                # Protect legal clauses against accidental page-number or metadata match
                if compiled.name != "page_number_en_ta_hi" and self.has_protected_legal_content(stripped):
                    if not re.match(r"^(?:printed|downloaded|generated|website|portal|url|இணையதளம்)\b", stripped, re.IGNORECASE):
                        continue
                return self._bucket_for_pattern(compiled.name), compiled.name

        # Never delete a whole sentence carrying protected legal information
        has_legal = self.has_protected_legal_content(stripped)
        has_amount = self.has_protected_amount_context(stripped)

        if has_legal or has_amount:
            return None, None

        # Check unwanted header/footer phrases
        for phrase, regex in self.header_footer_phrases:
            if skip_devanagari and re.search(r"[\u0900-\u097F\uA8E0-\uA8FF]", phrase):
                continue
            if regex.search(stripped):
                # Safety: only remove as header/footer if the line isn't a long narrative legal sentence
                if len(stripped) <= 160:
                    return "headers_footers", phrase

        # Check unwanted transcription notes (scanner banners, OCR remarks)
        for phrase, regex in self.transcription_notes:
            if regex.search(stripped):
                if len(stripped) <= 160:
                    return "transcription_notes", phrase

        # Check unwanted transaction notes / unrelated charge remarks
        for phrase, regex in self.transaction_phrases:
            if regex.search(stripped):
                if len(stripped) <= 180:
                    return "transaction_notes", phrase

        return None, None

    def strip_inline_matches(self, line: str, skip_devanagari: bool = False) -> tuple[str, list[tuple[str, str]]]:
        """Strip unwanted inline phrases and inline regex matches without deleting the legal sentence.

        Returns (cleaned_line, list_of_(bucket, matched_label)).
        """
        current = line
        matches: list[tuple[str, str]] = []

        # 1. Exact inline removable phrases from JSON dataset
        for phrase, regex in self.inline_removable_phrases:
            if skip_devanagari and re.search(r"[\u0900-\u097F\uA8E0-\uA8FF]", phrase):
                continue
            if regex.search(current):
                matches.append(("dataset_keywords", phrase))
                current = regex.sub(" ", current)

        # 2. Inline regex patterns from JSON dataset (page markers, inline unrelated fee tags)
        for compiled in self.inline_patterns:
            def _replace(match: re.Match[str], cp: CompiledPattern = compiled) -> str:
                prefix = current[max(0, match.start() - 24) : match.start()].lower()
                snippet = match.group(0)
                if cp.name == "inline_unrelated_fee":
                    if self.has_protected_amount_context(snippet) or re.search(
                        r"\b(?:registration|stamp|duty|market|guideline|sale|consideration|property)\s*$",
                        prefix,
                    ):
                        return snippet
                matches.append((self._bucket_for_pattern(cp.name), cp.name))
                return " "

            current = compiled.regex.sub(_replace, current)

        # Clean empty parentheses or leftover leading/trailing separators created by inline stripping
        if matches:
            current = re.sub(r"\(\s*\)", " ", current)
            current = re.sub(r"[ \t]{2,}", " ", current).strip(" |;,")

        return current, matches

    @staticmethod
    def _bucket_for_pattern(pattern_name: str) -> str:
        lowered = pattern_name.lower()
        if "page" in lowered or "pto" in lowered or "continued" in lowered:
            return "page_numbers"
        if "cost" in lowered or "rate" in lowered or "fee" in lowered:
            return "irrelevant_amounts"
        return "headers_footers"


def _compile_list(items: Any) -> list[tuple[str, re.Pattern[str]]]:
    if not isinstance(items, list):
        return []
    compiled: list[tuple[str, re.Pattern[str]]] = []
    for entry in items:
        if isinstance(entry, str) and entry.strip():
            compiled.append((entry.strip(), _compile_phrase_regex(entry)))
    return compiled


def _compile_patterns(items: Any) -> list[CompiledPattern]:
    if not isinstance(items, list):
        return []
    compiled: list[CompiledPattern] = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        pat = entry.get("pattern")
        name = str(entry.get("name") or "unnamed_pattern").strip()
        desc = str(entry.get("description") or "").strip()
        if isinstance(pat, str) and pat.strip():
            compiled.append(CompiledPattern(name=name, description=desc, regex=re.compile(pat, re.IGNORECASE)))
    return compiled


def load_keyword_dataset(dataset_path: str | Path | None = None) -> KeywordDataset:
    """Load and compile a JSON keyword dataset file from disk."""
    path = Path(dataset_path) if dataset_path else DEFAULT_DATASET_PATH
    if not path.exists():
        raise FileNotFoundError(f"Keyword dataset JSON file not found: {path}")

    raw_text = path.read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    if not isinstance(payload, dict):
        raise ValueError("Keyword dataset JSON must be a top-level object.")

    return KeywordDataset(
        path=path,
        version=str(payload.get("version") or "1.0.0"),
        description=str(payload.get("description") or ""),
        languages=list(payload.get("languages") or ["en", "ta"]),
        mtime=path.stat().st_mtime,
        header_footer_phrases=_compile_list(payload.get("unwanted_header_footer_phrases")),
        transcription_notes=_compile_list(payload.get("unwanted_transcription_notes")),
        transaction_phrases=_compile_list(payload.get("unwanted_transaction_phrases")),
        inline_removable_phrases=_compile_list(payload.get("inline_removable_phrases")),
        repeated_office_phrases=_compile_list(payload.get("repeated_office_header_phrases")),
        line_patterns=_compile_patterns(payload.get("line_remove_patterns")),
        inline_patterns=_compile_patterns(payload.get("inline_remove_patterns")),
        protected_keywords=_compile_list(payload.get("protected_keywords")),
        protected_amount_contexts=_compile_list(payload.get("protected_amount_contexts")),
    )


_DATASET_CACHE: dict[Path, KeywordDataset] = {}


def get_keyword_dataset(dataset_path: str | Path | None = None) -> KeywordDataset:
    """Return a cached KeywordDataset, automatically reloading whenever the JSON file changes."""
    path = Path(dataset_path).resolve() if dataset_path else DEFAULT_DATASET_PATH.resolve()
    current_mtime = path.stat().st_mtime
    cached = _DATASET_CACHE.get(path)
    if cached is not None and cached.mtime == current_mtime:
        return cached
    loaded = load_keyword_dataset(path)
    _DATASET_CACHE[path] = loaded
    return loaded


def get_raw_dataset_json(dataset_path: str | Path | None = None) -> dict[str, Any]:
    """Return the raw editable JSON contents of the keyword dataset file."""
    path = Path(dataset_path) if dataset_path else DEFAULT_DATASET_PATH
    return json.loads(path.read_text(encoding="utf-8"))
