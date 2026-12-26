"""Module A: AI Librarian — Natural-language catalogue search, availability, rules, and recommendations."""

import re
import sqlite3

from modules.database_management import (
    connect_db,
    get_library_settings,
)
from modules.ebook_management import get_approved_ebooks
from modules.recommendation_engine import generate_member_recommendations


_NL_STOPWORDS = {
    "a", "an", "and", "any", "are", "about", "book", "books", "borrow", "can",
    "could", "currently", "do", "does", "explain", "find", "for", "from", "get",
    "give", "good", "guide", "have", "help", "how", "i", "if", "in", "into",
    "is", "it", "learn", "learning", "library", "like", "list", "looking", "me",
    "more", "my", "need", "next", "now", "of", "on", "one", "ones", "or",
    "please", "policy", "policies", "read", "reading", "recently", "recommend",
    "recommendation", "recommendations", "related", "rule", "rules", "search",
    "should", "show", "similar", "some", "start", "started", "suggest",
    "suggestions", "tell", "that", "the", "there", "these", "this", "to",
    "topic", "topics", "want", "what", "where", "which", "with", "would", "you",
    "beginner", "beginners", "introductory", "available", "availability", "stock",
    "copies", "copy", "status", "check", "reserve", "ebook", "ebooks", "digital",
}

_POLICY_KEYWORDS = (
    "rule", "rules", "policy", "policies", "fine", "fines", "overdue", "limit",
    "limits", "renew", "renewal", "duration", "days", "borrow", "borrowing",
    "eligible", "eligibility", "reserve", "reservation", "expiry",
)

_RECOMMEND_KEYWORDS = (
    "recommend", "recommendation", "suggest", "similar", "interest", "interests",
    "next", "where should i start", "learning goal", "goal", "popular", "beginner",
)

_AVAIL_KEYWORDS = (
    "available", "availability", "in stock", "copies", "copy", "can i borrow",
    "checked out", "status",
)


def extract_search_terms(prompt):
    """Extract ordered meaningful search terms from natural-language queries."""
    if not isinstance(prompt, str):
        return [], ""
    quoted = re.findall(r'"([^"]{2,80})"|\'([^\']{2,80})\'', prompt)
    phrases = [q[0] or q[1] for q in quoted if (q[0] or q[1]).strip()]

    raw_tokens = re.findall(r"[a-zA-Z0-9\+\#\-]{2,}", prompt.lower())
    terms = []
    seen = set()
    for tok in raw_tokens:
        clean = tok.strip("-")
        if len(clean) < 2 or clean in _NL_STOPWORDS or clean in seen:
            continue
        seen.add(clean)
        terms.append(clean)

    # Preserve bigram topic hints like "machine learning", "data structures"
    lowered = " ".join(prompt.lower().split())
    for multi in (
        "machine learning",
        "data structures",
        "clean architecture",
        "statistical learning",
        "deep learning",
        "artificial intelligence",
        "software engineering",
        "operating systems",
        "computer networks",
        "database systems",
        "data science",
        "habit formation",
    ):
        if multi in lowered and multi not in phrases:
            phrases.append(multi)

    return terms[:8], (phrases[0] if phrases else " ".join(terms[:3]))


def _score_book_match(row_dict, terms, phrase, title_key="title"):
    title = (row_dict.get(title_key) or "").lower()
    author = (row_dict.get("author") or "").lower()
    category = (row_dict.get("category") or "").lower()
    extra = " ".join(
        str(row_dict.get(k) or "")
        for k in ("subjects", "tags", "genre", "description", "isbn", "book_id", "ebook_id")
    ).lower()

    score = 0.0
    if phrase and len(phrase) >= 3:
        p = phrase.lower()
        if p in title:
            score += 8.0
        elif p in extra or p in category:
            score += 5.0

    for t in terms:
        if t in title:
            score += 3.5
        if t in author:
            score += 2.5
        if t in category:
            score += 2.0
        if t in extra:
            score += 1.2
    return score


def search_catalogue_grounded(prompt, only_available=False, limit=6):
    """Search physical books and approved+published digital E-Books cleanly without inventing records."""
    terms, phrase = extract_search_terms(prompt)
    physical_matches = []
    ebook_matches = []

    if terms or phrase:
        connection = connect_db()
        try:
            rows = connection.execute("""
                SELECT book_id, title, author, category, isbn, publisher,
                       total_copies, available_copies, shelf_location,
                       COALESCE(subjects, '') AS subjects,
                       COALESCE(tags, '') AS tags,
                       COALESCE(description, '') AS description,
                       COALESCE(language, 'English') AS language
                FROM books
                ORDER BY title ASC
            """).fetchall()
            for r in rows:
                d = dict(r)
                if only_available and int(d.get("available_copies") or 0) <= 0:
                    continue
                sc = _score_book_match(d, terms, phrase)
                if sc > 0:
                    d["_score"] = sc
                    physical_matches.append(d)
        finally:
            connection.close()

        physical_matches.sort(
            key=lambda x: (-x["_score"], -(1 if int(x["available_copies"] or 0) > 0 else 0), x["title"].lower())
        )

        # Approved and published E-Books only (respecting E-Book visibility gates)
        try:
            approved_ebooks = get_approved_ebooks()
        except sqlite3.Error:
            approved_ebooks = []
        for eb in approved_ebooks:
            d = dict(eb)
            sc = _score_book_match(d, terms, phrase)
            if sc > 0:
                d["_score"] = sc
                ebook_matches.append(d)
        ebook_matches.sort(key=lambda x: (-x["_score"], str(x.get("title", "")).lower()))

    return {
        "terms": terms,
        "phrase": phrase,
        "physical": physical_matches[:limit],
        "ebooks": ebook_matches[:limit],
    }


def get_policy_and_member_eligibility(user_id, user_role):
    """Return real library borrowing rules and, for Members, strictly their own eligibility summary."""
    settings = get_library_settings()
    policy = {
        "library_name": settings.get("library_name", "Smart Library"),
        "loan_period_days": int(settings.get("loan_period", 14) or 14),
        "fine_per_day": settings.get("fine_per_day", "5"),
        "student_limit": int(settings.get("student_limit", 3) or 3),
        "teacher_limit": int(settings.get("teacher_limit", 5) or 5),
        "public_limit": int(settings.get("public_limit", 2) or 2),
        "reservation_expiry_days": int(settings.get("reservation_expiry_days", 3) or 3),
    }

    member_status = None
    if user_role == "Member" and user_id:
        connection = connect_db()
        try:
            member = connection.execute(
                """
                SELECT member_id, name, category, status, expiry_date
                FROM members
                WHERE UPPER(member_id) = UPPER(?)
                """,
                (user_id.strip(),),
            ).fetchone()
            if member is not None:
                cid = member["member_id"]
                active_loans = connection.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM transactions
                    WHERE member_id = ? AND status = 'Issued'
                    """,
                    (cid,),
                ).fetchone()["cnt"]
                unpaid_row = connection.execute(
                    """
                    SELECT COALESCE(SUM(t.fine_amount), 0) - COALESCE((
                        SELECT SUM(fp.amount_paid)
                        FROM fine_payments fp
                        JOIN transactions t2 ON t2.transaction_id = fp.transaction_id
                        WHERE t2.member_id = ?
                    ), 0) AS unpaid
                    FROM transactions t
                    WHERE t.member_id = ? AND COALESCE(t.fine_amount, 0) > 0
                    """,
                    (cid, cid),
                ).fetchone()
                unpaid_fines = max(round(float(unpaid_row["unpaid"] or 0.0), 2), 0.0)
                cat_lower = (member["category"] or "").strip().lower()
                if "teacher" in cat_lower or "faculty" in cat_lower:
                    max_limit = policy["teacher_limit"]
                elif "public" in cat_lower:
                    max_limit = policy["public_limit"]
                else:
                    max_limit = policy["student_limit"]

                eligible = (
                    (member["status"] or "") == "Active"
                    and int(active_loans) < max_limit
                    and unpaid_fines <= 0
                )
                member_status = {
                    "member_id": cid,
                    "category": member["category"],
                    "status": member["status"],
                    "expiry_date": member["expiry_date"],
                    "active_loans": int(active_loans),
                    "borrow_limit": max_limit,
                    "unpaid_fines": unpaid_fines,
                    "eligible": eligible,
                }
        finally:
            connection.close()

    return policy, member_status


def build_librarian_context(user_id, user_role, prompt, **_kwargs):
    """Build factual Module A grounding context & structured citations from live DB records."""
    lowered = (prompt or "").lower()
    wants_policy = any(re.search(rf"\b{re.escape(k)}\b", lowered) for k in _POLICY_KEYWORDS)
    wants_recs = any(k in lowered for k in _RECOMMEND_KEYWORDS)
    wants_avail_only = "available" in lowered and "unavailable" not in lowered and "not available" not in lowered
    wants_avail_info = any(k in lowered for k in _AVAIL_KEYWORDS)

    search_res = search_catalogue_grounded(prompt, only_available=False, limit=5)
    physical = search_res["physical"]
    ebooks = search_res["ebooks"]

    sections = []
    citations = []

    if physical:
        lines = ["Physical Library Catalogue Matches (real copy counts):"]
        for b in physical:
            avail = int(b["available_copies"] or 0)
            total = int(b["total_copies"] or 0)
            status_txt = (
                f"Available now ({avail} of {total} copies)"
                if avail > 0 else
                f"Currently unavailable (0 of {total} copies; may be reserved)"
            )
            shelf = f", Shelf: {b['shelf_location']}" if b.get("shelf_location") else ""
            lines.append(
                f"- [{b['book_id']}] {b['title']} by {b['author']} "
                f"(Category: {b.get('category') or 'General'}{shelf}) — {status_txt}"
            )
            citations.append({
                "type": "book",
                "id": b["book_id"],
                "title": b["title"],
                "available_copies": avail,
            })
        sections.append("\n".join(lines))

    if ebooks:
        eb_lines = ["Approved Digital E-Book Matches (online readable):"]
        for eb in ebooks:
            dl_txt = "Downloadable PDF" if int(eb.get("download_allowed") or 0) == 1 else "Read-Only in E-Book Reader"
            eb_lines.append(
                f"- [{eb['ebook_id']}] {eb['title']} by {eb['author']} "
                f"(Category: {eb.get('category') or 'General'}, {eb.get('page_count') or 0} pages, {dl_txt})"
            )
            citations.append({
                "type": "ebook",
                "id": eb["ebook_id"],
                "title": eb["title"],
            })
        sections.append("\n".join(eb_lines))

    # Include personalized recommendations when requested OR when keyword search found no exact title
    if user_role == "Member" and (wants_recs or (not physical and not ebooks and not wants_policy)):
        connection = connect_db()
        try:
            rec_data = generate_member_recommendations(connection, user_id)
        finally:
            connection.close()
        cards = rec_data.get("recommendations") or []
        if cards:
            rec_lines = ["Personalized Recommendations Based on Actual Library Collection & Your History:"]
            for c in cards[:5]:
                avail_txt = (
                    f"Available ({c['available_copies']}/{c['total_copies']} copies)"
                    if int(c.get("available_copies") or 0) > 0 else
                    "Checked out (Reservable)"
                )
                rec_reason = c.get("recommendation_reason") or c.get("reason") or "Matches your library profile."
                rec_lines.append(
                    f"- [{c['book_id']}] {c['title']} by {c['author']} ({c['category']}) — {avail_txt}. Reason: {rec_reason}"
                )
                citations.append({"type": "recommendation", "id": c["book_id"], "title": c["title"]})
            sections.append("\n".join(rec_lines))

    if wants_policy or wants_avail_info:
        policy, m_status = get_policy_and_member_eligibility(user_id, user_role)
        p_lines = [
            f"Library Rules ({policy['library_name']}):",
            f"- Standard Loan Period: {policy['loan_period_days']} days",
            f"- Overdue Fine Rate: ₹{policy['fine_per_day']} per overdue day",
            f"- Borrowing Limits: Student {policy['student_limit']} books, Teacher {policy['teacher_limit']} books, Public {policy['public_limit']} books",
            f"- Reservation Hold Window: {policy['reservation_expiry_days']} days once Ready",
        ]
        if m_status is not None:
            p_lines.append(
                f"Your Borrowing Status ({m_status['member_id']} — {m_status['category']}): "
                f"Account {m_status['status']}, Active Loans {m_status['active_loans']}/{m_status['borrow_limit']}, "
                f"Unpaid Fines ₹{m_status['unpaid_fines']:.2f}, "
                f"{'Eligible to borrow available physical books.' if m_status['eligible'] else 'Currently blocked from new physical borrowing until limit/fines/status are resolved.'}"
            )
        sections.append("\n".join(p_lines))

    if not sections:
        if wants_avail_only:
            msg = "No currently available catalogue copies matched those keywords in the library database."
        else:
            msg = (
                "No physical books or approved E-Books matched your exact query keywords in the library catalogue. "
                "Try broadening your topic (e.g., Python, Algorithms, Machine Learning, Architecture, Typography, Habits)."
            )
        sections.append(msg)

    return {
        "context_text": "\n\n".join(sections),
        "citations": citations,
    }
