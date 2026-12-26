"""Module B: AI Study Assistant — Permission-gated E-Book content grounding via PyMuPDF."""

import re
import sqlite3

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

from modules.ai_assistant.ai_librarian import extract_search_terms
from modules.ebook_management import (
    get_approved_ebook_for_reader,
    get_approved_ebooks,
    get_ebook_reading_progress,
    get_user_ebook_reading_history,
    search_ebook_text,
)


MAX_STUDY_CONTEXT_CHARS = 4200
MAX_SAMPLED_PAGES = 3

_STUDY_TASK_HINTS = (
    ("mcq", ("mcq", "mcqs", "multiple choice", "quiz", "test me", "questions")),
    ("summary", ("summarize", "summary", "overview", "recap", "main points", "key ideas")),
    ("revision", ("revision", "notes", "cheat sheet", "study guide", "flashcard", "key takeaways")),
    ("explain", ("explain", "simple", "simplify", "what does", "meaning", "define", "term")),
)


def _detect_study_intent(prompt):
    lowered = (prompt or "").lower()
    for intent, cues in _STUDY_TASK_HINTS:
        if any(re.search(rf"\b{re.escape(c)}\b", lowered) for c in cues):
            return intent
    return "explain"


def _resolve_target_ebook(user_id, prompt, explicit_ebook_id=None):
    """Resolve an approved & published E-Book for study without ever exposing restricted books."""
    if explicit_ebook_id:
        book, file_path, total_pages = get_approved_ebook_for_reader(explicit_ebook_id)
        if book is None or not file_path:
            return None, None, 0, (
                "This E-Book is currently unavailable, pending review, or not published for study access. "
                "I cannot read or summarize restricted documents."
            )
        return book, file_path, total_pages, ""

    # Try matching approved E-Book titles/subjects from the user's question
    try:
        approved = get_approved_ebooks()
    except sqlite3.Error:
        approved = []

    terms, phrase = extract_search_terms(prompt)
    best_id = None
    best_score = 0.0
    for eb in approved:
        title_l = (eb.get("title") or "").lower()
        meta_l = f"{title_l} {(eb.get('category') or '').lower()} {(eb.get('genre') or '').lower()}"
        sc = 0.0
        if phrase and len(phrase) >= 3 and phrase.lower() in title_l:
            sc += 8.0
        for t in terms:
            if t in title_l:
                sc += 3.0
            elif t in meta_l:
                sc += 1.0
        if sc > best_score:
            best_score = sc
            best_id = eb["ebook_id"]

    if best_id and best_score >= 3.0:
        book, file_path, total_pages = get_approved_ebook_for_reader(best_id)
        if book is not None and file_path:
            return book, file_path, total_pages, ""

    # Fall back cleanly to member's most recently opened approved E-Book
    try:
        recent = get_user_ebook_reading_history(user_id, limit=5)
    except sqlite3.Error:
        recent = []

    for item in recent:
        if item.get("is_available", True):
            book, file_path, total_pages = get_approved_ebook_for_reader(item["ebook_id"])
            if book is not None and file_path:
                return book, file_path, total_pages, ""

    if approved:
        choices = ", ".join(f"{eb['title']} ({eb['ebook_id']})" for eb in approved[:5])
        return None, None, 0, (
            "Please open an approved E-Book in the PDF reader or mention its title so I can study it with you. "
            f"Available published E-Books include: {choices}."
        )
    return None, None, 0, "No published E-Books are currently available for study mode."


def _select_candidate_pages(ebook_id, total_pages, prompt, explicit_page=None, user_id=None):
    """Select up to MAX_SAMPLED_PAGES pages relevant to current reader position & query."""
    chosen = []

    def _add(pno):
        try:
            n = int(pno)
        except (TypeError, ValueError):
            return
        if 1 <= n <= total_pages and n not in chosen and len(chosen) < MAX_SAMPLED_PAGES:
            chosen.append(n)

    if explicit_page:
        _add(explicit_page)
    elif user_id:
        prog = get_ebook_reading_progress(ebook_id, user_id)
        if prog and prog.get("current_page"):
            _add(prog["current_page"])

    # Incorporate keyword search hits inside the PDF for topical questions
    terms, _phrase = extract_search_terms(prompt)
    for term in terms[:3]:
        ok, payload, _err, _code = search_ebook_text(ebook_id, term, max_results=3)
        if ok and isinstance(payload, dict):
            for match in payload.get("matches") or []:
                _add(match.get("page"))

    # Add adjacent body page or default opening body pages
    if chosen:
        base = chosen[0]
        _add(base + 1)
        _add(base - 1)
    else:
        default_start = 3 if total_pages >= 5 else 1
        for p in range(default_start, min(total_pages + 1, default_start + MAX_SAMPLED_PAGES)):
            _add(p)

    return sorted(chosen)


def _extract_pages_plain_text(file_path, page_numbers):
    """Extract bounded plain text from authorized PDF pages cleanly without exposing file paths."""
    doc = None
    snippets = []
    total_chars = 0
    extracted_pages = []

    try:
        doc = fitz.open(file_path)
        if doc.needs_pass or int(doc.page_count or 0) < 1:
            return [], False
        budget = MAX_STUDY_CONTEXT_CHARS
        for pno in page_numbers:
            if not (1 <= pno <= doc.page_count) or budget <= 0:
                continue
            raw_txt = doc.load_page(pno - 1).get_text("text") or ""
            normalized = " ".join(raw_txt.split())
            if not normalized:
                continue
            total_chars += len(normalized)
            slice_len = min(len(normalized), min(1550, budget))
            excerpt = normalized[:slice_len]
            if slice_len < len(normalized):
                excerpt = excerpt.rstrip() + "..."
            snippets.append(f"[Page {pno}] {excerpt}")
            extracted_pages.append(pno)
            budget -= len(excerpt)
    except Exception:
        return [], False
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass

    return snippets, total_chars > 0


def build_study_assistant_context(user_id, user_role, prompt, ebook_id=None, page_number=None, **_kwargs):
    """Build grounded Module B E-Book study context strictly enforcing published access rules."""
    book, file_path, total_pages, err_notice = _resolve_target_ebook(
        user_id=user_id,
        prompt=prompt,
        explicit_ebook_id=ebook_id,
    )
    if book is None or not file_path:
        return {
            "context_text": err_notice,
            "citations": [],
        }

    candidate_pages = _select_candidate_pages(
        ebook_id=book["ebook_id"],
        total_pages=total_pages,
        prompt=prompt,
        explicit_page=page_number,
        user_id=user_id,
    )
    excerpts, has_text = _extract_pages_plain_text(file_path, candidate_pages)
    intent = _detect_study_intent(prompt)

    access_label = "Downloadable" if int(book.get("download_allowed") or 0) == 1 else "Read-Only (Downloads Disabled)"
    header = (
        f"Study E-Book: {book['title']} by {book['author']} "
        f"(Category: {book['category']}, ID: {book['ebook_id']}, {total_pages} pages, {access_label})\n"
        f"Requested Study Task: {intent}"
    )

    if not has_text or not excerpts:
        return {
            "context_text": (
                f"{header}\n\n"
                "Extraction Notice: No extractable text could be read from the inspected pages "
                f"({candidate_pages}). This PDF may be scanned or image-only, so I cannot claim to have read its content."
            ),
            "citations": [{
                "type": "ebook",
                "id": book["ebook_id"],
                "title": book["title"],
                "pages": candidate_pages,
                "text_extracted": False,
            }],
        }

    sampled_str = ", ".join(str(p) for p in candidate_pages)
    context_text = (
        f"{header}\n"
        f"Retrieved Content Excerpts from Page(s) [{sampled_str}] "
        "(answer only from these retrieved excerpts and admit if other chapters are unseen):\n\n"
        + "\n\n".join(excerpts)
    )
    return {
        "context_text": context_text,
        "citations": [{
            "type": "ebook_study",
            "id": book["ebook_id"],
            "title": book["title"],
            "pages": candidate_pages,
            "text_extracted": True,
        }],
    }
