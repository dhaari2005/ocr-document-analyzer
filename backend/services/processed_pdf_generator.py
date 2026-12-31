"""Generate ONE consolidated PDF containing ONLY the 8 readable final analysis sections.

Strictly guarantees:
  - NO raw JSON, NO `json.dumps` serialization into visible PDF content, NO `<pre>` JSON blocks,
    NO curly braces, NO programming-style snake_case keys.
  - NO original uploaded PDF pages or images.
  - NO raw OCR text, NO Cleaned Document section, NO Processed Document section.
  - NO extra sections beyond the exact 8 required sections per detected document:
      1. Document Type
      2. Document Purpose
      3. AI Analysis
      4. Extracted Information (Names and Parties, Dates, Amounts and Financial Details, Important Clauses)
      5. Requirements and Conditions
      6. Other Supporting Details
      7. Structured Deed Extraction (readable Keyword: Answer format only)
      8. Supporting Documents (Required / Recommended / Optional)
"""

from __future__ import annotations

import html
import io
import json
from pathlib import Path
from typing import Any

import pymupdf

from services.readable_formatter import format_deed_json_to_text

_WINDOWS_FONTS_DIR = Path(r"C:\Windows\Fonts")

_EXTRACTED_INFO_FIELDS: tuple[tuple[str, str], ...] = (
    ("names_and_parties", "Names and Parties"),
    ("dates", "Dates"),
    ("amounts_and_financial_details", "Amounts and Financial Details"),
    ("important_clauses", "Important Clauses"),
)


def _esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _strip_json_syntax(value: str) -> str:
    """Convert any accidental JSON string/array/dict into normal readable words (never raw JSON)."""
    text = str(value or "").strip()
    if text.startswith("[") and text.endswith("]"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return "; ".join(_strip_json_syntax(str(item)) for item in parsed if item is not None)
        except ValueError:
            pass
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return "; ".join(
                    f"{str(k).replace('_', ' ').title()}: {_strip_json_syntax(str(v))}"
                    for k, v in parsed.items()
                )
        except ValueError:
            pass
    return text.replace("{", "(").replace("}", ")")


def _needs_unicode_font(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def _font_setup(all_text: str) -> tuple[pymupdf.Archive | None, str]:
    """Use Nirmala.ttf on Windows when Tamil/Indic/₹ glyphs appear; otherwise built-in font."""
    if _needs_unicode_font(all_text) and (_WINDOWS_FONTS_DIR / "Nirmala.ttf").is_file():
        css_parts = ["@font-face { font-family: 'DocSans'; src: url('Nirmala.ttf'); }"]
        if (_WINDOWS_FONTS_DIR / "NirmalaB.ttf").is_file():
            css_parts.append("@font-face { font-family: 'DocSans'; font-weight: bold; src: url('NirmalaB.ttf'); }")
        css_parts.append("body { font-family: 'DocSans', sans-serif; }")
        return pymupdf.Archive(str(_WINDOWS_FONTS_DIR)), "\n".join(css_parts)

    return None, "body { font-family: sans-serif; }"


def _humanize_label(raw_label: str) -> str:
    text = raw_label.replace("_", " ").replace("-", " ").strip()
    return " ".join(part.capitalize() for part in text.split()) or "Field"


def _render_deed_keyword_rows(deed_readable_text: str) -> str:
    """Render `Label: Value` lines as a clean readable Keyword / Answer table (zero JSON)."""
    rows: list[str] = []
    for raw_line in deed_readable_text.splitlines():
        line = _strip_json_syntax(raw_line.strip())
        if not line:
            continue
        if ":" in line:
            label, value = line.split(":", 1)
            clean_label = _humanize_label(label)
            clean_value = _strip_json_syntax(value.strip()) or "Not Found"
            rows.append(
                f"<tr><td class='field-col'>{_esc(clean_label)}</td><td>{_esc(clean_value)}</td></tr>"
            )
        else:
            rows.append(f"<tr><td colspan='2'>{_esc(line)}</td></tr>")
    if not rows:
        return "<div class='muted'>Not applicable for this document type.</div>"
    return (
        "<table class='info-table' style='margin-bottom: 0;'>"
        "<colgroup><col style='width: 30%;' /><col style='width: 70%;' /></colgroup>"
        + "".join(rows)
        + "</table>"
    )


def _render_document_sections_html(doc: dict[str, Any]) -> tuple[str, str]:
    """Render ONLY the exact 8 required sections for one detected document."""
    doc_index = doc.get("document_index") or 1
    doc_type = _strip_json_syntax(str(doc.get("detected_document_type") or "Unknown Document").strip())
    page_range = str(doc.get("page_range_label") or "").strip()
    page_label = "Uploaded Image" if page_range == "Image" else f"Original PDF Pages: {page_range}"
    status = str(doc.get("status") or "analyzed")
    has_error = status in {"error", "unreadable"}
    boundary_reason = _strip_json_syntax(str(doc.get("boundary_reason") or "").strip())

    analysis = doc.get("analysis") if isinstance(doc.get("analysis"), dict) else None

    # Read extracted JSON internally and convert ONLY into human-readable keyword-answer text
    deed_readable_text = str(doc.get("deed_readable_text") or "").strip()
    if (
        not deed_readable_text
        and isinstance(doc.get("extracted_json"), dict)
        and doc["extracted_json"].get("document_type")
    ):
        deed_readable_text = format_deed_json_to_text(doc["extracted_json"])

    badges = [f"<span class='badge badge-type'>{_esc(doc_type)}</span>"]
    if page_range:
        badges.append(f"<span class='badge'>{_esc(page_label)}</span>")
    if has_error:
        badges.append(f"<span class='badge badge-err'>{_esc('Unreadable' if status == 'unreadable' else 'Error')}</span>")

    parts: list[str] = [
        "<div class='doc-card'>",
        f"<div class='doc-card-header'><strong>Document {_esc(doc_index)}</strong> {' '.join(badges)}</div>",
    ]
    sample_chunks: list[str] = [doc_type, page_label]

    if has_error:
        err_msg = _strip_json_syntax(str(doc.get("error") or "Insufficient readable text or AI processing error."))
        parts.append(
            f"<div class='box box-err'><strong>Could not fully analyze Document {_esc(doc_index)}</strong><p>{_esc(err_msg)}</p></div>"
        )
        sample_chunks.append(err_msg)

    if analysis:
        detected = _strip_json_syntax(str(analysis.get("detected_document_type") or doc_type).strip())
        purpose = _strip_json_syntax(str(analysis.get("document_purpose") or "Not mentioned").strip())
        ai_text = _strip_json_syntax(str(analysis.get("complete_text_analysis") or "No analysis returned.").strip())
        page_sub = boundary_reason or f"{int(doc.get('page_count') or 1)} page(s) analyzed independently"
        key_info = analysis.get("key_information") if isinstance(analysis.get("key_information"), dict) else {}
        sample_chunks.extend([detected, purpose, ai_text])

        # 1. Document Type
        parts.append(
            "<div class='box box-subtle'>"
            "<div class='sec-title'>1. Document Type</div>"
            f"<div class='value-lg'>{_esc(detected)}</div>"
            f"<div class='sub'>{_esc(page_sub)}</div>"
            "</div>"
        )

        # 2. Document Purpose
        parts.append(
            "<div class='box'>"
            "<div class='sec-title'>2. Document Purpose</div>"
            f"<div class='value'>{_esc(purpose)}</div>"
            "</div>"
        )

        # 3. AI Analysis
        parts.append(
            "<div class='box'>"
            "<div class='sec-title'>3. AI Analysis</div>"
            f"<div class='preserve'>{_esc(ai_text)}</div>"
            "</div>"
        )

        # 4. Extracted Information (Names and Parties, Dates, Amounts and Financial Details, Important Clauses)
        info_rows: list[str] = []
        for key, label in _EXTRACTED_INFO_FIELDS:
            items = key_info.get(key) or []
            if isinstance(items, list) and items:
                content = "<br/>".join(f"&bull; {_esc(_strip_json_syntax(str(item)))}" for item in items)
                sample_chunks.extend(str(item) for item in items)
                info_rows.append(f"<tr><td class='field-col'>{_esc(label)}</td><td>{content}</td></tr>")
            else:
                info_rows.append(f"<tr><td class='field-col'>{_esc(label)}</td><td class='muted'>None identified</td></tr>")
        parts.append(
            "<div class='sec-title' style='margin-top: 7pt;'>4. Extracted Information</div>"
            "<table class='info-table'>"
            "<colgroup><col style='width: 30%;' /><col style='width: 70%;' /></colgroup>"
            + "".join(info_rows)
            + "</table>"
        )

        # 5. Requirements and Conditions
        req_items = key_info.get("requirements_and_conditions") or []
        parts.append("<div class='box'><div class='sec-title'>5. Requirements and Conditions</div>")
        if isinstance(req_items, list) and req_items:
            sample_chunks.extend(str(item) for item in req_items)
            parts.append("<ul>" + "".join(f"<li>{_esc(_strip_json_syntax(str(item)))}</li>" for item in req_items) + "</ul>")
        else:
            parts.append("<div class='muted'>None identified</div>")
        parts.append("</div>")

        # 6. Other Supporting Details
        other_items = key_info.get("other_supporting_details") or []
        parts.append("<div class='box'><div class='sec-title'>6. Other Supporting Details</div>")
        if isinstance(other_items, list) and other_items:
            sample_chunks.extend(str(item) for item in other_items)
            parts.append("<ul>" + "".join(f"<li>{_esc(_strip_json_syntax(str(item)))}</li>" for item in other_items) + "</ul>")
        else:
            parts.append("<div class='muted'>None identified</div>")
        parts.append("</div>")

        # 7. Structured Deed Extraction (human-readable Keyword / Answer format ONLY — zero JSON)
        parts.append(
            "<div class='box box-accent'>"
            "<div class='sec-title' style='color: #1e3a8a;'>7. Structured Deed Extraction</div>"
        )
        if deed_readable_text:
            sample_chunks.append(deed_readable_text)
            parts.append(_render_deed_keyword_rows(deed_readable_text))
        else:
            parts.append("<div class='muted'>Not applicable for this document type.</div>")
        parts.append("</div>")

        # 8. Supporting Documents (Required / Recommended / Optional)
        sup_sections = [
            ("Required", "Documents explicitly identified as required.", analysis.get("required_supporting_documents") or []),
            ("Recommended", "AI-recommended supporting documents.", analysis.get("recommended_supporting_documents") or []),
            ("Optional", "Conditionally useful documents.", analysis.get("optional_supporting_documents") or []),
        ]
        sup_html_parts = ["<div class='sec-title' style='margin-top: 7pt;'>8. Supporting Documents</div>"]
        for s_title, s_sub, s_items in sup_sections:
            sup_html_parts.append(f"<div class='sup-group'><strong>{_esc(s_title)}</strong> <span class='sub'>({_esc(s_sub)})</span>")
            if isinstance(s_items, list) and s_items:
                lis: list[str] = []
                for entry in s_items:
                    if not isinstance(entry, dict):
                        continue
                    d_name = _strip_json_syntax(str(entry.get("document") or "").strip())
                    reason = _strip_json_syntax(str(entry.get("reason") or "").strip())
                    sample_chunks.extend([d_name, reason])
                    lis.append(
                        f"<li><strong>{_esc(d_name)}</strong>"
                        + (f"<br/><span class='sub'>Reason: {_esc(reason)}</span>" if reason else "")
                        + "</li>"
                    )
                sup_html_parts.append(f"<ul>{''.join(lis)}</ul>")
            else:
                sup_html_parts.append("<div class='muted' style='margin-top: 2pt;'>None identified for this document.</div>")
            sup_html_parts.append("</div>")
        parts.append("".join(sup_html_parts))

    parts.append("</div>")
    return "".join(parts), " ".join(sample_chunks)


def generate_results_export_pdf_bytes(
    *,
    filename: str,
    documents: list[dict[str, Any]],
) -> bytes:
    """Generate ONE consolidated readable PDF containing strictly the 8 sections per document."""
    if not documents:
        raise ValueError("No processed document results provided for PDF export.")

    clean_name = _strip_json_syntax(str(filename or "Uploaded Document").strip())
    total_docs = len(documents)

    card_blocks: list[str] = []
    font_samples: list[str] = [clean_name]
    for doc in documents:
        if not isinstance(doc, dict):
            continue
        html_block, sample = _render_document_sections_html(doc)
        card_blocks.append(html_block)
        font_samples.append(sample)

    if not card_blocks:
        raise ValueError("No valid processed document results provided for PDF export.")

    joined_cards = ""
    for i, block in enumerate(card_blocks):
        if i == 0:
            joined_cards += block
        else:
            joined_cards += f"<div style='page-break-before: always;'>{block}</div>"

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{ font-size: 9pt; color: #0f172a; line-height: 1.45; }}
  .top-header {{
    border-bottom: 1.4pt solid #1d4ed8;
    padding-bottom: 6pt;
    margin-bottom: 12pt;
  }}
  .top-title {{ font-size: 13pt; font-weight: bold; color: #0f172a; margin: 0; }}
  .doc-card {{
    border: 0.8pt solid #cbd5e1;
    border-radius: 4pt;
    padding: 10pt 12pt;
    background: #ffffff;
  }}
  .doc-card-header {{
    background: #f8fafc;
    border-bottom: 0.7pt solid #cbd5e1;
    margin: -10pt -12pt 9pt -12pt;
    padding: 8pt 12pt;
    font-size: 10.5pt;
    color: #0f172a;
  }}
  .badge {{
    display: inline-block;
    font-size: 7.4pt;
    padding: 1.5pt 5pt;
    margin-left: 4pt;
    border-radius: 8pt;
    border: 0.5pt solid #cbd5e1;
    background: #ffffff;
    color: #334155;
  }}
  .badge-type {{ background: #ecfdf5; border-color: #a7f3d0; color: #047857; font-weight: bold; }}
  .badge-err {{ background: #fef2f2; border-color: #fecaca; color: #b91c1c; }}
  .value-lg {{ font-size: 11.5pt; font-weight: bold; color: #0f172a; margin-top: 2pt; }}
  .value {{ font-size: 8.8pt; color: #0f172a; margin-top: 2pt; }}
  .sub {{ font-size: 7.6pt; color: #475569; margin-top: 1.5pt; }}
  .sec-title {{ font-size: 9pt; font-weight: bold; color: #0f172a; margin-bottom: 3pt; }}
  .box {{ border: 0.6pt solid #e2e8f0; background: #fcfdff; border-radius: 3pt; padding: 6pt 8pt; margin-bottom: 7pt; }}
  .box-accent {{ border-color: #bfdbfe; background: #eff6ff; }}
  .box-subtle {{ background: #f8fafc; font-size: 8.2pt; color: #334155; }}
  .box-err {{ border-color: #ef4444; background: #fef2f2; color: #7f1d1d; }}
  .info-table {{ width: 100%; border-collapse: collapse; margin-bottom: 7pt; }}
  .info-table td {{ border: 0.5pt solid #e2e8f0; padding: 3.5pt 6pt; font-size: 8.3pt; vertical-align: top; }}
  .field-col {{ width: 30%; font-weight: bold; color: #475569; background: #f8fafc; }}
  .sup-group {{ border: 0.5pt solid #e2e8f0; background: #f8fafc; padding: 5pt 8pt; margin-bottom: 5pt; font-size: 8.3pt; }}
  ul {{ margin: 2pt 0 2pt 14pt; padding: 0; }}
  li {{ margin-bottom: 2.5pt; }}
  .muted {{ color: #64748b; font-style: italic; font-size: 8.2pt; }}
  .preserve {{ white-space: pre-wrap; font-size: 8.6pt; line-height: 1.5; }}
</style>
</head>
<body>
  <div class='top-header'>
    <p class='top-title'>Uploaded File: {_esc(clean_name)} &mdash; Detected Documents: {total_docs}</p>
  </div>
  {joined_cards}
</body>
</html>"""

    archive, user_css = _font_setup("\n".join(font_samples))
    mediabox = pymupdf.paper_rect("a4")
    content_rect = mediabox + (36, 36, -36, -38)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    story = pymupdf.Story(html=html_doc, user_css=user_css, archive=archive)

    more = 1
    page_guard = 0
    while more and page_guard < 300:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(content_rect)
        story.draw(dev)
        writer.end_page()
        page_guard += 1
    writer.close()

    raw_pdf = buf.getvalue()
    if not raw_pdf or not raw_pdf.startswith(b"%PDF"):
        raise RuntimeError("Failed to generate consolidated PDF.")

    out_doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    try:
        total_pages = out_doc.page_count
        for idx in range(total_pages):
            page = out_doc.load_page(idx)
            w, h = page.rect.width, page.rect.height
            page.insert_text((w - 84, h - 18), f"Page {idx + 1} of {total_pages}", fontsize=7.2, color=(0.39, 0.45, 0.55))
        try:
            out_doc.subset_fonts()
        except Exception:
            pass
        return out_doc.tobytes(garbage=3, deflate=True)
    finally:
        out_doc.close()


def generate_individual_result_pdf_bytes(
    doc: dict[str, Any],
    *,
    original_filename: str,
) -> bytes:
    """Generate ONE standalone readable PDF containing strictly the 8 sections for a single document.

    Reuses the exact same `_render_document_sections_html` renderer (zero raw JSON,
    zero original PDF pages, zero raw/cleaned OCR text, zero extra sections).
    """
    if not isinstance(doc, dict):
        raise ValueError("Invalid document result provided for individual PDF generation.")

    clean_name = _strip_json_syntax(str(original_filename or "Uploaded Document").strip())
    html_block, sample = _render_document_sections_html(doc)

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  body {{ font-size: 9pt; color: #0f172a; line-height: 1.45; }}
  .top-header {{
    border-bottom: 1.4pt solid #1d4ed8;
    padding-bottom: 6pt;
    margin-bottom: 12pt;
  }}
  .top-title {{ font-size: 12.5pt; font-weight: bold; color: #0f172a; margin: 0; }}
  .doc-card {{
    border: 0.8pt solid #cbd5e1;
    border-radius: 4pt;
    padding: 10pt 12pt;
    background: #ffffff;
  }}
  .doc-card-header {{
    background: #f8fafc;
    border-bottom: 0.7pt solid #cbd5e1;
    margin: -10pt -12pt 9pt -12pt;
    padding: 8pt 12pt;
    font-size: 10.5pt;
    color: #0f172a;
  }}
  .badge {{
    display: inline-block;
    font-size: 7.4pt;
    padding: 1.5pt 5pt;
    margin-left: 4pt;
    border-radius: 8pt;
    border: 0.5pt solid #cbd5e1;
    background: #ffffff;
    color: #334155;
  }}
  .badge-type {{ background: #ecfdf5; border-color: #a7f3d0; color: #047857; font-weight: bold; }}
  .badge-err {{ background: #fef2f2; border-color: #fecaca; color: #b91c1c; }}
  .value-lg {{ font-size: 11.5pt; font-weight: bold; color: #0f172a; margin-top: 2pt; }}
  .value {{ font-size: 8.8pt; color: #0f172a; margin-top: 2pt; }}
  .sub {{ font-size: 7.6pt; color: #475569; margin-top: 1.5pt; }}
  .sec-title {{ font-size: 9pt; font-weight: bold; color: #0f172a; margin-bottom: 3pt; }}
  .box {{ border: 0.6pt solid #e2e8f0; background: #fcfdff; border-radius: 3pt; padding: 6pt 8pt; margin-bottom: 7pt; }}
  .box-accent {{ border-color: #bfdbfe; background: #eff6ff; }}
  .box-subtle {{ background: #f8fafc; font-size: 8.2pt; color: #334155; }}
  .box-err {{ border-color: #ef4444; background: #fef2f2; color: #7f1d1d; }}
  .info-table {{ width: 100%; border-collapse: collapse; margin-bottom: 7pt; }}
  .info-table td {{ border: 0.5pt solid #e2e8f0; padding: 3.5pt 6pt; font-size: 8.3pt; vertical-align: top; }}
  .field-col {{ width: 30%; font-weight: bold; color: #475569; background: #f8fafc; }}
  .sup-group {{ border: 0.5pt solid #e2e8f0; background: #f8fafc; padding: 5pt 8pt; margin-bottom: 5pt; font-size: 8.3pt; }}
  ul {{ margin: 2pt 0 2pt 14pt; padding: 0; }}
  li {{ margin-bottom: 2.5pt; }}
  .muted {{ color: #64748b; font-style: italic; font-size: 8.2pt; }}
  .preserve {{ white-space: pre-wrap; font-size: 8.6pt; line-height: 1.5; }}
</style>
</head>
<body>
  <div class='top-header'>
    <p class='top-title'>Source File: {_esc(clean_name)}</p>
  </div>
  {html_block}
</body>
</html>"""

    archive, user_css = _font_setup(f"{clean_name}\n{sample}")
    mediabox = pymupdf.paper_rect("a4")
    content_rect = mediabox + (36, 36, -36, -38)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    story = pymupdf.Story(html=html_doc, user_css=user_css, archive=archive)

    more = 1
    page_guard = 0
    while more and page_guard < 120:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(content_rect)
        story.draw(dev)
        writer.end_page()
        page_guard += 1
    writer.close()

    raw_pdf = buf.getvalue()
    if not raw_pdf or not raw_pdf.startswith(b"%PDF"):
        raise RuntimeError("Failed to generate individual processed PDF.")

    out_doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    try:
        total_pages = out_doc.page_count
        for idx in range(total_pages):
            page = out_doc.load_page(idx)
            w, h = page.rect.width, page.rect.height
            page.insert_text((w - 84, h - 18), f"Page {idx + 1} of {total_pages}", fontsize=7.2, color=(0.39, 0.45, 0.55))
        try:
            out_doc.subset_fonts()
        except Exception:
            pass
        return out_doc.tobytes(garbage=3, deflate=True)
    finally:
        out_doc.close()
