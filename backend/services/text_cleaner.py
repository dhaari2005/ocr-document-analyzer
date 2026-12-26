"""Dataset-driven OCR text noise removal module.

Design principle:
    - All unwanted keywords, phrases, headers/footers, transcription notes,
      transaction notes, noise patterns, and protected legal terms come from
      the editable JSON dataset (`backend/data/unwanted_keywords.json`) via
      `services/keyword_dataset.py` — NO hardcoded keyword lists here.
    - Context-aware matching preserves meaningful Tamil and English legal
      sentences, parties, document numbers, registration dates, actual sale
      amounts, survey numbers, property extent, boundaries, ownership, and
      legal clauses.
    - Output is strictly CLEANED PLAIN TEXT ONLY (no summarization, no JSON
      conversion of deed content).
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from services.keyword_dataset import KeywordDataset, get_keyword_dataset


# Structural / script-level regexes (no keyword lists hardcoded here)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F\uA8E0-\uA8FF]+")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_TAMIL_WORD_RE = re.compile(r"[\u0B80-\u0BFF]{2,}")
_DIGIT_RE = re.compile(r"[\d०-९]")

_INVISIBLE_CHARS_RE = re.compile(r"[\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\u00AD\x00-\x08\x0B\x0E-\x1F\x7F]")
_SEPARATOR_LINE_RE = re.compile(r"^[\s\-–—_=*~`^|+\\/<>#@•·▪■□◆◇●○►◄─│┌┐└┘═║╔╗╚╝├┤┬┴┼.:;,!?\[\]\(\)\{\}]+$")
_GARBAGE_OCR_LINE_RE = re.compile(r"^[^A-Za-z0-9\u0B80-\u0BFF\u0900-\u097F]{3,}$")
_NOISE_SYMBOL_CHARS_RE = re.compile(r"[~^¬§¶¤¦©®™•·▪■□◆◇●○►◄«»†‡¿¡`\\─│┌┐└┘═║╔╗╚╝├┤┬┴┼]+")
_BORDER_PIPE_RE = re.compile(r"(?:^\s*\|+\s*|\s*\|+\s*$|\|{2,})")
_REPEATED_PUNCT_RE = re.compile(r"(?:_{3,}|={3,}|\*{2,}|~{2,}|\^{2,}|#{2,}|-{4,}|–{3,}|—{3,})")
_DOT_LEADER_RE = re.compile(r"\.{4,}")
_STRAY_NON_ALNUM_TOKEN_RE = re.compile(r"(?<=\s)[^\w\s₹$€£%&/().,:;'\"#@+\-–—](?=\s)")

_BARE_NUMBER_LINE_RE = re.compile(r"^\s*[\d०-९]{1,3}\s*$")
_DECORATED_NUMBER_LINE_RE = re.compile(r"^\s*[-–—_=*~|•·\[\(]{1,4}\s*[\d०-९]{1,4}\s*[-–—_=*~|•·\]\)]{1,4}\s*$")
_FRACTION_PAGE_LINE_RE = re.compile(r"^\s*[\d०-९]{1,4}\s*(?:/|of)\s*[\d०-९]{1,4}\s*$", re.IGNORECASE)
_STANDALONE_AMOUNT_LINE_RE = re.compile(
    r"^\s*[\(\[]?\s*(?:₹|Rs\.?|INR)\s*[\d,]+(?:\.\d{1,2})?\s*(?:/-|\s*only)?\s*[\)\]]?\s*$",
    re.IGNORECASE,
)

# Continuation line for an active transaction-note block triggered by a dataset phrase
_TXN_BLOCK_CONT_RE = re.compile(
    r"^\s*(?:[\(\[]?\s*(?:₹|Rs\.?|INR)\s*[\d,]+(?:\.\d{1,2})?\s*(?:/-|\s*only)?\s*[\)\]]?|"
    r"[A-Za-z][A-Za-z\s]{1,24}[:\-–—]\s*\S+.*)\s*$"
)

# Pattern normalization for multi-page repeated header/footer detection
_TIME_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b")
_REF_TOKEN_RE = re.compile(r"\b(?:ref|app|print\s*id|doc\s*ref|ack)\s*[:#\-]?\s*[a-z0-9\-/]{3,}\b", re.IGNORECASE)
_NUMBERED_CLAUSE_OR_WITNESS_RE = re.compile(
    r"^\s*(?:\d{1,2}[\.\)]\s+[A-Z]|witness(?:es)?\s*\d*\s*[:\-.)]|plot\s*no|flat\s*no|survey\s*no)",
    re.IGNORECASE,
)
_REPEATED_TITLE_OR_DOC_RE = re.compile(
    r"^(?:sale\s+deed|gift\s+deed|conveyance\s+deed|lease\s+deed|partition\s+deed|"
    r"document\s+(?:no|number)|doc\.?\s*no|reg(?:istration)?\s+(?:no|number|date)|"
    r"விற்பனைப்?\s*பத்திரம்|தானப்?\s*பத்திரம்|ஆவண\s*எண்|பதிவு\s*தேதி)",
    re.IGNORECASE,
)


@dataclass
class CleaningOptions:
    use_keyword_dataset: bool = True
    remove_unwanted_hindi: bool = True
    hindi_mode: str = "smart"  # "smart" | "all_hindi" | "preserve"
    remove_transaction_notes: bool = True
    remove_unnecessary_headers_footers: bool = True
    remove_repeated_headers_footers: bool = True
    keep_first_header_occurrence: bool = True
    min_header_footer_repeats: int = 2
    remove_page_numbers: bool = True
    remove_noise_symbols: bool = True
    remove_duplicates: bool = True
    normalize_formatting: bool = True
    fix_hyphenated_line_breaks: bool = True

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "CleaningOptions":
        if not raw or not isinstance(raw, dict):
            return cls()
        hindi_mode = str(raw.get("hindi_mode", "smart")).strip().lower()
        if hindi_mode not in {"smart", "all_hindi", "preserve"}:
            hindi_mode = "smart"
        try:
            min_repeats = max(2, min(10, int(raw.get("min_header_footer_repeats", 2))))
        except (TypeError, ValueError):
            min_repeats = 2
        return cls(
            use_keyword_dataset=bool(raw.get("use_keyword_dataset", True)),
            remove_unwanted_hindi=bool(raw.get("remove_unwanted_hindi", True)),
            hindi_mode=hindi_mode,
            remove_transaction_notes=bool(raw.get("remove_transaction_notes", True)),
            remove_unnecessary_headers_footers=bool(raw.get("remove_unnecessary_headers_footers", True)),
            remove_repeated_headers_footers=bool(raw.get("remove_repeated_headers_footers", True)),
            keep_first_header_occurrence=bool(raw.get("keep_first_header_occurrence", True)),
            min_header_footer_repeats=min_repeats,
            remove_page_numbers=bool(raw.get("remove_page_numbers", True)),
            remove_noise_symbols=bool(raw.get("remove_noise_symbols", True)),
            remove_duplicates=bool(raw.get("remove_duplicates", True)),
            normalize_formatting=bool(raw.get("normalize_formatting", True)),
            fix_hyphenated_line_breaks=bool(raw.get("fix_hyphenated_line_breaks", True)),
        )


@dataclass
class CleaningStats:
    original_char_count: int = 0
    cleaned_char_count: int = 0
    characters_removed: int = 0
    reduction_percent: float = 0.0
    original_line_count: int = 0
    cleaned_line_count: int = 0
    removed_lines_count: int = 0
    removed_keywords_count: int = 0
    removed_dataset_lines: int = 0
    dataset_version: str = ""
    detected_pages: int = 1
    removed_hindi_items: int = 0
    preserved_hindi_lines: int = 0
    removed_transcription_notes: int = 0
    removed_transaction_notes: int = 0
    removed_irrelevant_amounts: int = 0
    removed_headers_footers: int = 0
    removed_page_numbers: int = 0
    removed_noise_symbol_lines: int = 0
    removed_duplicate_lines: int = 0
    removed_duplicate_paragraphs: int = 0
    merged_hyphenated_words: int = 0
    matched_keywords: dict[str, int] = field(default_factory=dict)
    removed_samples: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _record_sample(stats: CleaningStats, bucket: str, text: str, max_items: int = 10) -> None:
    snippet = text.strip()
    if not snippet:
        return
    if len(snippet) > 130:
        snippet = snippet[:127] + "..."
    items = stats.removed_samples.setdefault(bucket, [])
    if len(items) < max_items and snippet not in items:
        items.append(snippet)


def _record_keyword(stats: CleaningStats, keyword: str) -> None:
    stats.removed_keywords_count += 1
    stats.matched_keywords[keyword] = stats.matched_keywords.get(keyword, 0) + 1


def _normalize_for_comparison(line: str) -> str:
    lowered = line.lower().strip()
    lowered = re.sub(r"[\s\-–—_|:.,;•·]+", " ", lowered).strip()
    return lowered


def _normalize_pattern_key(line: str) -> str:
    key = line.lower().strip()
    key = _TIME_RE.sub("<time>", key)
    key = _DATE_RE.sub("<date>", key)
    key = _REF_TOKEN_RE.sub("<ref>", key)
    key = re.sub(r"[\s\-–—_|:.,;•·/\\]+", " ", key).strip()
    return key


def _clean_hindi_in_line(line: str, mode: str, stats: CleaningStats) -> str:
    """Remove stray/irrelevant Devanagari letters while preserving Tamil, English & substantial Hindi clauses."""
    if mode == "preserve" or not _DEVANAGARI_RE.search(line):
        return line

    if mode == "all_hindi":
        matches = _DEVANAGARI_RE.findall(line)
        stats.removed_hindi_items += len(matches)
        _record_sample(stats, "hindi_noise", line)
        cleaned = re.sub(r"\(\s*[\u0900-\u097F\uA8E0-\uA8FF\s।॥\-–—./]+\s*\)", " ", line)
        cleaned = _DEVANAGARI_RE.sub(" ", cleaned)
        cleaned = re.sub(r"[।॥]+", " ", cleaned)
        cleaned = re.sub(r"\(\s*\)", " ", cleaned)
        return cleaned.strip(" ,;:-|/")

    dev_runs = _DEVANAGARI_RE.findall(line)
    latin_words = _LATIN_WORD_RE.findall(line)
    tamil_words = _TAMIL_WORD_RE.findall(line)
    primary_doc_words = len(latin_words) + len(tamil_words)
    has_digits = bool(_DIGIT_RE.search(line))

    # Inline stray Devanagari bleed inside English/Tamil lines
    if primary_doc_words >= 1:
        total_dev_tokens = len(dev_runs)
        dev_char_count = sum(len(run) for run in dev_runs)
        if total_dev_tokens <= 4 and (primary_doc_words >= 2 or dev_char_count <= 12):
            stats.removed_hindi_items += total_dev_tokens
            _record_sample(stats, "hindi_noise", line)
            cleaned = re.sub(r"\(\s*[\u0900-\u097F\uA8E0-\uA8FF\s।॥\-–—./]+\s*\)", " ", line)
            cleaned = _DEVANAGARI_RE.sub(" ", cleaned)
            cleaned = re.sub(r"[।॥]+", " ", cleaned)
            cleaned = re.sub(r"\(\s*\)", " ", cleaned)
            return cleaned.strip(" ,;:-|/")
        paren_hindi = re.search(r"\(\s*[\u0900-\u097F\uA8E0-\uA8FF\s।॥\-–—./]+\s*\)", line)
        if paren_hindi and not has_digits:
            stats.removed_hindi_items += 1
            _record_sample(stats, "hindi_noise", paren_hindi.group(0))
            cleaned = line.replace(paren_hindi.group(0), " ")
            return re.sub(r"\(\s*\)", " ", cleaned)
        stats.preserved_hindi_lines += 1
        return line

    # Isolated short Devanagari letter fragments (e.g., "क म अ")
    non_space_len = len(re.sub(r"\s+", "", line))
    all_short_fragments = bool(dev_runs) and max(len(run) for run in dev_runs) <= 2 and non_space_len <= 16
    if not has_digits and ((len(dev_runs) <= 2 and non_space_len <= 12) or all_short_fragments):
        stats.removed_hindi_items += len(dev_runs)
        _record_sample(stats, "hindi_noise", line)
        return ""

    stats.preserved_hindi_lines += 1
    return line


def _strip_noise_symbols(line: str, stats: CleaningStats) -> str:
    original = line
    line = _NOISE_SYMBOL_CHARS_RE.sub(" ", line)
    line = _BORDER_PIPE_RE.sub(" ", line)
    line = _REPEATED_PUNCT_RE.sub(" ", line)
    line = _DOT_LEADER_RE.sub(" ", line)
    line = f" {line} "
    line = _STRAY_NON_ALNUM_TOKEN_RE.sub(" ", line)
    line = line.strip()
    if line != original.strip() and not line:
        stats.removed_noise_symbol_lines += 1
        _record_sample(stats, "noise_symbols", original)
    return line


def _is_structural_page_line(line: str, prev_break: bool, next_break: bool) -> bool:
    if _DECORATED_NUMBER_LINE_RE.match(line) or _FRACTION_PAGE_LINE_RE.match(line):
        return True
    if _BARE_NUMBER_LINE_RE.match(line) and (prev_break and next_break):
        return True
    return False


def _is_near_duplicate(norm_a: str, norm_b: str, threshold: float = 0.96) -> bool:
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    if re.findall(r"\d+", norm_a) != re.findall(r"\d+", norm_b):
        return False
    if abs(len(norm_a) - len(norm_b)) > 6:
        return False
    return SequenceMatcher(None, norm_a, norm_b).ratio() >= threshold


def _segment_into_pages(raw_lines: list[str], sentinel: str, dataset: KeywordDataset) -> tuple[list[int], int]:
    has_explicit = any(ln.strip() == sentinel for ln in raw_lines)
    page_ids: list[int] = []
    current_page = 0
    saw_content = False

    for ln in raw_lines:
        s = ln.strip()
        if s == sentinel:
            page_ids.append(current_page)
            if saw_content:
                current_page += 1
                saw_content = False
            continue
        page_ids.append(current_page)
        if not has_explicit and saw_content:
            bucket, _ = dataset.match_line_rule(s)
            if bucket == "page_numbers":
                current_page += 1
                saw_content = False
                continue
        if s and not _SEPARATOR_LINE_RE.match(s):
            saw_content = True

    return page_ids, (max(page_ids) + 1 if page_ids else 1)


def _increment_bucket_stat(stats: CleaningStats, bucket: str) -> None:
    if bucket == "headers_footers":
        stats.removed_headers_footers += 1
    elif bucket == "transcription_notes":
        stats.removed_transcription_notes += 1
    elif bucket == "transaction_notes":
        stats.removed_transaction_notes += 1
    elif bucket == "irrelevant_amounts":
        stats.removed_irrelevant_amounts += 1
    elif bucket == "page_numbers":
        stats.removed_page_numbers += 1


def _remove_repeated_headers_and_footers(
    items: list[tuple[str, int]],
    total_pages: int,
    opts: CleaningOptions,
    dataset: KeywordDataset,
    stats: CleaningStats,
) -> list[str]:
    if not opts.remove_repeated_headers_footers:
        return [ln for ln, _ in items]

    page_indices: dict[int, list[int]] = defaultdict(list)
    for idx, (ln, pg) in enumerate(items):
        if ln.strip():
            page_indices[pg].append(idx)

    margin_indices: set[int] = set()
    margin_size = 4 if total_pages > 1 else 2
    for idxs in page_indices.values():
        margin_indices.update(idxs[:margin_size])
        margin_indices.update(idxs[-margin_size:])

    pattern_counts: Counter[str] = Counter()
    pattern_pages: dict[str, set[int]] = defaultdict(set)
    pattern_margin_hits: Counter[str] = Counter()
    pattern_samples: dict[str, str] = {}

    for idx, (ln, pg) in enumerate(items):
        s = ln.strip()
        if not s or len(s) > 130 or _NUMBERED_CLAUSE_OR_WITNESS_RE.match(s):
            continue
        key = _normalize_pattern_key(s)
        if not key or len(key) < 3:
            continue
        pattern_counts[key] += 1
        pattern_pages[key].add(pg)
        if idx in margin_indices:
            pattern_margin_hits[key] += 1
        pattern_samples.setdefault(key, s)

    actions: dict[str, str] = {}
    for key, count in pattern_counts.items():
        if count < opts.min_header_footer_repeats:
            continue
        sample = pattern_samples[key]
        is_office = dataset.is_repeated_office_header(sample)
        is_protected = dataset.has_protected_legal_content(sample)
        is_title_or_doc = bool(_REPEATED_TITLE_OR_DOC_RE.match(sample))
        distinct_pages = len(pattern_pages[key])
        in_margins = pattern_margin_hits[key]

        # Pure repeated office chrome (no document number / party / amount) -> drop ALL occurrences
        if is_office and not is_protected:
            actions[key] = "drop_all"
        # Repeated deed title / doc number / reg header -> keep 1st occurrence only
        elif is_title_or_doc:
            actions[key] = "keep_first"
        # Short line repeated across page margins
        elif distinct_pages >= 2 and in_margins >= 2 and len(key) <= 95:
            actions[key] = "keep_first" if (is_protected and opts.keep_first_header_occurrence) else "drop_all"
        # High-frequency non-protected short line
        elif count >= max(3, opts.min_header_footer_repeats + 1) and not is_protected and len(key) <= 95:
            actions[key] = "keep_first" if opts.keep_first_header_occurrence else "drop_all"

    seen_first: set[str] = set()
    output: list[str] = []
    for ln, _ in items:
        s = ln.strip()
        if not s:
            output.append("")
            continue
        key = _normalize_pattern_key(s)
        action = actions.get(key)
        if action == "drop_all":
            stats.removed_headers_footers += 1
            _record_sample(stats, "headers_footers", s)
        elif action == "keep_first":
            if key not in seen_first:
                seen_first.add(key)
                output.append(ln)
            else:
                stats.removed_headers_footers += 1
                _record_sample(stats, "headers_footers", s)
        else:
            output.append(ln)
    return output


def validate_cleaned_text(cleaned_text: str, dataset: KeywordDataset) -> dict[str, Any]:
    lines = [ln.strip() for ln in cleaned_text.splitlines() if ln.strip()]
    remaining_page_numbers: list[str] = []
    remaining_dataset_matches: list[str] = []
    remaining_repeated_headers: list[str] = []

    counts: Counter[str] = Counter()
    examples: dict[str, str] = {}

    for ln in lines:
        bucket, matched = dataset.match_line_rule(ln)
        if bucket == "page_numbers":
            remaining_page_numbers.append(ln[:100])
        elif bucket in {"transaction_notes", "transcription_notes", "headers_footers", "irrelevant_amounts"}:
            remaining_dataset_matches.append(f"{ln[:80]} [{matched}]")

        if _NUMBERED_CLAUSE_OR_WITNESS_RE.match(ln) or len(ln) > 130:
            continue
        key = _normalize_pattern_key(ln)
        if key and len(key) >= 4:
            counts[key] += 1
            examples.setdefault(key, ln)

    for key, count in counts.items():
        if count >= 2:
            ex = examples[key]
            if dataset.is_repeated_office_header(ex) or _REPEATED_TITLE_OR_DOC_RE.match(ex):
                remaining_repeated_headers.append(f"{ex[:90]} (x{count})")

    issues: list[str] = []
    if remaining_repeated_headers:
        issues.append(f"{len(remaining_repeated_headers)} repeated header/footer pattern(s) remain.")
    if remaining_dataset_matches:
        issues.append(f"{len(remaining_dataset_matches)} dataset-matched noise line(s) remain.")
    if remaining_page_numbers:
        issues.append(f"{len(remaining_page_numbers)} page number marker(s) remain.")

    return {
        "passed": len(issues) == 0,
        "remaining_repeated_headers_footers": remaining_repeated_headers[:10],
        "remaining_transaction_notes": [m for m in remaining_dataset_matches if "transaction" in m.lower()][:10],
        "remaining_dataset_matches": remaining_dataset_matches[:10],
        "remaining_page_numbers": remaining_page_numbers[:10],
        "issues": issues,
    }


def clean_ocr_text(
    raw_text: str,
    options: CleaningOptions | dict[str, Any] | None = None,
    dataset_path: str | Path | None = None,
) -> dict[str, Any]:
    """Clean plain OCR text using the editable JSON keyword dataset and structural rules."""
    opts = CleaningOptions.from_dict(options) if isinstance(options, dict) or options is None else options
    if not isinstance(raw_text, str):
        raise TypeError("raw_text must be a string.")

    dataset = get_keyword_dataset(dataset_path)
    stats = CleaningStats(original_char_count=len(raw_text), dataset_version=dataset.version)

    if not raw_text.strip():
        stats.original_line_count = len(raw_text.splitlines())
        return {
            "cleaned_text": "",
            "stats": stats.to_dict(),
            "validation": validate_cleaned_text("", dataset),
            "dataset": dataset.to_summary(),
            "options_applied": asdict(opts),
        }

    text = unicodedata.normalize("NFC", raw_text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _INVISIBLE_CHARS_RE.sub("", text)
    sentinel = "__OCR_PAGE_BREAK__"
    text = text.replace("\f", f"\n{sentinel}\n")

    raw_lines = text.split("\n")
    stats.original_line_count = len(raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n"))

    page_ids, total_pages = _segment_into_pages(raw_lines, sentinel, dataset)
    stats.detected_pages = total_pages

    is_break: list[bool] = []
    is_amount_ctx: list[bool] = []
    is_txn_ctx: list[bool] = []
    for ln in raw_lines:
        s = ln.strip()
        is_break.append(not s or s == sentinel or bool(_SEPARATOR_LINE_RE.match(s)))
        is_amount_ctx.append(bool(s) and dataset.has_protected_amount_context(s))
        if s:
            bucket, _ = dataset.match_line_rule(s)
            is_txn_ctx.append(bucket in {"transaction_notes", "irrelevant_amounts"})
        else:
            is_txn_ctx.append(False)

    pass1: list[tuple[str, int]] = []
    in_txn_block = False

    for idx, line in enumerate(raw_lines):
        pg = page_ids[idx]
        stripped = line.strip()

        if stripped == sentinel or not stripped:
            in_txn_block = False
            pass1.append(("", pg))
            continue

        # Pure decorative separators & OCR garbage lines
        if opts.remove_noise_symbols and (_SEPARATOR_LINE_RE.match(stripped) or _GARBAGE_OCR_LINE_RE.match(stripped)):
            stats.removed_noise_symbol_lines += 1
            _record_sample(stats, "noise_symbols", stripped)
            continue

        # Structural page number lines (e.g. "--- 2 ---", "3 / 4", bare digit between breaks)
        if opts.remove_page_numbers:
            prev_b = True if idx == 0 else is_break[idx - 1]
            next_b = True if idx == len(raw_lines) - 1 else is_break[idx + 1]
            if _is_structural_page_line(stripped, prev_b, next_b):
                stats.removed_page_numbers += 1
                _record_sample(stats, "page_numbers", stripped)
                continue

        # Close active transaction block immediately if line holds protected legal/amount info
        if in_txn_block:
            if dataset.has_protected_legal_content(stripped) or dataset.has_protected_amount_context(stripped):
                in_txn_block = False
            elif _TXN_BLOCK_CONT_RE.match(stripped):
                if _STANDALONE_AMOUNT_LINE_RE.match(stripped):
                    stats.removed_irrelevant_amounts += 1
                    _record_sample(stats, "irrelevant_amounts", stripped)
                else:
                    stats.removed_transaction_notes += 1
                    _record_sample(stats, "transaction_notes", stripped)
                stats.removed_dataset_lines += 1
                continue
            else:
                in_txn_block = False

        # Standalone unrelated currency-only line (e.g. "₹5,000" under a transaction note or orphaned)
        if opts.remove_transaction_notes and _STANDALONE_AMOUNT_LINE_RE.match(stripped):
            prev_ne = next((j for j in range(idx - 1, max(-1, idx - 3), -1) if raw_lines[j].strip()), None)
            next_ne = next((j for j in range(idx + 1, min(len(raw_lines), idx + 3)) if raw_lines[j].strip()), None)
            near_amt = (prev_ne is not None and is_amount_ctx[prev_ne]) or (
                next_ne is not None and is_amount_ctx[next_ne]
            )
            near_txn = (prev_ne is not None and is_txn_ctx[prev_ne]) or (
                next_ne is not None and is_txn_ctx[next_ne]
            )
            if not near_amt:
                prev_b = prev_ne is None or (idx - prev_ne > 1) or is_break[idx - 1]
                next_b = next_ne is None or (next_ne - idx > 1) or is_break[idx + 1]
                if near_txn or (prev_b and next_b):
                    stats.removed_irrelevant_amounts += 1
                    _record_sample(stats, "irrelevant_amounts", stripped)
                    continue

        current = stripped
        skip_devanagari = (not opts.remove_unwanted_hindi) or (opts.hindi_mode == "preserve")

        # Step A: Line-level dataset rule matching FIRST (so full "Per Page Rate: ₹10" lines remove cleanly)
        if opts.use_keyword_dataset:
            bucket, matched = dataset.match_line_rule(current, skip_devanagari=skip_devanagari)
            if bucket and matched:
                skip_bucket = (
                    (bucket == "transaction_notes" and not opts.remove_transaction_notes)
                    or (bucket == "irrelevant_amounts" and not opts.remove_transaction_notes)
                    or (bucket == "headers_footers" and not opts.remove_unnecessary_headers_footers)
                    or (bucket == "page_numbers" and not opts.remove_page_numbers)
                )
                if not skip_bucket:
                    _record_keyword(stats, matched)
                    _increment_bucket_stat(stats, bucket)
                    if _DEVANAGARI_RE.search(stripped):
                        stats.removed_hindi_items += 1
                    stats.removed_dataset_lines += 1
                    _record_sample(stats, bucket, stripped)
                    if bucket == "transaction_notes" and (current.rstrip().endswith(":") or len(current.split()) <= 3):
                        in_txn_block = True
                    continue

        # Step B: Inline dataset keyword/phrase & pattern stripping (preserves legal sentence!)
        if opts.use_keyword_dataset:
            current, inline_hits = dataset.strip_inline_matches(current, skip_devanagari=skip_devanagari)
            for bucket, label in inline_hits:
                _record_keyword(stats, label)
                _increment_bucket_stat(stats, bucket)
                if _DEVANAGARI_RE.search(label):
                    stats.removed_hindi_items += 1
                if bucket != "dataset_keywords":
                    _record_sample(stats, bucket, stripped)
                else:
                    _record_sample(stats, "dataset_keywords", label)
            if not current.strip():
                stats.removed_dataset_lines += 1
                continue

        # Step C: Stray Hindi/Devanagari cleanup (preserves Tamil, English & meaningful Hindi)
        if opts.remove_unwanted_hindi:
            current = _clean_hindi_in_line(current, opts.hindi_mode, stats)
            if not current.strip():
                continue

        # Step D: Symbol cleanup & whitespace normalization
        if opts.remove_noise_symbols:
            current = _strip_noise_symbols(current, stats)
            if not current:
                continue

        if opts.normalize_formatting:
            current = re.sub(r"[ \t]+", " ", current).strip()

        if current:
            pass1.append((current, pg))

    # Pass 2: Multi-page repeated header/footer pattern removal
    pass2 = _remove_repeated_headers_and_footers(pass1, total_pages, opts, dataset, stats)

    # Pass 3: Duplicate consecutive lines
    if opts.remove_duplicates:
        pass3: list[str] = []
        last_norm = ""
        for ln in pass2:
            if not ln:
                pass3.append("")
                continue
            norm = _normalize_for_comparison(ln)
            if norm and last_norm and _is_near_duplicate(norm, last_norm):
                stats.removed_duplicate_lines += 1
                _record_sample(stats, "duplicates", ln)
                continue
            pass3.append(ln)
            last_norm = norm
    else:
        pass3 = pass2

    # Pass 4: Whitespace / blank-line normalization & optional hyphen wrap repair
    if opts.normalize_formatting:
        collapsed: list[str] = []
        blanks = 0
        for ln in pass3:
            if not ln.strip():
                blanks += 1
                if blanks == 1 and collapsed:
                    collapsed.append("")
            else:
                blanks = 0
                collapsed.append(ln.strip())
        while collapsed and not collapsed[-1]:
            collapsed.pop()
        joined = "\n".join(collapsed)

        if opts.fix_hyphenated_line_breaks:
            def _merge_hyphen(match: re.Match[str]) -> str:
                stats.merged_hyphenated_words += 1
                return f"{match.group(1)}{match.group(2)}"

            joined = re.sub(r"\b([a-z]{2,})-\n([a-z]{2,})\b", _merge_hyphen, joined)
    else:
        joined = "\n".join(pass3).strip()

    # Pass 5: Duplicate paragraphs (>= 30 chars)
    if opts.remove_duplicates and joined:
        paras = re.split(r"\n{2,}", joined)
        seen_paras: set[str] = set()
        kept_paras: list[str] = []
        for para in paras:
            p = para.strip()
            if not p:
                continue
            p_norm = _normalize_for_comparison(p.replace("\n", " "))
            if len(p_norm) >= 30 and p_norm in seen_paras:
                stats.removed_duplicate_paragraphs += 1
                _record_sample(stats, "duplicates", p)
                continue
            if len(p_norm) >= 30:
                seen_paras.add(p_norm)
            kept_paras.append(p)
        joined = "\n\n".join(kept_paras)

    # Validation check
    validation = validate_cleaned_text(joined, dataset)

    # Final stats
    stats.cleaned_char_count = len(joined)
    stats.characters_removed = max(0, stats.original_char_count - stats.cleaned_char_count)
    if stats.original_char_count > 0:
        stats.reduction_percent = round((stats.characters_removed / stats.original_char_count) * 100, 2)
    stats.cleaned_line_count = len(joined.split("\n")) if joined else 0
    stats.removed_lines_count = max(0, stats.original_line_count - stats.cleaned_line_count)

    return {
        "cleaned_text": joined,
        "stats": stats.to_dict(),
        "validation": validation,
        "dataset": dataset.to_summary(),
        "options_applied": asdict(opts),
    }
