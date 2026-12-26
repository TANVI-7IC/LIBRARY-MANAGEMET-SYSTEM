"""Module D: AI Admin Assistant — Read-only parameterized library analytics and operations summaries."""

import re
import sqlite3
from datetime import datetime

from modules.ai_assistant.ai_librarian import extract_search_terms
from modules.ai_assistant.ai_security import ADMIN_ROLES
from modules.database_management import (
    connect_db,
    get_all_reservations,
    get_category_statistics,
    get_library_statistics,
    get_monthly_borrowing_summary,
    get_most_borrowed_books,
    get_overdue_transactions,
    get_transactions_with_pending_fines,
)


def _get_fine_payment_totals():
    """Return total collected fine payments cleanly using parameterized read-only SQL."""
    connection = connect_db()
    try:
        row = connection.execute(
            "SELECT COUNT(*) AS payment_count, COALESCE(SUM(amount_paid), 0) AS collected_total FROM fine_payments"
        ).fetchone()
        return {
            "payment_count": int(row["payment_count"] or 0),
            "collected_total": round(float(row["collected_total"] or 0.0), 2),
        }
    except sqlite3.Error:
        return {"payment_count": 0, "collected_total": 0.0}
    finally:
        connection.close()


def _get_popular_categories_by_borrows(limit=6):
    """Aggregate real borrow counts across physical book categories."""
    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT
                COALESCE(NULLIF(TRIM(b.category), ''), 'Uncategorized') AS category,
                COUNT(t.transaction_id) AS borrow_count
            FROM transactions t
            JOIN books b ON b.book_id = t.book_id
            GROUP BY COALESCE(NULLIF(TRIM(b.category), ''), 'Uncategorized')
            ORDER BY borrow_count DESC, category ASC
            LIMIT ?
            """,
            (max(int(limit), 1),),
        ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error:
        return []
    finally:
        connection.close()


def _lookup_admin_records(prompt, limit=5):
    """Locate matching member or book records cleanly using parameterized LIKE queries (never returning credentials)."""
    terms, phrase = extract_search_terms(prompt)
    candidates = [t for t in ([phrase] + terms) if t and len(t) >= 2]
    # Also capture explicit member/book IDs like M101, BK001, EB...
    explicit_ids = re.findall(r"\b[A-Za-z]{1,4}\d{2,6}\b", prompt or "")
    for eid in explicit_ids:
        if eid not in candidates:
            candidates.insert(0, eid)

    members = []
    books = []
    if not candidates:
        return members, books

    connection = connect_db()
    try:
        seen_m = set()
        seen_b = set()
        for q in candidates[:4]:
            like_q = f"%{q}%"
            m_rows = connection.execute(
                """
                SELECT member_id, name, category, status, expiry_date
                FROM members
                WHERE UPPER(member_id) LIKE UPPER(?) OR LOWER(name) LIKE LOWER(?)
                ORDER BY member_id ASC
                LIMIT ?
                """,
                (like_q, like_q, limit),
            ).fetchall()
            for r in m_rows:
                if r["member_id"] not in seen_m:
                    seen_m.add(r["member_id"])
                    members.append(dict(r))

            b_rows = connection.execute(
                """
                SELECT book_id, title, author, category, available_copies, total_copies
                FROM books
                WHERE UPPER(book_id) LIKE UPPER(?)
                   OR LOWER(title) LIKE LOWER(?)
                   OR LOWER(author) LIKE LOWER(?)
                ORDER BY title ASC
                LIMIT ?
                """,
                (like_q, like_q, like_q, limit),
            ).fetchall()
            for r in b_rows:
                if r["book_id"] not in seen_b:
                    seen_b.add(r["book_id"])
                    books.append(dict(r))
    except sqlite3.Error:
        pass
    finally:
        connection.close()

    return members[:limit], books[:limit]


def build_admin_assistant_context(user_id, user_role, prompt, **_kwargs):
    """Build strictly role-gated Module D operational summary and analytics context."""
    if user_role not in ADMIN_ROLES:
        return {
            "context_text": "Unauthorized: Admin or Staff role is required to access library operations analytics.",
            "citations": [],
        }

    lowered = (prompt or "").lower()
    stats = dict(get_library_statistics() or {})
    overdue = [dict(r) for r in (get_overdue_transactions() or [])]
    reservations = [dict(r) for r in (get_all_reservations() or [])]
    pending_res = [r for r in reservations if (r.get("status") or "") in ("Waiting", "Ready")]
    pending_fines = get_transactions_with_pending_fines() or []
    pay_totals = _get_fine_payment_totals()
    cat_stats = [dict(r) for r in (get_category_statistics() or [])]
    popular_cats = _get_popular_categories_by_borrows(limit=5)
    top_books = [dict(r) for r in (get_most_borrowed_books() or [])]
    monthly = get_monthly_borrowing_summary() or []

    total_outstanding = round(sum(float(f.get("pending_amount") or 0.0) for f in pending_fines), 2)
    waiting_cnt = sum(1 for r in pending_res if r.get("status") == "Waiting")
    ready_cnt = sum(1 for r in pending_res if r.get("status") == "Ready")

    sections = []
    citations = [{"type": "admin_snapshot", "scope": "library_kpi"}]

    # Always include exact live operations KPIs
    sections.append(
        "\n".join([
            "Library Operations Snapshot (Live Database Figures):",
            f"- Catalogue Titles: {int(stats.get('total_books') or 0)} | Total Physical Copies: {int(stats.get('total_copies') or 0)} (Available: {int(stats.get('available_copies') or 0)}, Checked Out: {int(stats.get('issued_copies') or 0)})",
            f"- Members: {int(stats.get('total_members') or 0)} total ({int(stats.get('active_members') or 0)} Active)",
            f"- Circulation: {int(stats.get('currently_issued') or 0)} currently issued | {int(stats.get('overdue_books') or 0)} overdue",
            f"- Pending Reservations: {len(pending_res)} ({waiting_cnt} Waiting, {ready_cnt} Ready)",
            f"- Fines: Total Recorded ₹{float(stats.get('total_fines') or 0.0):.2f} | Collected ₹{pay_totals['collected_total']:.2f} ({pay_totals['payment_count']} payment(s)) | Outstanding ₹{total_outstanding:.2f} across {len(pending_fines)} transaction(s)",
        ])
    )

    is_broad_report = any(k in lowered for k in ("report", "summarize", "summary", "activity", "overview", "month", "trend"))
    wants_overdue = is_broad_report or any(k in lowered for k in ("overdue", "late", "due"))
    wants_fines = is_broad_report or any(k in lowered for k in ("fine", "fines", "payment", "unpaid", "pending"))
    wants_res = is_broad_report or any(k in lowered for k in ("reservation", "reservations", "waiting", "ready"))
    wants_pop = is_broad_report or any(k in lowered for k in ("popular", "category", "categories", "most borrowed", "top"))
    wants_lookup = any(k in lowered for k in ("find", "locate", "lookup", "look up", "member", "who has", "search"))

    if wants_overdue:
        if overdue:
            lines = ["Overdue Books Details:"]
            for o in overdue[:8]:
                lines.append(
                    f"- [{o['book_id']}] {o['title']} — Member {o['member_id']} ({o['member_name']}), "
                    f"Due: {o['due_date']} ({o['overdue_days']} day(s) overdue)"
                )
            sections.append("\n".join(lines))
        else:
            sections.append("Overdue Books Details: No books are currently overdue.")

    if wants_fines:
        if pending_fines:
            lines = ["Members With Pending Unpaid Fines:"]
            for f in pending_fines[:8]:
                lines.append(
                    f"- Member {f['member_id']} ({f['member_name']}): '{f['title']}' — Pending Balance ₹{float(f['pending_amount']):.2f}"
                )
            sections.append("\n".join(lines))
        else:
            sections.append("Members With Pending Unpaid Fines: None — all recorded fines are settled.")

    if wants_res:
        if pending_res:
            lines = ["Active Pending Reservations:"]
            for r in pending_res[:8]:
                lines.append(
                    f"- Reservation #{r['reservation_id']} [{r['status']}]: '{r.get('title', r['book_id'])}' "
                    f"for Member {r['member_id']} ({r.get('member_name', '')}) on {r['reservation_date']}"
                )
            sections.append("\n".join(lines))
        else:
            sections.append("Active Pending Reservations: No waiting or ready reservations.")

    if wants_pop:
        pop_lines = []
        if popular_cats:
            pop_lines.append("Most Popular Categories by Borrowing Activity:")
            for c in popular_cats[:5]:
                pop_lines.append(f"- {c['category']}: {c['borrow_count']} issue(s)")
        elif cat_stats:
            pop_lines.append("Catalogue Categories by Title Count:")
            for c in cat_stats[:5]:
                pop_lines.append(f"- {c['category']}: {c['total_titles']} title(s)")
        if top_books:
            pop_lines.append("Most Borrowed Books:")
            for b in top_books[:5]:
                pop_lines.append(f"- [{b['book_id']}] {b['title']} by {b['author']}: {b['borrow_count']} issue(s)")
        if pop_lines:
            sections.append("\n".join(pop_lines))

    if is_broad_report:
        cur_month = datetime.now().strftime("%Y-%m")
        cur_cnt = next((int(m["borrow_count"]) for m in monthly if m.get("month") == cur_month), 0)
        recent_str = ", ".join(f"{m['month']}: {m['borrow_count']}" for m in monthly[-4:]) or "No circulation history yet"
        sections.append(
            f"Monthly Circulation Trends:\n- Current Month ({cur_month}): {cur_cnt} issue(s)\n- Recent Months: {recent_str}"
        )

    if wants_lookup:
        m_hits, b_hits = _lookup_admin_records(prompt, limit=5)
        if m_hits or b_hits:
            l_lines = ["Matching Library Records:"]
            for m in m_hits:
                l_lines.append(
                    f"- Member {m['member_id']}: {m['name']} ({m['category']}, Status: {m['status']}, Expires: {m['expiry_date']})"
                )
            for b in b_hits:
                l_lines.append(
                    f"- Book [{b['book_id']}]: {b['title']} by {b['author']} ({b['category']}, {b['available_copies']}/{b['total_copies']} available)"
                )
            sections.append("\n".join(l_lines))

    return {
        "context_text": "\n\n".join(sections),
        "citations": citations,
    }
