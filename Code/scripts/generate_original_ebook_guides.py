"""Generate and validate original educational PDF study guides for Smart Library.

This module uses PyMuPDF (fitz.Story) for A4 editorial layout, two-pass exact
Table of Contents page-number resolution, PDF outline bookmarks, clickable TOC
links, vector SVG diagrams, styled tables, code/formula blocks, and strict
post-generation validation (openability, page counts, text extraction,
whitespace/sparse-page check, text clipping bounds, SHA-256).
"""

import argparse
import hashlib
import html
import json
import os
import sys
import pymupdf as fitz

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CODE_DIR = os.path.dirname(SCRIPT_DIR)
PROJECT_ROOT = os.path.dirname(CODE_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
if CODE_DIR not in sys.path:
    sys.path.insert(0, CODE_DIR)


EDITORIAL_CSS = """
@page {
  size: A4 portrait;
}
body {
  font-family: serif;
  color: #252923;
  font-size: 10.6pt;
  line-height: 1.54;
  margin: 0;
  padding: 0;
}
.cover-page {
  page-break-after: always;
  background-color: #F7F4EE;
  border: 1.5pt solid #B28236;
  padding: 26pt 28pt 22pt 28pt;
}
.cover-kicker {
  font-family: sans-serif;
  font-size: 8.5pt;
  font-weight: bold;
  letter-spacing: 1.4pt;
  color: #1E4D3B;
  text-transform: uppercase;
  border-bottom: 1pt solid #B28236;
  padding-bottom: 8pt;
  margin-bottom: 22pt;
}
.cover-badge {
  display: inline-block;
  font-family: sans-serif;
  font-size: 8.5pt;
  font-weight: bold;
  color: #FFFFFF;
  background-color: #1E4D3B;
  padding: 4pt 10pt;
  margin-bottom: 14pt;
  letter-spacing: 0.8pt;
}
.cover-title {
  font-family: serif;
  font-size: 24pt;
  line-height: 1.2;
  color: #1E4D3B;
  font-weight: bold;
  margin: 0 0 12pt 0;
}
.cover-subtitle {
  font-family: serif;
  font-size: 12pt;
  line-height: 1.45;
  color: #24221F;
  margin: 0 0 18pt 0;
}
.cover-rule {
  border: 0;
  border-top: 2pt solid #B28236;
  margin: 14pt 0 18pt 0;
}
.cover-art {
  text-align: center;
  margin: 14pt 0 18pt 0;
}
.cover-meta {
  background-color: #FFFFFF;
  border: 0.8pt solid #D5CEC0;
  border-left: 3.5pt solid #1E4D3B;
  padding: 11pt 14pt;
  font-family: sans-serif;
  font-size: 9pt;
  line-height: 1.5;
  color: #252923;
  margin-top: 12pt;
}
.cover-notice {
  background-color: #FAF6EC;
  border: 0.8pt solid #DFD2B5;
  padding: 9pt 12pt;
  font-family: sans-serif;
  font-size: 8.5pt;
  line-height: 1.45;
  color: #423A2B;
  margin-top: 12pt;
}
.toc-page {
  page-break-after: always;
}
.toc-title {
  font-family: serif;
  font-size: 18pt;
  color: #1E4D3B;
  border-bottom: 1.5pt solid #B28236;
  padding-bottom: 5pt;
  margin: 0 0 8pt 0;
}
.toc-intro {
  font-family: sans-serif;
  font-size: 9pt;
  color: #4A5147;
  margin: 0 0 12pt 0;
}
table.toc-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-family: sans-serif;
  font-size: 9.3pt;
  margin: 0 0 14pt 0;
}
table.toc-table th {
  background-color: #1E4D3B;
  color: #FFFFFF;
  padding: 5.5pt 7pt;
  text-align: left;
  font-size: 8.8pt;
}
table.toc-table td {
  padding: 4.8pt 7pt;
  border-bottom: 0.6pt solid #DED7C8;
}
table.toc-table td.toc-pg {
  text-align: right;
  font-weight: bold;
  color: #1E4D3B;
  width: 48pt;
}
.objectives-box {
  background-color: #F7F4EE;
  border: 0.8pt solid #D9D1C0;
  border-left: 3.5pt solid #B28236;
  padding: 9pt 12pt;
  font-size: 9.3pt;
  line-height: 1.45;
  margin-top: 10pt;
}
h1.chapter {
  font-family: serif;
  font-size: 15.5pt;
  color: #1E4D3B;
  border-bottom: 1.2pt solid #B28236;
  padding-bottom: 3.5pt;
  margin: 14pt 0 7pt 0;
  page-break-after: avoid;
}
h2.subhead {
  font-family: sans-serif;
  font-size: 11pt;
  font-weight: bold;
  color: #24221F;
  margin: 10pt 0 4pt 0;
  page-break-after: avoid;
}
p {
  margin: 0 0 6.5pt 0;
  text-align: justify;
}
ul, ol {
  margin: 0 0 7pt 0;
  padding-left: 16pt;
}
li {
  margin-bottom: 3pt;
}
.example-box {
  background-color: #F7F4EE;
  border: 0.7pt solid #DDD5C4;
  border-left: 3.5pt solid #1E4D3B;
  padding: 8pt 10pt;
  margin: 7pt 0 9pt 0;
  font-size: 9.4pt;
  line-height: 1.42;
  break-inside: avoid;
}
.note-box {
  background-color: #FAF6EC;
  border: 0.7pt solid #E2D5B7;
  border-left: 3.5pt solid #B28236;
  padding: 8pt 10pt;
  margin: 7pt 0 9pt 0;
  font-size: 9.4pt;
  line-height: 1.42;
  break-inside: avoid;
}
.exercise-box {
  background-color: #F3F6F4;
  border: 0.7pt solid #C9D6CE;
  border-left: 3.5pt solid #24221F;
  padding: 8pt 10pt;
  margin: 7pt 0 9pt 0;
  font-size: 9.4pt;
  line-height: 1.42;
  break-inside: avoid;
}
.box-label {
  font-family: sans-serif;
  font-size: 8.5pt;
  font-weight: bold;
  text-transform: uppercase;
  letter-spacing: 0.5pt;
  color: #1E4D3B;
  margin-bottom: 3pt;
  display: block;
}
.diagram-wrap {
  background-color: #FFFFFF;
  border: 0.7pt solid #DDD5C4;
  padding: 8pt 8pt 6pt 8pt;
  margin: 8pt 0 10pt 0;
  text-align: center;
  break-inside: avoid;
}
.diagram-caption {
  font-family: sans-serif;
  font-size: 8.4pt;
  color: #555C53;
  margin-top: 4pt;
  text-align: center;
}
table.data-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  margin: 7pt 0 10pt 0;
  font-family: sans-serif;
  font-size: 8.7pt;
  line-height: 1.35;
  break-inside: avoid;
}
table.data-table th {
  background-color: #1E4D3B;
  color: #FFFFFF;
  padding: 5pt 6pt;
  text-align: left;
  font-weight: bold;
}
table.data-table td {
  border: 0.6pt solid #D6CFC0;
  padding: 4.5pt 6pt;
  vertical-align: top;
}
table.data-table tr:nth-child(even) td {
  background-color: #FAF8F3;
}
pre.code-block {
  background-color: #F4F1EA;
  color: #1E2420;
  font-family: monospace;
  font-size: 8.3pt;
  line-height: 1.38;
  padding: 6pt 9pt;
  margin: 6pt 0 9pt 0;
  border: 0.7pt solid #D6CFC0;
  border-left: 3pt solid #B28236;
  white-space: pre-wrap;
  break-inside: avoid;
}
.formula-block {
  background-color: #FAF6EC;
  border: 0.7pt solid #E0D3B4;
  padding: 6pt 10pt;
  margin: 6pt 0 8pt 0;
  font-family: monospace;
  font-size: 9pt;
  color: #1E4D3B;
  text-align: center;
  break-inside: avoid;
}
.ref-list {
  font-family: sans-serif;
  font-size: 8.6pt;
  line-height: 1.45;
  color: #2E342D;
}
.ref-list li {
  margin-bottom: 4.5pt;
}
"""

AUTHOR_NAME = "Smart Library Editorial Team"


def _build_cover_svg(accent_label):
    esc = html.escape(accent_label)
    return f"""
<svg width="420" height="86" viewBox="0 0 420 86" xmlns="http://www.w3.org/2000/svg">
  <rect x="6" y="8" width="408" height="70" rx="6" fill="#FFFFFF" stroke="#B28236" stroke-width="1.2"/>
  <rect x="14" y="16" width="54" height="54" rx="4" fill="#1E4D3B"/>
  <line x1="26" y1="30" x2="56" y2="30" stroke="#F7F4EE" stroke-width="2.2"/>
  <line x1="26" y1="42" x2="56" y2="42" stroke="#B28236" stroke-width="2.2"/>
  <line x1="26" y1="54" x2="48" y2="54" stroke="#F7F4EE" stroke-width="2.2"/>
  <text x="84" y="38" font-size="11" font-weight="bold" fill="#1E4D3B">SMART LIBRARY DIGITAL ARCHIVE</text>
  <text x="84" y="57" font-size="10" fill="#555C53">{esc}</text>
</svg>"""


def build_cover_html(guide):
    cover_svg = _build_cover_svg(guide["cover_motif"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><style>{EDITORIAL_CSS}</style></head>
<body>
<div class="cover-page" style="page-break-after: auto;">
  <div class="cover-kicker">SMART LIBRARY DIGITAL EDITION  |  ORIGINAL COMPANION STUDY GUIDE</div>
  <div class="cover-badge">{html.escape(guide["category"].upper())}  ·  {html.escape(guide["genre"].upper())}</div>
  <div class="cover-title">{html.escape(guide["title"])}</div>
  <div class="cover-subtitle">{html.escape(guide["subtitle"])}</div>
  <hr class="cover-rule"/>
  <div class="cover-art">{cover_svg}</div>
  <div class="cover-meta">
    <b>Authored by:</b> {AUTHOR_NAME}<br/>
    <b>Catalog Identifier:</b> {html.escape(guide["ebook_id"])}  |  <b>Language:</b> English<br/>
    <b>Edition Scope:</b> Original structured study workbook with diagrams, tables, worked examples, exercises, and open references.
  </div>
  <div class="cover-notice">
    <b>Copyright &amp; Attribution Notice:</b> This volume is an original companion study guide created
    specifically for the Smart Library Management System by the Smart Library Editorial Team. It does not
    reproduce copyrighted chapters, commercial text, or third-party author attribution. Concepts are
    explained independently with original examples, visual schematics, and cited public educational sources.
  </div>
</div>
</body></html>"""


def build_toc_html(guide, toc_map):
    toc_rows = []
    for idx, ch in enumerate(guide["chapters"], start=1):
        sec_id = f"sec_{idx}"
        pg_label = str(toc_map.get(sec_id, "..."))
        toc_rows.append(
            f'<tr>'
            f'<td style="width:36pt; font-weight:bold; color:#1E4D3B;">{idx:02d}</td>'
            f'<td>{html.escape(ch["heading"])}</td>'
            f'<td class="toc-pg">p. {pg_label}</td>'
            f'</tr>'
        )
    refs_pg = str(toc_map.get("sec_refs", "..."))
    toc_rows.append(
        f'<tr>'
        f'<td style="width:36pt; font-weight:bold; color:#B28236;">REF</td>'
        f'<td>References &amp; Open Educational Sources</td>'
        f'<td class="toc-pg">p. {refs_pg}</td>'
        f'</tr>'
    )
    objectives_li = "".join(
        f"<li>{html.escape(obj)}</li>" for obj in guide["learning_objectives"]
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><style>{EDITORIAL_CSS}</style></head>
<body>
<div class="toc-page" style="page-break-after: auto;">
  <div class="toc-title">Table of Contents &amp; Study Roadmap</div>
  <p class="toc-intro">Use the structured sequence below to navigate chapters, worked examples, diagrams, and self-assessment exercises. Every page number corresponds to the paginated digital edition.</p>
  <table class="toc-table">
    <tr><th>No.</th><th>Section / Chapter</th><th style="text-align:right;">Page</th></tr>
    {''.join(toc_rows)}
  </table>
  <div class="objectives-box">
    <span class="box-label">Learning Objectives Upon Completion</span>
    <ul style="margin-bottom:0;">{objectives_li}</ul>
  </div>
</div>
</body></html>"""


def build_body_html(guide):
    chapters_html = []
    for idx, ch in enumerate(guide["chapters"], start=1):
        sec_id = f"sec_{idx}"
        chapters_html.append(
            f'<h1 class="chapter" id="{sec_id}">{idx}. {html.escape(ch["heading"])}</h1>\n'
            f'{ch["body_html"]}'
        )
    refs_li = "".join(
        f'<li><b>{html.escape(ref["source"])}</b> — {html.escape(ref["note"])} '
        f'<span style="color:#1E4D3B;">({html.escape(ref["url"])})</span></li>'
        for ref in guide["references"]
    )
    chapters_html.append(
        '<h1 class="chapter" id="sec_refs">References &amp; Open Educational Sources</h1>\n'
        '<p>All explanations, Python listings, diagrams, tables, and review problems in this '
        'study guide are original instructional material authored by the Smart Library Editorial Team. '
        'The openly accessible documentation and academic references below support deeper verification '
        'and independent study.</p>\n'
        f'<ol class="ref-list">{refs_li}</ol>'
    )
    body = "".join(chapters_html)
    body = body.replace("<thead>", "").replace("</thead>", "").replace("<tbody>", "").replace("</tbody>", "")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/><style>{EDITORIAL_CSS}</style></head>
<body>
{body}
</body></html>"""


def _render_story_segment(html_str, out_path, is_cover=False):
    """Render an HTML segment onto A4 pages cleanly without cross-segment bleed."""
    positions = {}

    def pos_cb(el):
        if el.id and el.id not in positions:
            positions[el.id] = int(el.rect_num)

    def rectfn(rect_num, filled):
        mediabox = fitz.paper_rect("a4")
        if is_cover:
            where = mediabox + (42, 42, -42, -42)
        else:
            where = mediabox + (50, 58, -50, -54)
        return mediabox, where, None

    story = fitz.Story(html=html_str)
    writer = fitz.DocumentWriter(out_path)
    story.write(writer, rectfn, positionfn=pos_cb)
    writer.close()
    return positions


def _apply_headers_footers_links_metadata(pdf_path, guide, positions):
    """Add running headers/footers, TOC clickable links, outline bookmarks, and PDF metadata."""
    doc = fitz.open(pdf_path)
    total_pages = doc.page_count
    header_color = (30 / 255.0, 77 / 255.0, 59 / 255.0)
    rule_color = (178 / 255.0, 130 / 255.0, 54 / 255.0)
    muted_color = (85 / 255.0, 92 / 255.0, 83 / 255.0)

    short_title = guide["title"]
    if len(short_title) > 64:
        short_title = short_title[:61] + "..."

    for idx in range(total_pages):
        page = doc.load_page(idx)
        page_num = idx + 1
        if page_num == 1:
            continue

        # Subtle running header on pages 2..N
        page.insert_text(
            (50, 34),
            short_title,
            fontname="helv",
            fontsize=8.2,
            color=header_color,
        )
        page.insert_text(
            (462, 34),
            f"{guide['category']}",
            fontname="helv",
            fontsize=8.2,
            color=muted_color,
        )
        page.draw_line((50, 41), (545, 41), color=rule_color, width=0.7)

        # Running footer on pages 2..N
        page.draw_line((50, 798), (545, 798), color=(0.82, 0.79, 0.73), width=0.6)
        page.insert_text(
            (50, 813),
            f"{AUTHOR_NAME}  |  Original Study Guide",
            fontname="helv",
            fontsize=8.2,
            color=muted_color,
        )
        pg_text = f"Page {page_num} of {total_pages}"
        page.insert_text(
            (545 - len(pg_text) * 4.2, 813),
            pg_text,
            fontname="helv",
            fontsize=8.2,
            color=header_color,
        )

    # Add clickable internal links on TOC page (page index 1)
    if total_pages >= 2:
        toc_page = doc.load_page(1)
        toc_entries = [
            (f"sec_{idx}", ch["heading"])
            for idx, ch in enumerate(guide["chapters"], start=1)
        ] + [("sec_refs", "References & Open Educational Sources")]

        for sec_id, heading_text in toc_entries:
            target_pg = positions.get(sec_id)
            if not target_pg or not (1 <= target_pg <= total_pages):
                continue
            search_key = heading_text[:36]
            hits = toc_page.search_for(search_key)
            if hits:
                rect = hits[0]
                row_rect = fitz.Rect(50, rect.y0 - 2, 545, rect.y1 + 2)
                toc_page.insert_link({
                    "kind": fitz.LINK_GOTO,
                    "from": row_rect,
                    "page": target_pg - 1,
                })

    # Add native PDF outline (TOC tree)
    outline = [[1, "Cover", 1], [1, "Table of Contents", 2]]
    for idx, ch in enumerate(guide["chapters"], start=1):
        pg = positions.get(f"sec_{idx}", 3)
        outline.append([1, f"{idx}. {ch['heading']}", pg])
    outline.append([1, "References & Open Educational Sources", positions.get("sec_refs", total_pages)])
    doc.set_toc(outline)

    doc.set_metadata({
        "title": guide["title"],
        "author": AUTHOR_NAME,
        "subject": f"{guide['category']} — {guide['genre']} (Original Study Guide)",
        "keywords": f"Smart Library, Study Guide, {guide['category']}, {guide['genre']}, {guide['ebook_id']}",
        "creator": "Smart Library Editorial Publishing Pipeline (PyMuPDF)",
    })

    tmp_out = pdf_path + ".tmp"
    doc.save(tmp_out, deflate=True, garbage=4)
    doc.close()
    os.replace(tmp_out, pdf_path)


def generate_single_guide(guide, stage_dir):
    """Generate one study guide PDF with isolated cover, TOC, and body segments."""
    os.makedirs(stage_dir, exist_ok=True)
    out_path = os.path.join(stage_dir, f"{guide['ebook_id']}.pdf")
    cover_tmp = out_path + ".cover.pdf"
    toc_tmp = out_path + ".toc.pdf"
    body_tmp = out_path + ".body.pdf"

    _render_story_segment(build_cover_html(guide), cover_tmp, is_cover=True)
    body_positions = _render_story_segment(build_body_html(guide), body_tmp, is_cover=False)

    # First render TOC with temporary offsets to measure TOC page count (normally 1 page)
    draft_toc_map = {k: v + 2 for k, v in body_positions.items()}
    _render_story_segment(build_toc_html(guide, draft_toc_map), toc_tmp, is_cover=False)

    doc_cov = fitz.open(cover_tmp)
    doc_toc = fitz.open(toc_tmp)
    doc_body = fitz.open(body_tmp)
    toc_offset = doc_cov.page_count + doc_toc.page_count
    doc_toc.close()

    # Re-render TOC if page count differed from 1
    final_toc_map = {k: v + toc_offset for k, v in body_positions.items()}
    if toc_offset != 2:
        _render_story_segment(build_toc_html(guide, final_toc_map), toc_tmp, is_cover=False)
    doc_toc = fitz.open(toc_tmp)

    merged = fitz.open()
    merged.insert_pdf(doc_cov)
    merged.insert_pdf(doc_toc)
    merged.insert_pdf(doc_body)
    merged.save(out_path, deflate=True, garbage=4)

    merged.close()
    doc_cov.close()
    doc_toc.close()
    doc_body.close()

    for tmp_f in (cover_tmp, toc_tmp, body_tmp):
        if os.path.exists(tmp_f):
            os.remove(tmp_f)

    _apply_headers_footers_links_metadata(out_path, guide, final_toc_map)
    return out_path, final_toc_map


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_generated_pdf(pdf_path, expected_title, expected_author=AUTHOR_NAME):
    """Validate openability, A4 dimensions, non-sparse pages, clipping bounds, and metadata."""
    errors = []
    if not os.path.isfile(pdf_path):
        return False, {"errors": ["PDF file missing."]}

    doc = fitz.open(pdf_path)
    if doc.needs_pass or doc.page_count < 7:
        errors.append(f"Unexpected page count or encryption: pages={doc.page_count}")

    meta = doc.metadata or {}
    if meta.get("title") != expected_title:
        errors.append(f"PDF title metadata mismatch: {meta.get('title')!r}")
    if meta.get("author") != expected_author:
        errors.append(f"PDF author metadata mismatch: {meta.get('author')!r}")

    page_stats = []
    sparse_pages = []
    clipped_pages = []
    total_words = 0

    for i in range(doc.page_count):
        page = doc.load_page(i)
        rect = page.rect
        if abs(rect.width - 595.0) > 2.0 or abs(rect.height - 842.0) > 2.0:
            errors.append(f"Page {i+1} not A4 portrait: {rect.width}x{rect.height}")

        text = (page.get_text("text") or "").strip()
        words = text.split()
        wc = len(words)
        total_words += wc

        blocks = [b for b in (page.get_text("blocks") or []) if len(b) >= 5 and (b[4] or "").strip()]
        out_of_bounds = [
            (round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1))
            for b in blocks
            if b[0] < -1.0 or b[1] < -1.0 or b[2] > rect.width + 1.0 or b[3] > rect.height + 1.0
        ]
        if out_of_bounds:
            clipped_pages.append({"page": i + 1, "blocks": out_of_bounds})

        # Page 1 is cover page; page 2 is TOC; pages 3..N are content & references pages
        is_body_or_tail = (i + 1) >= 3
        if not text:
            sparse_pages.append({"page": i + 1, "words": wc, "reason": "empty"})
        elif is_body_or_tail and wc < 140:
            sparse_pages.append({"page": i + 1, "words": wc, "reason": "sparse_body_page"})

        page_stats.append({
            "page": i + 1,
            "words": wc,
            "chars": len(text),
        })

    doc.close()

    if sparse_pages:
        errors.append(f"Sparse or empty pages detected: {sparse_pages}")
    if clipped_pages:
        errors.append(f"Text clipping outside page bounds: {clipped_pages}")

    body_pages = page_stats[2:-1] if len(page_stats) > 3 else page_stats
    avg_body_words = round(sum(p["words"] for p in body_pages) / max(len(body_pages), 1), 1)
    avg_all_words = round(total_words / max(len(page_stats), 1), 1)

    report = {
        "pdf_path": pdf_path,
        "page_count": len(page_stats),
        "file_size": os.path.getsize(pdf_path),
        "sha256": sha256_file(pdf_path),
        "total_words": total_words,
        "avg_words_per_page_all": avg_all_words,
        "avg_words_per_page_body": avg_body_words,
        "min_body_words": min((p["words"] for p in body_pages), default=0),
        "max_body_words": max((p["words"] for p in body_pages), default=0),
        "sparse_pages": sparse_pages,
        "clipped_pages": clipped_pages,
        "page_stats": page_stats,
        "metadata_title": meta.get("title", ""),
        "metadata_author": meta.get("author", ""),
        "errors": errors,
        "valid": len(errors) == 0,
    }
    return len(errors) == 0, report


def load_all_guides():
    from ebook_guide_contents_part1 import GUIDES_PART_1
    from ebook_guide_contents_part2 import GUIDES_PART_2
    return GUIDES_PART_1 + GUIDES_PART_2


def main():
    parser = argparse.ArgumentParser(description="Generate and validate 8 original Smart Library PDF guides.")
    parser.add_argument(
        "--stage-dir",
        default=os.path.join(PROJECT_ROOT, "Database", "StagingDigitalBooks"),
        help="Staging directory for generated PDFs.",
    )
    parser.add_argument(
        "--report-json",
        default=os.path.join(PROJECT_ROOT, "Database", "StagingDigitalBooks", "generation_validation_report.json"),
        help="Path to write JSON validation summary.",
    )
    args = parser.parse_args()

    guides = load_all_guides()
    results = []
    all_ok = True

    for g in guides:
        pdf_path, toc_positions = generate_single_guide(g, args.stage_dir)
        valid, val_report = validate_generated_pdf(pdf_path, g["title"])
        val_report["ebook_id"] = g["ebook_id"]
        val_report["title"] = g["title"]
        val_report["description"] = g["description"]
        val_report["toc_positions"] = toc_positions
        results.append(val_report)
        if not valid:
            all_ok = False

    summary = {
        "stage_dir": os.path.abspath(args.stage_dir),
        "total_guides": len(results),
        "all_valid": all_ok,
        "guides": results,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.report_json)), exist_ok=True)
    with open(args.report_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print(json.dumps({
        "all_valid": all_ok,
        "stage_dir": summary["stage_dir"],
        "summary": [
            {
                "ebook_id": r["ebook_id"],
                "pages": r["page_count"],
                "total_words": r["total_words"],
                "avg_body_words": r["avg_words_per_page_body"],
                "min_body_words": r["min_body_words"],
                "size": r["file_size"],
                "valid": r["valid"],
                "errors": r["errors"],
            }
            for r in results
        ],
    }, indent=2))

    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
