"""Module C: AI Reading Companion — Personalized progress synthesis, next-read advice, and reading plans."""

import math
import sqlite3

from modules.ai_assistant.ai_study_assistant import build_study_assistant_context
from modules.database_management import connect_db
from modules.ebook_management import (
    get_approved_ebooks,
    get_user_completed_ebooks,
    get_user_ebook_bookshelf,
    get_user_ebook_bookmarks,
    get_user_ebook_statistics,
    get_user_ebooks_in_progress,
)
from modules.recommendation_engine import generate_member_recommendations


def _safe_physical_reading_summary(user_id, user_role):
    """Fetch strictly user-scoped physical borrowing counts and top personalized recommendations."""
    if user_role != "Member" or not user_id:
        return {"active_loans": [], "returned_count": 0, "recommendations": []}

    connection = connect_db()
    try:
        member = connection.execute(
            "SELECT member_id FROM members WHERE UPPER(member_id) = UPPER(?)",
            (user_id.strip(),),
        ).fetchone()
        if member is None:
            return {"active_loans": [], "returned_count": 0, "recommendations": []}

        cid = member["member_id"]
        tx_rows = connection.execute(
            """
            SELECT t.book_id, b.title, b.author, t.issue_date, t.due_date, t.status
            FROM transactions t
            LEFT JOIN books b ON b.book_id = t.book_id
            WHERE t.member_id = ?
            ORDER BY t.transaction_id DESC
            """,
            (cid,),
        ).fetchall()

        active_loans = [dict(r) for r in tx_rows if (r["status"] or "") == "Issued"]
        returned_count = sum(1 for r in tx_rows if (r["status"] or "") == "Returned")

        rec_data = generate_member_recommendations(connection, cid)
        recs = list(rec_data.get("recommendations") or [])[:5]
        return {
            "active_loans": active_loans,
            "returned_count": returned_count,
            "recommendations": recs,
        }
    except sqlite3.Error:
        return {"active_loans": [], "returned_count": 0, "recommendations": []}
    finally:
        connection.close()


def _safe_ebook_companion_data(user_id):
    """Fetch strictly user-scoped E-Book progress, bookshelf, completed reads, and bookmarks."""
    try:
        stats = get_user_ebook_statistics(user_id)
        in_progress = get_user_ebooks_in_progress(user_id, limit=5)
        completed = get_user_completed_ebooks(user_id, limit=5)
        shelf = get_user_ebook_bookshelf(user_id, limit=8)
        bookmarks = get_user_ebook_bookmarks(user_id, limit=5)
        approved = get_approved_ebooks()
    except sqlite3.Error:
        return {
            "stats": {
                "saved_books": 0,
                "started_books": 0,
                "in_progress_books": 0,
                "completed_books": 0,
                "total_sessions": 0,
                "avg_completion": 0.0,
                "total_bookmarks": 0,
                "last_activity": None,
            },
            "in_progress": [],
            "completed": [],
            "shelf": [],
            "bookmarks": [],
            "approved": [],
        }
    return {
        "stats": stats,
        "in_progress": in_progress,
        "completed": completed,
        "shelf": shelf,
        "bookmarks": bookmarks,
        "approved": approved,
    }


def _build_seven_day_plan(in_progress, shelf):
    """Create a realistic page-paced 7-day reading schedule grounded in actual remaining pages."""
    target = in_progress[0] if in_progress else (shelf[0] if shelf else None)
    if not target:
        return (
            "Suggested 7-Day Consistency Starter Plan: Pick one available catalogue book or open an E-Book, "
            "and dedicate a calm 15-minute daily reading window at the same cue time."
        )

    total_pages = max(int(target.get("page_count") or 0), 1)
    current_page = min(max(int(target.get("current_page") or 1), 1), total_pages)
    remaining = max(total_pages - current_page, 0)
    if remaining == 0:
        return (
            f"You have reached the end of '{target['title']}' ({total_pages} pages). "
            "Choose a next read from your saved Bookshelf or recommendations below to start a new 7-day goal."
        )

    daily_pages = max(1, math.ceil(remaining / 5))
    return (
        f"Realistic 7-Day Pacing Plan for '{target['title']}': "
        f"You are on Page {current_page} of {total_pages} ({remaining} pages left). "
        f"Aim for ~{daily_pages} page(s)/day across 5 focused sessions, leaving 2 buffer days to review your bookmarks."
    )


def build_reading_companion_context(user_id, user_role, prompt, ebook_id=None, page_number=None, **_kwargs):
    """Build personalized Module C grounding strictly scoped to the authenticated user."""
    lowered = (prompt or "").lower()
    phys = _safe_physical_reading_summary(user_id, user_role)
    eb = _safe_ebook_companion_data(user_id)
    stats = eb["stats"]

    sections = []
    citations = []

    # 1. Real Personal Reading Summary (zero invented activity)
    summary_lines = [
        f"Your Actual Library Reading Activity ({user_id}):",
        f"- Physical Books Returned: {phys['returned_count']} | Currently Checked Out: {len(phys['active_loans'])}",
        f"- Digital E-Books Completed: {stats['completed_books']} | Actively Reading: {stats['in_progress_books']} | Saved on Bookshelf: {stats['saved_books']}",
        f"- Digital Reading Sessions: {stats['total_sessions']} | Average Progress: {stats['avg_completion']:.1f}% | Bookmarks Saved: {stats['total_bookmarks']}",
    ]
    if stats.get("last_activity"):
        summary_lines.append(f"- Last Digital Reading Activity: {stats['last_activity']}")
    sections.append("\n".join(summary_lines))

    # 2. Active Physical Loans + In-Progress E-Books
    if phys["active_loans"]:
        loan_lines = ["Your Currently Checked-Out Physical Books:"]
        for item in phys["active_loans"][:5]:
            loan_lines.append(f"- [{item['book_id']}] {item['title']} (Due: {item['due_date']})")
            citations.append({"type": "loan", "id": item["book_id"], "title": item["title"]})
        sections.append("\n".join(loan_lines))

    if eb["in_progress"]:
        prog_lines = ["E-Books Currently In Progress:"]
        for row in eb["in_progress"]:
            pct = float(row.get("completion_percentage") or 0.0)
            prog_lines.append(
                f"- [{row['ebook_id']}] {row['title']} — Page {row['current_page']} of {row['page_count']} ({pct:.1f}%)"
            )
            citations.append({"type": "ebook_progress", "id": row["ebook_id"], "title": row["title"]})
        sections.append("\n".join(prog_lines))

    if eb["bookmarks"]:
        bm_lines = ["Your Recent Bookmarks:"]
        for bm in eb["bookmarks"][:4]:
            label = bm.get("label") or "Bookmark"
            note = f" — {bm['note']}" if bm.get("note") else ""
            bm_lines.append(f"- {bm.get('title', bm['ebook_id'])} (Page {bm['page_number']}): {label}{note}")
        sections.append("\n".join(bm_lines))

    # 3. Realistic Reading Plan / Goal Coaching
    if any(k in lowered for k in ("plan", "goal", "consistent", "consistency", "schedule", "pace", "habit")):
        sections.append(_build_seven_day_plan(eb["in_progress"], eb["shelf"]))

    # 4. Comprehension / Reflection Questions anchored to current E-Book content
    if any(k in lowered for k in ("question", "comprehension", "reflect", "reflection", "chapter", "quiz")):
        target_eid = ebook_id or (eb["in_progress"][0]["ebook_id"] if eb["in_progress"] else None)
        if target_eid:
            study_ctx = build_study_assistant_context(
                user_id=user_id,
                user_role=user_role,
                prompt=prompt,
                ebook_id=target_eid,
                page_number=page_number,
            )
            if study_ctx.get("context_text"):
                sections.append(study_ctx["context_text"])
                citations.extend(study_ctx.get("citations") or [])

    # 5. Next-Book Recommendations (saved unread E-Books + real recommender cards)
    started_ebook_ids = {r["ebook_id"] for r in eb["in_progress"]} | {r["ebook_id"] for r in eb["completed"]}
    next_shelf = [s for s in eb["shelf"] if s.get("is_available", True) and s["ebook_id"] not in started_ebook_ids]
    unread_approved = [a for a in eb["approved"] if a["ebook_id"] not in started_ebook_ids]

    next_lines = []
    for s in next_shelf[:3]:
        next_lines.append(f"- [Saved E-Book {s['ebook_id']}] {s['title']} by {s['author']} ({s['category']}) — Already saved on your Bookshelf.")
        citations.append({"type": "bookshelf", "id": s["ebook_id"], "title": s["title"]})
    for c in phys["recommendations"][:4]:
        reason = c.get("recommendation_reason") or "Matches your library activity."
        avail_txt = f"Available ({c['available_copies']}/{c['total_copies']} copies)" if int(c.get("available_copies") or 0) > 0 else "Checked out (Reservable)"
        next_lines.append(f"- [Book {c['book_id']}] {c['title']} by {c['author']} ({c['category']}) — {avail_txt}. Reason: {reason}")
        citations.append({"type": "recommendation", "id": c["book_id"], "title": c["title"]})
    if not next_lines and unread_approved:
        for a in unread_approved[:3]:
            next_lines.append(f"- [E-Book {a['ebook_id']}] {a['title']} by {a['author']} ({a['category']}) — Ready in E-Book Library.")
            citations.append({"type": "ebook", "id": a["ebook_id"], "title": a["title"]})

    if next_lines:
        sections.append("Suggested Next Reads From Real Library Holdings:\n" + "\n".join(next_lines))

    return {
        "context_text": "\n\n".join(sections),
        "citations": citations,
    }
