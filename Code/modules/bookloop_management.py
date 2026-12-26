"""BookLoop second-hand marketplace, exchange, trust, and impact module."""

from datetime import datetime
import sqlite3
import uuid

from modules.book_covers import delete_local_cover_file, save_uploaded_cover
from modules.database_management import (
    connect_db,
    validate_non_negative_number,
    validate_required_text,
)


BOOKLOOP_CONDITIONS = ("New", "Like New", "Very Good", "Good", "Acceptable")
BOOKLOOP_LISTING_TYPES = ("Sale", "Exchange", "Both")
BOOKLOOP_LISTING_STATUSES = (
    "Active",
    "Paused",
    "Reserved",
    "Completed",
    "Withdrawn",
    "Suspended",
    "Removed",
)
BOOKLOOP_TRANSACTION_STATUSES = (
    "Pending",
    "Accepted",
    "Rejected",
    "Awaiting Buyer Confirmation",
    "Awaiting Seller Confirmation",
    "Completed",
    "Cancelled",
)
BOOKLOOP_CATEGORIES = (
    "Fiction & Literature",
    "Science & Technology",
    "Computer Science & Programming",
    "Self-Help & Productivity",
    "Business & Finance",
    "Academic & Textbooks",
    "History & Biography",
    "Mathematics & Engineering",
    "Arts & Design",
    "Other",
)

BOOKLOOP_REPORT_REASONS = (
    "Misleading condition or description",
    "Suspected counterfeit or prohibited item",
    "Unresponsive after acceptance",
    "Duplicate or spam listing",
    "Inappropriate content",
    "Other",
)

# Public listing columns safe to expose across members (never includes email)
_PUBLIC_LISTING_COLUMNS = """
    l.listing_id,
    l.owner_member_id,
    m.name AS owner_name,
    m.category AS owner_category,
    m.status AS owner_membership_status,
    l.title,
    l.author,
    l.isbn,
    l.category,
    l.condition,
    l.listing_type,
    l.price,
    l.description,
    l.cover_image,
    l.status,
    l.created_at,
    l.updated_at,
    (SELECT COUNT(*) FROM bookloop_transactions ot
     WHERE (ot.seller_owner_id = l.owner_member_id OR ot.buyer_requester_id = l.owner_member_id)
       AND ot.status = 'Completed') AS owner_completed_tx,
    (SELECT COUNT(*) FROM bookloop_requests pr
     WHERE pr.listing_id = l.listing_id AND pr.status = 'Pending') AS pending_requests_count,
    (SELECT COUNT(*) FROM bookloop_requests tr
     WHERE tr.listing_id = l.listing_id) AS total_requests_count
"""


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:10].upper()}"


def _normalize_optional_text(value, field_name, max_length):
    if value is None:
        return True, ""
    cleaned = str(value).strip()
    if not cleaned:
        return True, ""
    if len(cleaned) > max_length:
        return False, f"{field_name} cannot exceed {max_length} characters."
    return True, cleaned


def _validate_isbn_optional(value):
    ok, cleaned = _normalize_optional_text(value, "ISBN", 20)
    if not ok or not cleaned:
        return ok, cleaned
    compact = cleaned.replace("-", "").replace(" ", "")
    if len(compact) not in (10, 13) or not compact[:-1].isdigit():
        return False, "ISBN must be a valid 10 or 13 digit ISBN."
    if len(compact) == 10 and not (compact[-1].isdigit() or compact[-1].upper() == "X"):
        return False, "ISBN-10 ending character must be a digit or X."
    if len(compact) == 13 and not compact.isdigit():
        return False, "ISBN-13 must contain only digits."
    return True, cleaned


def initialize_bookloop_database(existing_connection=None):
    """Create BookLoop tables and indexes without altering existing data."""
    owns_connection = existing_connection is None
    conn = existing_connection if existing_connection is not None else connect_db()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_listings (
                listing_id TEXT PRIMARY KEY,
                owner_member_id TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                isbn TEXT,
                category TEXT NOT NULL,
                condition TEXT NOT NULL CHECK(
                    condition IN ('New', 'Like New', 'Very Good', 'Good', 'Acceptable')
                ),
                listing_type TEXT NOT NULL CHECK(
                    listing_type IN ('Sale', 'Exchange', 'Both')
                ),
                price REAL NOT NULL DEFAULT 0 CHECK(price >= 0),
                description TEXT,
                cover_image TEXT,
                status TEXT NOT NULL DEFAULT 'Active' CHECK(
                    status IN ('Active', 'Paused', 'Reserved', 'Completed', 'Withdrawn', 'Suspended', 'Removed')
                ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(owner_member_id) REFERENCES members(member_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_wishlist (
                wishlist_id TEXT PRIMARY KEY,
                member_id TEXT NOT NULL,
                wanted_title TEXT NOT NULL,
                wanted_author TEXT,
                wanted_isbn TEXT,
                wanted_category TEXT,
                preferred_condition TEXT,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'Active' CHECK(
                    status IN ('Active', 'Fulfilled', 'Removed')
                ),
                created_at TEXT NOT NULL,
                FOREIGN KEY(member_id) REFERENCES members(member_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_requests (
                request_id TEXT PRIMARY KEY,
                listing_id TEXT NOT NULL,
                requester_member_id TEXT NOT NULL,
                owner_member_id TEXT NOT NULL,
                request_type TEXT NOT NULL CHECK(request_type IN ('Purchase', 'Exchange')),
                offered_listing_id TEXT,
                message TEXT,
                status TEXT NOT NULL DEFAULT 'Pending' CHECK(
                    status IN ('Pending', 'Accepted', 'Rejected', 'Withdrawn', 'Cancelled')
                ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(listing_id) REFERENCES bookloop_listings(listing_id) ON DELETE CASCADE,
                FOREIGN KEY(requester_member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(owner_member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(offered_listing_id) REFERENCES bookloop_listings(listing_id) ON DELETE SET NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_transactions (
                transaction_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL UNIQUE,
                listing_id TEXT NOT NULL,
                offered_listing_id TEXT,
                transaction_type TEXT NOT NULL CHECK(transaction_type IN ('Purchase', 'Exchange')),
                seller_owner_id TEXT NOT NULL,
                buyer_requester_id TEXT NOT NULL,
                agreed_price REAL NOT NULL DEFAULT 0 CHECK(agreed_price >= 0),
                status TEXT NOT NULL DEFAULT 'Accepted' CHECK(
                    status IN (
                        'Pending',
                        'Accepted',
                        'Rejected',
                        'Awaiting Buyer Confirmation',
                        'Awaiting Seller Confirmation',
                        'Completed',
                        'Cancelled'
                    )
                ),
                cancelled_by TEXT,
                cancellation_reason TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY(request_id) REFERENCES bookloop_requests(request_id) ON DELETE CASCADE,
                FOREIGN KEY(listing_id) REFERENCES bookloop_listings(listing_id) ON DELETE CASCADE,
                FOREIGN KEY(offered_listing_id) REFERENCES bookloop_listings(listing_id) ON DELETE SET NULL,
                FOREIGN KEY(seller_owner_id) REFERENCES members(member_id) ON DELETE RESTRICT,
                FOREIGN KEY(buyer_requester_id) REFERENCES members(member_id) ON DELETE RESTRICT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_transaction_confirmations (
                confirmation_id TEXT PRIMARY KEY,
                transaction_id TEXT NOT NULL,
                member_id TEXT NOT NULL,
                party_role TEXT NOT NULL CHECK(party_role IN ('Seller', 'Buyer')),
                notes TEXT,
                confirmed_at TEXT NOT NULL,
                UNIQUE(transaction_id, member_id),
                FOREIGN KEY(transaction_id) REFERENCES bookloop_transactions(transaction_id) ON DELETE CASCADE,
                FOREIGN KEY(member_id) REFERENCES members(member_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_reviews (
                review_id TEXT PRIMARY KEY,
                transaction_id TEXT NOT NULL,
                reviewer_member_id TEXT NOT NULL,
                reviewed_member_id TEXT NOT NULL,
                rating INTEGER CHECK(rating BETWEEN 1 AND 5),
                comment TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(transaction_id, reviewer_member_id),
                FOREIGN KEY(transaction_id) REFERENCES bookloop_transactions(transaction_id) ON DELETE CASCADE,
                FOREIGN KEY(reviewer_member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(reviewed_member_id) REFERENCES members(member_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_reports (
                report_id TEXT PRIMARY KEY,
                listing_id TEXT,
                reported_member_id TEXT NOT NULL,
                reporter_member_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                details TEXT,
                status TEXT NOT NULL DEFAULT 'Open' CHECK(
                    status IN ('Open', 'Reviewed', 'Upheld', 'Dismissed')
                ),
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                reviewed_by TEXT,
                resolution_notes TEXT,
                FOREIGN KEY(listing_id) REFERENCES bookloop_listings(listing_id) ON DELETE SET NULL,
                FOREIGN KEY(reported_member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(reporter_member_id) REFERENCES members(member_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS bookloop_moderation_logs (
                mod_id TEXT PRIMARY KEY,
                admin_username TEXT NOT NULL,
                target_type TEXT NOT NULL CHECK(target_type IN ('listing', 'member', 'report')),
                target_id TEXT NOT NULL,
                action TEXT NOT NULL,
                reason TEXT,
                created_at TEXT NOT NULL
            )
        """)

        # Indexes & concurrency/duplication constraints
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_listings_owner_status "
            "ON bookloop_listings(owner_member_id, status)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_listings_status_type "
            "ON bookloop_listings(status, listing_type)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_listings_category "
            "ON bookloop_listings(category)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_wishlist_member "
            "ON bookloop_wishlist(member_id, status)"
        )
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_bl_unique_active_request "
            "ON bookloop_requests(listing_id, requester_member_id, request_type) "
            "WHERE status IN ('Pending', 'Accepted')"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_requests_owner "
            "ON bookloop_requests(owner_member_id, status)"
        )
        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_bl_active_tx_listing "
            "ON bookloop_transactions(listing_id) "
            "WHERE status IN ('Accepted', 'Awaiting Buyer Confirmation', 'Awaiting Seller Confirmation', 'Completed')"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_tx_participants "
            "ON bookloop_transactions(seller_owner_id, buyer_requester_id, status)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_bl_reports_status "
            "ON bookloop_reports(status, reported_member_id)"
        )

        if owns_connection:
            conn.commit()
        return True
    except sqlite3.Error as exc:
        if owns_connection:
            conn.rollback()
        print("BookLoop initialization error:", exc)
        return False
    finally:
        if owns_connection:
            conn.close()


def _verify_active_member(conn, member_id):
    row = conn.execute(
        "SELECT member_id, name, email, status FROM members WHERE member_id = ?",
        (member_id,),
    ).fetchone()
    if row is None:
        return False, "Member record not found."
    return True, row


def _validate_listing_fields(form_data):
    ok, title = validate_required_text(form_data.get("title"), "Book title", 160)
    if not ok:
        return False, title

    ok, author = validate_required_text(form_data.get("author"), "Author", 120)
    if not ok:
        return False, author

    ok, isbn = _validate_isbn_optional(form_data.get("isbn"))
    if not ok:
        return False, isbn

    ok, category = validate_required_text(form_data.get("category"), "Category", 80)
    if not ok:
        return False, category

    condition = str(form_data.get("condition") or "").strip()
    if condition not in BOOKLOOP_CONDITIONS:
        return False, "Please select a valid book condition."

    listing_type = str(form_data.get("listing_type") or "").strip()
    if listing_type not in BOOKLOOP_LISTING_TYPES:
        return False, "Please select a valid listing type (Sale, Exchange, or Both)."

    raw_price = form_data.get("price", "")
    if listing_type == "Exchange" and (raw_price is None or str(raw_price).strip() == ""):
        price = 0.0
    else:
        ok, price = validate_non_negative_number(raw_price, "Selling price")
        if not ok:
            return False, price
        if listing_type in ("Sale", "Both") and price < 0:
            return False, "Selling price cannot be negative."

    ok, description = _normalize_optional_text(
        form_data.get("description"), "Description", 1200
    )
    if not ok:
        return False, description

    return True, {
        "title": title,
        "author": author,
        "isbn": isbn,
        "category": category,
        "condition": condition,
        "listing_type": listing_type,
        "price": round(float(price), 2),
        "description": description,
    }


def create_bookloop_listing(owner_member_id, form_data, cover_file=None, initial_status="Active"):
    """Create a validated BookLoop listing with optional secure cover upload."""
    if initial_status not in ("Active", "Paused"):
        initial_status = "Active"
    ok, parsed = _validate_listing_fields(form_data)
    if not ok:
        return False, parsed

    listing_id = _new_id("BL")
    cover_rel_path = None
    if cover_file is not None and getattr(cover_file, "filename", ""):
        ok_img, img_result = save_uploaded_cover(cover_file, f"BL_{listing_id}")
        if not ok_img:
            return False, img_result
        cover_rel_path = img_result

    now = _now_iso()
    conn = connect_db()
    try:
        m_ok, member_or_msg = _verify_active_member(conn, owner_member_id)
        if not m_ok:
            if cover_rel_path:
                delete_local_cover_file(cover_rel_path)
            return False, member_or_msg

        with conn:
            conn.execute(
                """
                INSERT INTO bookloop_listings (
                    listing_id, owner_member_id, title, author, isbn, category,
                    condition, listing_type, price, description, cover_image,
                    status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    listing_id,
                    owner_member_id,
                    parsed["title"],
                    parsed["author"],
                    parsed["isbn"] or None,
                    parsed["category"],
                    parsed["condition"],
                    parsed["listing_type"],
                    parsed["price"],
                    parsed["description"] or None,
                    cover_rel_path,
                    initial_status,
                    now,
                    now,
                ),
            )
        msg = "Draft saved to My Listings." if initial_status == "Paused" else "BookLoop listing published."
        return True, {"listing_id": listing_id, "message": msg, "status": initial_status}
    except sqlite3.Error as exc:
        if cover_rel_path:
            delete_local_cover_file(cover_rel_path)
        return False, f"Failed to publish listing: {exc}"
    finally:
        conn.close()


def update_bookloop_listing(listing_id, owner_member_id, form_data, cover_file=None, remove_cover=False, new_status=None):
    """Edit an existing listing after strict ownership and state checks."""
    ok, parsed = _validate_listing_fields(form_data)
    if not ok:
        return False, parsed

    conn = connect_db()
    new_cover_path = None
    try:
        existing = conn.execute(
            "SELECT * FROM bookloop_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        if existing is None:
            return False, "Listing not found."
        if existing["owner_member_id"] != owner_member_id:
            return False, "You do not have permission to edit this listing."
        if existing["status"] not in ("Active", "Paused"):
            return False, f"Cannot edit a listing with status '{existing['status']}'."

        old_cover = existing["cover_image"]
        final_cover = old_cover
        if cover_file is not None and getattr(cover_file, "filename", ""):
            ok_img, img_result = save_uploaded_cover(
                cover_file, f"BL_{listing_id}", previous_cover=None
            )
            if not ok_img:
                return False, img_result
            new_cover_path = img_result
            final_cover = new_cover_path
        elif remove_cover and old_cover:
            final_cover = None

        target_status = existing["status"]
        if new_status in ("Active", "Paused"):
            target_status = new_status

        with conn:
            conn.execute(
                """
                UPDATE bookloop_listings
                SET title = ?, author = ?, isbn = ?, category = ?,
                    condition = ?, listing_type = ?, price = ?,
                    description = ?, cover_image = ?, status = ?, updated_at = ?
                WHERE listing_id = ? AND owner_member_id = ?
                """,
                (
                    parsed["title"],
                    parsed["author"],
                    parsed["isbn"] or None,
                    parsed["category"],
                    parsed["condition"],
                    parsed["listing_type"],
                    parsed["price"],
                    parsed["description"] or None,
                    final_cover,
                    target_status,
                    _now_iso(),
                    listing_id,
                    owner_member_id,
                ),
            )
        if old_cover and old_cover != final_cover:
            delete_local_cover_file(old_cover)
        return True, "Listing saved as draft." if target_status == "Paused" and new_status == "Paused" else "Listing updated successfully."
    except sqlite3.Error as exc:
        if new_cover_path:
            delete_local_cover_file(new_cover_path)
        return False, f"Could not update listing: {exc}"
    finally:
        conn.close()


def change_listing_status(listing_id, owner_member_id, new_status):
    """Allow listing owner to Pause, Activate, Mark Sold (Completed), or Withdraw their listing."""
    if new_status not in ("Active", "Paused", "Withdrawn", "Completed"):
        return False, "Unsupported status action."

    conn = connect_db()
    affected_requesters = []
    listing_title = ""
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM bookloop_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        if row is None:
            conn.rollback()
            return False, "Listing not found."
        if row["owner_member_id"] != owner_member_id:
            conn.rollback()
            return False, "You do not have permission to update this listing."

        current_status = row["status"]
        listing_title = row["title"]
        if current_status in ("Reserved", "Completed", "Suspended", "Removed", "Withdrawn"):
            conn.rollback()
            return False, f"Cannot change listing status from '{current_status}'."

        if current_status == new_status:
            conn.rollback()
            return False, f"Listing is already {new_status}."

        if new_status == "Completed" and row["listing_type"] == "Exchange":
            conn.rollback()
            return False, "Exchange-only listings must complete through dual exchange handover."

        now = _now_iso()
        conn.execute(
            "UPDATE bookloop_listings SET status = ?, updated_at = ? WHERE listing_id = ?",
            (new_status, now, listing_id),
        )

        # If withdrawn or closed as sold, cancel pending incoming requests and remember requesters for alerts
        if new_status in ("Withdrawn", "Completed"):
            pending_rows = conn.execute(
                """
                SELECT request_id, requester_member_id
                FROM bookloop_requests
                WHERE listing_id = ? AND status = 'Pending'
                """,
                (listing_id,),
            ).fetchall()
            affected_requesters = [dict(r) for r in pending_rows]
            conn.execute(
                """
                UPDATE bookloop_requests
                SET status = 'Cancelled', updated_at = ?
                WHERE listing_id = ? AND status = 'Pending'
                """,
                (now, listing_id),
            )

        conn.commit()
        return True, {
            "message": f"Listing marked as {new_status}.",
            "listing_id": listing_id,
            "listing_title": listing_title,
            "new_status": new_status,
            "affected_requesters": affected_requesters,
        }
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Status update failed: {exc}"
    finally:
        conn.close()


def get_marketplace_listings(
    *,
    search="",
    category="",
    condition="",
    listing_type="",
    max_price=None,
    exclude_owner_id=None,
    include_statuses=("Active",),
    only_owner_id=None,
    sort_by="newest",
    limit=None,
    offset=0,
):
    """Query public BookLoop listings without exposing private member contact fields."""
    conn = connect_db()
    try:
        clauses = []
        params = []

        if include_statuses:
            placeholders = ",".join("?" for _ in include_statuses)
            clauses.append(f"l.status IN ({placeholders})")
            params.extend(include_statuses)

        if exclude_owner_id:
            clauses.append("l.owner_member_id != ?")
            params.append(exclude_owner_id)

        if only_owner_id:
            clauses.append("l.owner_member_id = ?")
            params.append(only_owner_id)

        if category:
            clauses.append("l.category = ?")
            params.append(category)

        if condition:
            clauses.append("l.condition = ?")
            params.append(condition)

        if listing_type in ("Sale", "Exchange"):
            clauses.append("(l.listing_type = ? OR l.listing_type = 'Both')")
            params.append(listing_type)
        elif listing_type == "Both":
            clauses.append("l.listing_type = 'Both'")

        if max_price is not None and str(max_price).strip() != "":
            ok, parsed_max = validate_non_negative_number(max_price, "Maximum price")
            if ok:
                clauses.append("l.price <= ?")
                params.append(parsed_max)

        if search and search.strip():
            like = f"%{search.strip().lower()}%"
            clauses.append(
                "(LOWER(l.title) LIKE ? OR LOWER(l.author) LIKE ? OR "
                "LOWER(COALESCE(l.isbn, '')) LIKE ? OR LOWER(l.category) LIKE ?)"
            )
            params.extend([like, like, like, like])

        order_map = {
            "newest": "l.created_at DESC",
            "price_asc": "CASE WHEN l.listing_type = 'Exchange' THEN 1 ELSE 0 END ASC, l.price ASC, l.created_at DESC",
            "price_desc": "CASE WHEN l.listing_type = 'Exchange' THEN 1 ELSE 0 END ASC, l.price DESC, l.created_at DESC",
            "condition_best": (
                "CASE l.condition "
                "WHEN 'New' THEN 1 WHEN 'Like New' THEN 2 WHEN 'Very Good' THEN 3 "
                "WHEN 'Good' THEN 4 ELSE 5 END ASC, l.created_at DESC"
            ),
        }
        order_sql = order_map.get(sort_by, order_map["newest"])
        limit_sql = ""
        if limit is not None:
            limit_sql = " LIMIT ? OFFSET ?"
            params.extend([int(limit), max(0, int(offset or 0))])

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"""
            SELECT {_PUBLIC_LISTING_COLUMNS}
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            {where_sql}
            ORDER BY {order_sql}{limit_sql}
        """
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_related_listings(listing_id, category, author="", limit=4):
    """Return active BookLoop listings in the same category or by the same author."""
    conn = connect_db()
    try:
        rows = conn.execute(
            f"""
            SELECT {_PUBLIC_LISTING_COLUMNS}
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            WHERE l.status = 'Active'
              AND l.listing_id != ?
              AND (l.category = ? OR LOWER(l.author) = LOWER(?))
            ORDER BY CASE WHEN LOWER(l.author) = LOWER(?) THEN 0 ELSE 1 END,
                     l.created_at DESC
            LIMIT ?
            """,
            (listing_id, category or "", author or "", author or "", int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_listing_detail(listing_id):
    """Fetch public listing detail with owner's summary trust metrics (no private fields)."""
    conn = connect_db()
    try:
        row = conn.execute(
            f"""
            SELECT {_PUBLIC_LISTING_COLUMNS}
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            WHERE l.listing_id = ?
            """,
            (listing_id,),
        ).fetchone()
        if row is None:
            return None
        listing = dict(row)
        listing["owner_trust"] = get_member_trust_profile(
            listing["owner_member_id"], existing_connection=conn
        )
        return listing
    finally:
        conn.close()


def add_wishlist_item(member_id, form_data):
    """Add a book to a member's BookLoop wanted list for smart matching."""
    ok, title = validate_required_text(form_data.get("wanted_title"), "Wanted book title", 160)
    if not ok:
        return False, title

    ok, author = _normalize_optional_text(form_data.get("wanted_author"), "Wanted author", 120)
    if not ok:
        return False, author

    ok, isbn = _validate_isbn_optional(form_data.get("wanted_isbn"))
    if not ok:
        return False, isbn

    ok, category = _normalize_optional_text(form_data.get("wanted_category"), "Wanted category", 80)
    if not ok:
        return False, category

    pref_cond = str(form_data.get("preferred_condition") or "").strip()
    if pref_cond and pref_cond not in BOOKLOOP_CONDITIONS:
        return False, "Invalid preferred condition."

    ok, notes = _normalize_optional_text(form_data.get("notes"), "Notes", 300)
    if not ok:
        return False, notes

    wishlist_id = _new_id("WL")
    conn = connect_db()
    try:
        m_ok, member_or_msg = _verify_active_member(conn, member_id)
        if not m_ok:
            return False, member_or_msg

        with conn:
            conn.execute(
                """
                INSERT INTO bookloop_wishlist (
                    wishlist_id, member_id, wanted_title, wanted_author,
                    wanted_isbn, wanted_category, preferred_condition,
                    notes, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', ?)
                """,
                (
                    wishlist_id,
                    member_id,
                    title,
                    author or None,
                    isbn or None,
                    category or None,
                    pref_cond or None,
                    notes or None,
                    _now_iso(),
                ),
            )
        return True, {"wishlist_id": wishlist_id, "message": "Added to your Wanted Books list."}
    except sqlite3.Error as exc:
        return False, f"Could not add wanted book: {exc}"
    finally:
        conn.close()


def remove_wishlist_item(wishlist_id, member_id):
    conn = connect_db()
    try:
        with conn:
            res = conn.execute(
                """
                UPDATE bookloop_wishlist
                SET status = 'Removed'
                WHERE wishlist_id = ? AND member_id = ? AND status = 'Active'
                """,
                (wishlist_id, member_id),
            )
        if res.rowcount == 0:
            return False, "Wishlist entry not found or already removed."
        return True, "Wanted book removed."
    finally:
        conn.close()


def get_member_wishlist(member_id):
    conn = connect_db()
    try:
        rows = conn.execute(
            """
            SELECT *
            FROM bookloop_wishlist
            WHERE member_id = ? AND status = 'Active'
            ORDER BY created_at DESC
            """,
            (member_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_bookloop_request(
    listing_id,
    requester_member_id,
    request_type,
    *,
    offered_listing_id=None,
    message="",
):
    """Create a Purchase Request or Exchange Proposal cleanly and prevent duplicates/self-requests."""
    if request_type not in ("Purchase", "Exchange"):
        return False, "Invalid request type."

    ok_msg, cleaned_msg = _normalize_optional_text(message, "Message", 500)
    if not ok_msg:
        return False, cleaned_msg

    request_id = _new_id("BR")
    now = _now_iso()
    conn = connect_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        m_ok, member_or_msg = _verify_active_member(conn, requester_member_id)
        if not m_ok:
            conn.rollback()
            return False, member_or_msg

        listing = conn.execute(
            "SELECT * FROM bookloop_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        if listing is None:
            conn.rollback()
            return False, "Listing not found."
        if listing["status"] != "Active":
            conn.rollback()
            return False, f"This listing is currently '{listing['status']}' and cannot accept new requests."
        if listing["owner_member_id"] == requester_member_id:
            conn.rollback()
            return False, "You cannot request or purchase your own listing."

        if request_type == "Purchase" and listing["listing_type"] not in ("Sale", "Both"):
            conn.rollback()
            return False, "This listing is for Exchange only."
        if request_type == "Exchange" and listing["listing_type"] not in ("Exchange", "Both"):
            conn.rollback()
            return False, "This listing is for Sale only."

        offered_title = None
        if request_type == "Exchange":
            if not offered_listing_id:
                conn.rollback()
                return False, "Please select one of your active listings to propose an exchange."
            offered = conn.execute(
                "SELECT * FROM bookloop_listings WHERE listing_id = ?",
                (offered_listing_id,),
            ).fetchone()
            if offered is None:
                conn.rollback()
                return False, "Offered book listing was not found."
            if offered["owner_member_id"] != requester_member_id:
                conn.rollback()
                return False, "You can only offer your own book listing for exchange."
            if offered["status"] != "Active":
                conn.rollback()
                return False, "The book you are offering must have status 'Active'."
            if offered["listing_type"] not in ("Exchange", "Both"):
                conn.rollback()
                return False, "Your offered listing must allow Exchange."
            if offered["listing_id"] == listing_id:
                conn.rollback()
                return False, "Cannot exchange a listing with itself."
            offered_title = offered["title"]
        else:
            offered_listing_id = None

        conn.execute(
            """
            INSERT INTO bookloop_requests (
                request_id, listing_id, requester_member_id, owner_member_id,
                request_type, offered_listing_id, message, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?)
            """,
            (
                request_id,
                listing_id,
                requester_member_id,
                listing["owner_member_id"],
                request_type,
                offered_listing_id,
                cleaned_msg or None,
                now,
                now,
            ),
        )
        conn.commit()
        return True, {
            "request_id": request_id,
            "listing_id": listing_id,
            "listing_title": listing["title"],
            "owner_member_id": listing["owner_member_id"],
            "requester_member_id": requester_member_id,
            "request_type": request_type,
            "offered_listing_id": offered_listing_id,
            "offered_title": offered_title,
            "message": f"{request_type} request sent successfully.",
        }
    except sqlite3.IntegrityError:
        conn.rollback()
        return False, f"You already have an active or accepted {request_type.lower()} request for this listing."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Could not create request: {exc}"
    finally:
        conn.close()


def respond_to_bookloop_request(request_id, actor_member_id, decision):
    """Handle request decision: owner Accept/Reject, or requester Withdraw."""
    if decision not in ("Accept", "Reject", "Withdraw"):
        return False, "Invalid request action."

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        req = conn.execute(
            "SELECT * FROM bookloop_requests WHERE request_id = ?",
            (request_id,),
        ).fetchone()
        if req is None:
            conn.rollback()
            return False, "Request not found."

        if req["status"] != "Pending":
            conn.rollback()
            return False, f"Request is already '{req['status']}'."

        listing = conn.execute(
            "SELECT * FROM bookloop_listings WHERE listing_id = ?",
            (req["listing_id"],),
        ).fetchone()
        if listing is None:
            conn.rollback()
            return False, "Target listing no longer exists."

        if decision == "Withdraw":
            if req["requester_member_id"] != actor_member_id:
                conn.rollback()
                return False, "Only the requester can withdraw a pending request."
            conn.execute(
                "UPDATE bookloop_requests SET status = 'Withdrawn', updated_at = ? WHERE request_id = ?",
                (now, request_id),
            )
            conn.commit()
            return True, {
                "message": "Request withdrawn.",
                "decision": "Withdrawn",
                "request_id": request_id,
                "listing_title": listing["title"],
                "requester_member_id": req["requester_member_id"],
                "owner_member_id": req["owner_member_id"],
            }

        # Owner Accept or Reject
        if req["owner_member_id"] != actor_member_id:
            conn.rollback()
            return False, "Only the listing owner can accept or reject this request."

        if decision == "Reject":
            conn.execute(
                "UPDATE bookloop_requests SET status = 'Rejected', updated_at = ? WHERE request_id = ?",
                (now, request_id),
            )
            conn.commit()
            return True, {
                "message": "Request rejected.",
                "decision": "Rejected",
                "request_id": request_id,
                "listing_id": req["listing_id"],
                "listing_title": listing["title"],
                "requester_member_id": req["requester_member_id"],
                "owner_member_id": req["owner_member_id"],
                "request_type": req["request_type"],
            }

        # Accept path — must lock both primary listing and any offered listing atomically
        if listing["status"] != "Active":
            conn.rollback()
            return False, f"Cannot accept request because listing status is '{listing['status']}'."

        if req["request_type"] == "Exchange":
            offered = conn.execute(
                "SELECT * FROM bookloop_listings WHERE listing_id = ?",
                (req["offered_listing_id"],),
            ).fetchone()
            if offered is None or offered["status"] != "Active":
                conn.rollback()
                return False, "The proposed exchange book is no longer active."

            # Prevent same offered book being locked in another active transaction
            conflict_offered = conn.execute(
                """
                SELECT 1 FROM bookloop_transactions
                WHERE (listing_id = ? OR offered_listing_id = ?)
                  AND status IN ('Accepted', 'Awaiting Buyer Confirmation', 'Awaiting Seller Confirmation', 'Completed')
                """,
                (offered["listing_id"], offered["listing_id"]),
            ).fetchone()
            if conflict_offered:
                conn.rollback()
                return False, "The proposed exchange book is already committed to another transaction."

        transaction_id = _new_id("BT")
        agreed_price = float(listing["price"]) if req["request_type"] == "Purchase" else 0.0

        conn.execute(
            "UPDATE bookloop_requests SET status = 'Accepted', updated_at = ? WHERE request_id = ?",
            (now, request_id),
        )
        conn.execute(
            "UPDATE bookloop_listings SET status = 'Reserved', updated_at = ? WHERE listing_id = ?",
            (now, req["listing_id"]),
        )
        if req["request_type"] == "Exchange" and req["offered_listing_id"]:
            conn.execute(
                "UPDATE bookloop_listings SET status = 'Reserved', updated_at = ? WHERE listing_id = ?",
                (now, req["offered_listing_id"]),
            )

        # Reject any other competing pending requests on or offering the locked listing(s)
        competing = conn.execute(
            """
            SELECT request_id, requester_member_id, listing_id, request_type
            FROM bookloop_requests
            WHERE request_id != ?
              AND status = 'Pending'
              AND (
                  listing_id = ?
                  OR listing_id = COALESCE(?, '')
                  OR offered_listing_id = ?
                  OR offered_listing_id = COALESCE(?, '')
              )
            """,
            (
                request_id,
                req["listing_id"],
                req["offered_listing_id"],
                req["listing_id"],
                req["offered_listing_id"],
            ),
        ).fetchall()
        competing_list = [dict(c) for c in competing]
        if competing_list:
            conn.execute(
                """
                UPDATE bookloop_requests
                SET status = 'Rejected', updated_at = ?
                WHERE request_id != ?
                  AND status = 'Pending'
                  AND (
                      listing_id = ?
                      OR listing_id = COALESCE(?, '')
                      OR offered_listing_id = ?
                      OR offered_listing_id = COALESCE(?, '')
                  )
                """,
                (
                    now,
                    request_id,
                    req["listing_id"],
                    req["offered_listing_id"],
                    req["listing_id"],
                    req["offered_listing_id"],
                ),
            )

        conn.execute(
            """
            INSERT INTO bookloop_transactions (
                transaction_id, request_id, listing_id, offered_listing_id,
                transaction_type, seller_owner_id, buyer_requester_id,
                agreed_price, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Accepted', ?, ?)
            """,
            (
                transaction_id,
                request_id,
                req["listing_id"],
                req["offered_listing_id"],
                req["request_type"],
                req["owner_member_id"],
                req["requester_member_id"],
                agreed_price,
                now,
                now,
            ),
        )

        conn.commit()
        return True, {
            "message": "Request accepted! Both members must confirm physical handover to complete the transaction.",
            "decision": "Accepted",
            "request_id": request_id,
            "transaction_id": transaction_id,
            "listing_id": req["listing_id"],
            "listing_title": listing["title"],
            "requester_member_id": req["requester_member_id"],
            "owner_member_id": req["owner_member_id"],
            "request_type": req["request_type"],
            "competing_rejected": competing_list,
        }
    except sqlite3.IntegrityError:
        conn.rollback()
        return False, "This listing is already locked by another active transaction."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Failed to process request: {exc}"
    finally:
        conn.close()


def confirm_bookloop_handover(transaction_id, member_id, notes=""):
    """Record a participant's handover/receipt confirmation. Completes only when BOTH confirm."""
    ok_notes, cleaned_notes = _normalize_optional_text(notes, "Confirmation note", 400)
    if not ok_notes:
        return False, cleaned_notes

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        tx = conn.execute(
            "SELECT * FROM bookloop_transactions WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()
        if tx is None:
            conn.rollback()
            return False, "Transaction not found."

        if tx["status"] in ("Completed", "Cancelled", "Rejected"):
            conn.rollback()
            return False, f"Transaction is already '{tx['status']}' and cannot be modified."

        if member_id == tx["seller_owner_id"]:
            party_role = "Seller"
        elif member_id == tx["buyer_requester_id"]:
            party_role = "Buyer"
        else:
            conn.rollback()
            return False, "You are not a participant in this transaction."

        existing_conf = conn.execute(
            """
            SELECT 1 FROM bookloop_transaction_confirmations
            WHERE transaction_id = ? AND member_id = ?
            """,
            (transaction_id, member_id),
        ).fetchone()
        if existing_conf:
            conn.rollback()
            return False, "You have already confirmed handover for this transaction."

        conn.execute(
            """
            INSERT INTO bookloop_transaction_confirmations (
                confirmation_id, transaction_id, member_id, party_role, notes, confirmed_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (_new_id("BC"), transaction_id, member_id, party_role, cleaned_notes or None, now),
        )

        conf_rows = conn.execute(
            "SELECT party_role FROM bookloop_transaction_confirmations WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchall()
        confirmed_roles = {row["party_role"] for row in conf_rows}

        if {"Seller", "Buyer"}.issubset(confirmed_roles):
            new_status = "Completed"
            completed_at = now
            conn.execute(
                """
                UPDATE bookloop_transactions
                SET status = ?, updated_at = ?, completed_at = ?
                WHERE transaction_id = ?
                """,
                (new_status, now, completed_at, transaction_id),
            )
            conn.execute(
                "UPDATE bookloop_listings SET status = 'Completed', updated_at = ? WHERE listing_id = ?",
                (now, tx["listing_id"]),
            )
            if tx["offered_listing_id"]:
                conn.execute(
                    "UPDATE bookloop_listings SET status = 'Completed', updated_at = ? WHERE listing_id = ?",
                    (now, tx["offered_listing_id"]),
                )
            msg = "Both members confirmed handover! Transaction is now Completed."
        else:
            new_status = (
                "Awaiting Buyer Confirmation"
                if party_role == "Seller"
                else "Awaiting Seller Confirmation"
            )
            conn.execute(
                "UPDATE bookloop_transactions SET status = ?, updated_at = ? WHERE transaction_id = ?",
                (new_status, now, transaction_id),
            )
            msg = (
                "Your handover confirmation was recorded. "
                f"Status updated to '{new_status}'."
            )

        listing_row = conn.execute(
            "SELECT title FROM bookloop_listings WHERE listing_id = ?",
            (tx["listing_id"],),
        ).fetchone()
        conn.commit()
        return True, {
            "message": msg,
            "transaction_id": transaction_id,
            "status": new_status,
            "seller_owner_id": tx["seller_owner_id"],
            "buyer_requester_id": tx["buyer_requester_id"],
            "confirmed_by": member_id,
            "confirmed_role": party_role,
            "listing_title": listing_row["title"] if listing_row else "BookLoop Book",
            "transaction_type": tx["transaction_type"],
        }
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Confirmation failed: {exc}"
    finally:
        conn.close()


def cancel_bookloop_transaction(transaction_id, actor_member_id, reason=""):
    """Allow either participant to cancel an uncompleted transaction, restoring active listings."""
    ok_reason, cleaned_reason = _normalize_optional_text(reason, "Cancellation reason", 300)
    if not ok_reason:
        return False, cleaned_reason

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        tx = conn.execute(
            "SELECT * FROM bookloop_transactions WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()
        if tx is None:
            conn.rollback()
            return False, "Transaction not found."
        if actor_member_id not in (tx["seller_owner_id"], tx["buyer_requester_id"]):
            conn.rollback()
            return False, "You are not authorized to cancel this transaction."
        if tx["status"] in ("Completed", "Cancelled", "Rejected"):
            conn.rollback()
            return False, f"Cannot cancel a transaction in '{tx['status']}' state."

        conn.execute(
            """
            UPDATE bookloop_transactions
            SET status = 'Cancelled', cancelled_by = ?, cancellation_reason = ?, updated_at = ?
            WHERE transaction_id = ?
            """,
            (actor_member_id, cleaned_reason or None, now, transaction_id),
        )
        conn.execute(
            "UPDATE bookloop_requests SET status = 'Cancelled', updated_at = ? WHERE request_id = ?",
            (now, tx["request_id"]),
        )
        conn.execute(
            """
            UPDATE bookloop_listings
            SET status = 'Active', updated_at = ?
            WHERE listing_id = ? AND status = 'Reserved'
            """,
            (now, tx["listing_id"]),
        )
        if tx["offered_listing_id"]:
            conn.execute(
                """
                UPDATE bookloop_listings
                SET status = 'Active', updated_at = ?
                WHERE listing_id = ? AND status = 'Reserved'
                """,
                (now, tx["offered_listing_id"]),
            )
        conn.commit()
        return True, "Transaction cancelled and listings restored to Active."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Cancellation failed: {exc}"
    finally:
        conn.close()


def submit_transaction_review(transaction_id, reviewer_member_id, rating, comment=""):
    """Submit post-completion feedback for the other transaction participant."""
    try:
        rating_int = int(rating)
        if not 1 <= rating_int <= 5:
            return False, "Rating must be between 1 and 5."
    except (ValueError, TypeError):
        return False, "Rating must be a whole number between 1 and 5."

    ok_comment, cleaned_comment = _normalize_optional_text(comment, "Review comment", 500)
    if not ok_comment:
        return False, cleaned_comment

    conn = connect_db()
    try:
        tx = conn.execute(
            "SELECT * FROM bookloop_transactions WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchone()
        if tx is None:
            return False, "Transaction not found."
        if tx["status"] != "Completed":
            return False, "Feedback can only be submitted after a transaction is Completed."

        if reviewer_member_id == tx["seller_owner_id"]:
            reviewed_id = tx["buyer_requester_id"]
        elif reviewer_member_id == tx["buyer_requester_id"]:
            reviewed_id = tx["seller_owner_id"]
        else:
            return False, "You are not a participant in this transaction."

        with conn:
            conn.execute(
                """
                INSERT INTO bookloop_reviews (
                    review_id, transaction_id, reviewer_member_id,
                    reviewed_member_id, rating, comment, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    _new_id("BV"),
                    transaction_id,
                    reviewer_member_id,
                    reviewed_id,
                    rating_int,
                    cleaned_comment or None,
                    _now_iso(),
                ),
            )
        return True, "Thank you for sharing transaction feedback!"
    except sqlite3.IntegrityError:
        return False, "You have already submitted feedback for this transaction."
    except sqlite3.Error as exc:
        return False, f"Could not save review: {exc}"
    finally:
        conn.close()


def submit_listing_report(listing_id, reporter_member_id, reason, details=""):
    """Submit a private member report on a listing/member for admin review."""
    ok_r, cleaned_reason = validate_required_text(reason, "Report reason", 120)
    if not ok_r:
        return False, cleaned_reason
    ok_d, cleaned_details = _normalize_optional_text(details, "Report details", 600)
    if not ok_d:
        return False, cleaned_details

    conn = connect_db()
    try:
        listing = conn.execute(
            "SELECT listing_id, owner_member_id FROM bookloop_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        if listing is None:
            return False, "Listing not found."
        if listing["owner_member_id"] == reporter_member_id:
            return False, "You cannot report your own listing."

        existing = conn.execute(
            """
            SELECT 1 FROM bookloop_reports
            WHERE listing_id = ? AND reporter_member_id = ? AND status = 'Open'
            """,
            (listing_id, reporter_member_id),
        ).fetchone()
        if existing:
            return False, "You already have an open report on this listing."

        report_id = _new_id("BP")
        with conn:
            conn.execute(
                """
                INSERT INTO bookloop_reports (
                    report_id, listing_id, reported_member_id, reporter_member_id,
                    reason, details, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, 'Open', ?)
                """,
                (
                    report_id,
                    listing_id,
                    listing["owner_member_id"],
                    reporter_member_id,
                    cleaned_reason,
                    cleaned_details or None,
                    _now_iso(),
                ),
            )
        return True, "Report submitted privately to library administrators."
    except sqlite3.Error as exc:
        return False, f"Could not submit report: {exc}"
    finally:
        conn.close()


def get_member_requests_overview(member_id):
    """Return outgoing and incoming BookLoop purchase/exchange requests for a member."""
    conn = connect_db()
    try:
        base_select = """
            SELECT r.*,
                   l.title AS listing_title,
                   l.author AS listing_author,
                   l.condition AS listing_condition,
                   l.price AS listing_price,
                   l.listing_type AS listing_type,
                   l.cover_image AS listing_cover,
                   l.status AS listing_status,
                   ol.title AS offered_title,
                   ol.author AS offered_author,
                   ol.condition AS offered_condition,
                   ol.cover_image AS offered_cover,
                   req_m.name AS requester_name,
                   own_m.name AS owner_name,
                   t.transaction_id,
                   t.status AS transaction_status
            FROM bookloop_requests r
            JOIN bookloop_listings l ON l.listing_id = r.listing_id
            LEFT JOIN bookloop_listings ol ON ol.listing_id = r.offered_listing_id
            JOIN members req_m ON req_m.member_id = r.requester_member_id
            JOIN members own_m ON own_m.member_id = r.owner_member_id
            LEFT JOIN bookloop_transactions t ON t.request_id = r.request_id
        """
        outgoing = conn.execute(
            base_select + " WHERE r.requester_member_id = ? ORDER BY r.created_at DESC",
            (member_id,),
        ).fetchall()
        incoming = conn.execute(
            base_select + " WHERE r.owner_member_id = ? ORDER BY r.created_at DESC",
            (member_id,),
        ).fetchall()
        return {
            "outgoing": [dict(r) for r in outgoing],
            "incoming": [dict(r) for r in incoming],
        }
    finally:
        conn.close()


def get_member_transactions(member_id):
    """Return BookLoop transactions for a participant along with dual-confirmation flags."""
    conn = connect_db()
    try:
        rows = conn.execute(
            """
            SELECT t.*,
                   l.title AS listing_title,
                   l.author AS listing_author,
                   l.condition AS listing_condition,
                   l.cover_image AS listing_cover,
                   ol.title AS offered_title,
                   ol.author AS offered_author,
                   ol.condition AS offered_condition,
                   sm.name AS seller_name,
                   bm.name AS buyer_name,
                   (SELECT COUNT(*) FROM bookloop_reviews rv
                    WHERE rv.transaction_id = t.transaction_id AND rv.reviewer_member_id = ?) AS user_reviewed
            FROM bookloop_transactions t
            JOIN bookloop_listings l ON l.listing_id = t.listing_id
            LEFT JOIN bookloop_listings ol ON ol.listing_id = t.offered_listing_id
            JOIN members sm ON sm.member_id = t.seller_owner_id
            JOIN members bm ON bm.member_id = t.buyer_requester_id
            WHERE t.seller_owner_id = ? OR t.buyer_requester_id = ?
            ORDER BY t.created_at DESC
            """,
            (member_id, member_id, member_id),
        ).fetchall()

        transactions = []
        for row in rows:
            tx = dict(row)
            confs = conn.execute(
                """
                SELECT member_id, party_role, notes, confirmed_at
                FROM bookloop_transaction_confirmations
                WHERE transaction_id = ?
                """,
                (tx["transaction_id"],),
            ).fetchall()
            conf_by_role = {c["party_role"]: dict(c) for c in confs}
            tx["seller_confirmed"] = "Seller" in conf_by_role
            tx["buyer_confirmed"] = "Buyer" in conf_by_role
            tx["user_confirmed"] = any(c["member_id"] == member_id for c in confs)
            tx["user_role"] = (
                "Seller" if tx["seller_owner_id"] == member_id else "Buyer"
            )
            tx["confirmations"] = conf_by_role
            transactions.append(tx)
        return transactions
    finally:
        conn.close()


def get_transaction_detail(transaction_id, member_id):
    """Fetch full details of a single BookLoop transaction if member is a participant."""
    all_tx = get_member_transactions(member_id)
    for tx in all_tx:
        if tx["transaction_id"] == transaction_id:
            return tx
    return None


def get_member_trust_profile(member_id, existing_connection=None):
    """Build transparent transaction-based trust metrics (no private contact or reporter leaks)."""
    owns_conn = existing_connection is None
    conn = existing_connection if existing_connection is not None else connect_db()
    try:
        member = conn.execute(
            "SELECT member_id, name, category, status, registration_date, expiry_date FROM members WHERE member_id = ?",
            (member_id,),
        ).fetchone()
        if member is None:
            return None

        tx_stats = conn.execute(
            """
            SELECT
                COUNT(CASE WHEN status = 'Completed' THEN 1 END) AS completed_transactions,
                COUNT(CASE WHEN status = 'Completed' AND transaction_type = 'Exchange' THEN 1 END) AS successful_exchanges,
                COUNT(CASE WHEN status = 'Completed' AND transaction_type = 'Purchase' THEN 1 END) AS completed_purchases,
                COUNT(CASE WHEN status = 'Cancelled' AND cancelled_by = ? THEN 1 END) AS cancelled_by_member,
                COUNT(CASE WHEN status = 'Cancelled' THEN 1 END) AS cancelled_accepted_transactions
            FROM bookloop_transactions
            WHERE seller_owner_id = ? OR buyer_requester_id = ?
            """,
            (member_id, member_id, member_id),
        ).fetchone()

        # Only count distinct listings reported/upheld (never reveal reporter identities or raw report details publicly)
        report_stats = conn.execute(
            """
            SELECT
                COUNT(DISTINCT listing_id) AS reported_listings,
                COUNT(CASE WHEN status = 'Upheld' THEN 1 END) AS upheld_reports
            FROM bookloop_reports
            WHERE reported_member_id = ?
            """,
            (member_id,),
        ).fetchone()

        review_stats = conn.execute(
            """
            SELECT COUNT(*) AS review_count, AVG(rating) AS avg_rating
            FROM bookloop_reviews
            WHERE reviewed_member_id = ?
            """,
            (member_id,),
        ).fetchone()

        recent_reviews = conn.execute(
            """
            SELECT rv.rating, rv.comment, rv.created_at, m.name AS reviewer_name
            FROM bookloop_reviews rv
            JOIN members m ON m.member_id = rv.reviewer_member_id
            WHERE rv.reviewed_member_id = ?
            ORDER BY rv.created_at DESC
            LIMIT 10
            """,
            (member_id,),
        ).fetchall()

        active_listings_count = conn.execute(
            "SELECT COUNT(*) FROM bookloop_listings WHERE owner_member_id = ? AND status = 'Active'",
            (member_id,),
        ).fetchone()[0]

        completed = int(tx_stats["completed_transactions"] or 0)
        exchanges = int(tx_stats["successful_exchanges"] or 0)
        cancelled_accepted = int(tx_stats["cancelled_accepted_transactions"] or 0)
        reported_listings = int(report_stats["reported_listings"] or 0)
        upheld_reports = int(report_stats["upheld_reports"] or 0)
        verified_member = (member["status"] == "Active")

        return {
            "member_id": member["member_id"],
            "name": member["name"],
            "category": member["category"],
            "membership_status": member["status"],
            "verified_member": verified_member,
            "completed_transactions": completed,
            "successful_exchanges": exchanges,
            "completed_purchases": int(tx_stats["completed_purchases"] or 0),
            "cancelled_accepted_transactions": cancelled_accepted,
            "cancelled_by_member": int(tx_stats["cancelled_by_member"] or 0),
            "reported_listings": reported_listings,
            "upheld_reports": upheld_reports,
            "active_listings": int(active_listings_count or 0),
            "review_count": int(review_stats["review_count"] or 0),
            "avg_rating": round(float(review_stats["avg_rating"]), 2)
            if review_stats["avg_rating"] is not None
            else None,
            "recent_reviews": [dict(r) for r in recent_reviews],
        }
    finally:
        if owns_conn:
            conn.close()


def get_bookloop_impact_metrics():
    """Calculate factual BookLoop sustainability & circular reuse metrics from database records."""
    conn = connect_db()
    try:
        listing_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_listed,
                COUNT(CASE WHEN status = 'Active' THEN 1 END) AS active_listings,
                COUNT(CASE WHEN status = 'Reserved' THEN 1 END) AS reserved_listings,
                COUNT(CASE WHEN listing_type IN ('Sale', 'Both') THEN 1 END) AS sale_eligible,
                COUNT(CASE WHEN listing_type IN ('Exchange', 'Both') THEN 1 END) AS exchange_eligible
            FROM bookloop_listings
            WHERE status != 'Removed'
            """
        ).fetchone()

        tx_row = conn.execute(
            """
            SELECT
                COUNT(CASE WHEN status = 'Completed' THEN 1 END) AS total_completed_transactions,
                COUNT(CASE WHEN status = 'Completed' AND transaction_type = 'Purchase' THEN 1 END) AS books_resold,
                COUNT(CASE WHEN status = 'Completed' AND transaction_type = 'Exchange' THEN 1 END) AS exchange_transactions,
                COUNT(CASE WHEN status IN ('Accepted', 'Awaiting Buyer Confirmation', 'Awaiting Seller Confirmation') THEN 1 END) AS in_progress_transactions
            FROM bookloop_transactions
            """
        ).fetchone()

        participants_row = conn.execute(
            """
            SELECT COUNT(DISTINCT member_id) AS participating_members
            FROM (
                SELECT owner_member_id AS member_id FROM bookloop_listings WHERE status != 'Removed'
                UNION
                SELECT member_id FROM bookloop_wishlist WHERE status = 'Active'
                UNION
                SELECT requester_member_id AS member_id FROM bookloop_requests
                UNION
                SELECT seller_owner_id AS member_id FROM bookloop_transactions
                UNION
                SELECT buyer_requester_id AS member_id FROM bookloop_transactions
            )
            """
        ).fetchone()

        category_rows = conn.execute(
            """
            SELECT category,
                   COUNT(*) AS listings_count,
                   COUNT(CASE WHEN status = 'Completed' THEN 1 END) AS reused_count
            FROM bookloop_listings
            WHERE status != 'Removed'
            GROUP BY category
            ORDER BY listings_count DESC, category ASC
            """
        ).fetchall()

        monthly_rows = conn.execute(
            """
            SELECT SUBSTR(completed_at, 1, 7) AS month,
                   COUNT(*) AS total_tx,
                   COUNT(CASE WHEN transaction_type = 'Purchase' THEN 1 END) AS resales,
                   COUNT(CASE WHEN transaction_type = 'Exchange' THEN 1 END) AS exchanges
            FROM bookloop_transactions
            WHERE status = 'Completed' AND completed_at IS NOT NULL
            GROUP BY SUBSTR(completed_at, 1, 7)
            ORDER BY month ASC
            LIMIT 12
            """
        ).fetchall()

        total_listed = int(listing_row["total_listed"] or 0)
        books_resold = int(tx_row["books_resold"] or 0)
        exchange_tx = int(tx_row["exchange_transactions"] or 0)
        # Each completed exchange swaps two copies between two members
        books_exchanged = exchange_tx * 2
        total_completed = int(tx_row["total_completed_transactions"] or 0)
        completed_listings_count = conn.execute(
            "SELECT COUNT(*) FROM bookloop_listings WHERE status = 'Completed'"
        ).fetchone()[0]
        reuse_rate = (
            round((completed_listings_count / total_listed) * 100.0, 1)
            if total_listed > 0
            else 0.0
        )

        # Keep measured data strictly separate from any illustrative estimates
        total_books_recirculated = books_resold + books_exchanged

        tx_vol_row = conn.execute(
            "SELECT COALESCE(SUM(agreed_price), 0) FROM bookloop_transactions WHERE status = 'Completed' AND transaction_type = 'Purchase'"
        ).fetchone()
        avg_price_row = conn.execute(
            "SELECT COALESCE(AVG(price), 0) FROM bookloop_listings WHERE listing_type IN ('Sale', 'Both') AND price > 0 AND status != 'Removed'"
        ).fetchone()
        completed_volume = round(float(tx_vol_row[0] or 0), 2)
        avg_price = float(avg_price_row[0] or 0)
        # Calculated Estimate: assumes secondhand purchase prices average ~50% of retail price (so savings ~= secondhand price) and exchanged books avoid avg secondhand spend
        est_purchase_savings = completed_volume
        est_exchange_savings = round(books_exchanged * avg_price, 2) if avg_price > 0 else 0.0
        estimated_savings_inr = round(est_purchase_savings + est_exchange_savings, 2)
        estimated_paper_kg = round(total_books_recirculated * 0.45, 2)

        return {
            "measured": {
                "total_books_listed": total_listed,
                "active_listings": int(listing_row["active_listings"] or 0),
                "reserved_listings": int(listing_row["reserved_listings"] or 0),
                "books_resold": books_resold,
                "exchange_transactions": exchange_tx,
                "books_exchanged": books_exchanged,
                "total_books_recirculated": total_books_recirculated,
                "total_completed_transactions": total_completed,
                "in_progress_transactions": int(tx_row["in_progress_transactions"] or 0),
                "participating_members": int(participants_row["participating_members"] or 0),
                "reuse_rate_percent": reuse_rate,
                "completed_purchase_volume_inr": completed_volume,
            },
            "estimated": {
                "estimated_savings_inr": estimated_savings_inr,
                "estimated_paper_kg_reused": estimated_paper_kg,
                "methodology": (
                    "Calculated estimates only (not directly measured): assumes secondhand purchases save ~100% of "
                    "their resale price vs. new retail price, exchanges avoid avg listing value "
                    f"(Rs. {avg_price:.0f}), and each recirculated book reuses ~0.45 kg of paper."
                ),
            },
            "categories": [dict(r) for r in category_rows],
            "monthly_activity": [dict(r) for r in monthly_rows],
        }
    finally:
        conn.close()


# ==========================================================
# ADMIN MODERATION & AUDIT TRAIL
# ==========================================================

def get_admin_bookloop_overview():
    """Fetch all listings, private reports, transactions, and moderation audit logs for Admin."""
    conn = connect_db()
    try:
        listings = conn.execute(
            f"""
            SELECT {_PUBLIC_LISTING_COLUMNS},
                   (SELECT COUNT(*) FROM bookloop_reports bp
                    WHERE bp.listing_id = l.listing_id AND bp.status = 'Open') AS open_reports
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            ORDER BY l.created_at DESC
            """
        ).fetchall()

        reports = conn.execute(
            """
            SELECT rp.*,
                   l.title AS listing_title,
                   l.status AS listing_status,
                   rep_m.name AS reporter_name,
                   tgt_m.name AS reported_member_name
            FROM bookloop_reports rp
            LEFT JOIN bookloop_listings l ON l.listing_id = rp.listing_id
            JOIN members rep_m ON rep_m.member_id = rp.reporter_member_id
            JOIN members tgt_m ON tgt_m.member_id = rp.reported_member_id
            ORDER BY CASE rp.status WHEN 'Open' THEN 0 ELSE 1 END, rp.created_at DESC
            """
        ).fetchall()

        transactions = conn.execute(
            """
            SELECT t.*, l.title AS listing_title, ol.title AS offered_title,
                   sm.name AS seller_name, bm.name AS buyer_name
            FROM bookloop_transactions t
            JOIN bookloop_listings l ON l.listing_id = t.listing_id
            LEFT JOIN bookloop_listings ol ON ol.listing_id = t.offered_listing_id
            JOIN members sm ON sm.member_id = t.seller_owner_id
            JOIN members bm ON bm.member_id = t.buyer_requester_id
            ORDER BY t.created_at DESC
            LIMIT 100
            """
        ).fetchall()

        logs = conn.execute(
            """
            SELECT * FROM bookloop_moderation_logs
            ORDER BY created_at DESC
            LIMIT 100
            """
        ).fetchall()

        reported_members = conn.execute(
            """
            SELECT m.member_id, m.name, m.status AS membership_status,
                   COUNT(rp.report_id) AS total_reports,
                   COUNT(CASE WHEN rp.status = 'Open' THEN 1 END) AS open_reports,
                   COUNT(CASE WHEN rp.status = 'Upheld' THEN 1 END) AS upheld_reports
            FROM bookloop_reports rp
            JOIN members m ON m.member_id = rp.reported_member_id
            GROUP BY m.member_id, m.name, m.status
            ORDER BY open_reports DESC, upheld_reports DESC, total_reports DESC
            """
        ).fetchall()

        return {
            "listings": [dict(r) for r in listings],
            "reports": [dict(r) for r in reports],
            "transactions": [dict(r) for r in transactions],
            "moderation_logs": [dict(r) for r in logs],
            "reported_members": [dict(r) for r in reported_members],
            "impact": get_bookloop_impact_metrics()["measured"],
        }
    finally:
        conn.close()


def admin_moderate_listing(listing_id, admin_username, action, reason=""):
    """Admin moderation action on a listing (Suspend, Remove, Restore) with audit logging."""
    action_to_status = {
        "Suspend": "Suspended",
        "Remove": "Removed",
        "Restore": "Active",
    }
    if action not in action_to_status:
        return False, "Invalid moderation action."
    ok_r, cleaned_reason = _normalize_optional_text(reason, "Moderation reason", 300)
    if not ok_r:
        return False, cleaned_reason
    if action in ("Suspend", "Remove") and not cleaned_reason:
        cleaned_reason = f"Listing {action.lower()}ed by administrator."

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        listing = conn.execute(
            "SELECT * FROM bookloop_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        if listing is None:
            conn.rollback()
            return False, "Listing not found."

        if listing["status"] == "Completed":
            conn.rollback()
            return False, "Completed listings cannot be reopened or altered by moderation."
        if action == "Restore" and listing["status"] not in ("Suspended", "Paused"):
            conn.rollback()
            return False, f"Cannot restore a listing with status '{listing['status']}'."

        new_status = action_to_status[action]
        conn.execute(
            "UPDATE bookloop_listings SET status = ?, updated_at = ? WHERE listing_id = ?",
            (new_status, now, listing_id),
        )

        # Cancel pending requests and any uncompleted transactions if listing is suspended/removed
        if action in ("Suspend", "Remove"):
            conn.execute(
                """
                UPDATE bookloop_requests
                SET status = 'Cancelled', updated_at = ?
                WHERE (listing_id = ? OR offered_listing_id = ?) AND status = 'Pending'
                """,
                (now, listing_id, listing_id),
            )
            open_txs = conn.execute(
                """
                SELECT transaction_id, request_id, listing_id, offered_listing_id
                FROM bookloop_transactions
                WHERE (listing_id = ? OR offered_listing_id = ?)
                  AND status IN ('Accepted', 'Awaiting Buyer Confirmation', 'Awaiting Seller Confirmation')
                """,
                (listing_id, listing_id),
            ).fetchall()
            for tx in open_txs:
                conn.execute(
                    """
                    UPDATE bookloop_transactions
                    SET status = 'Cancelled', cancelled_by = ?, cancellation_reason = ?, updated_at = ?
                    WHERE transaction_id = ?
                    """,
                    (admin_username, f"Moderated ({action}): {cleaned_reason}", now, tx["transaction_id"]),
                )
                conn.execute(
                    "UPDATE bookloop_requests SET status = 'Cancelled', updated_at = ? WHERE request_id = ?",
                    (now, tx["request_id"]),
                )
                other_id = (
                    tx["offered_listing_id"]
                    if tx["listing_id"] == listing_id
                    else tx["listing_id"]
                )
                if other_id:
                    conn.execute(
                        "UPDATE bookloop_listings SET status = 'Active', updated_at = ? WHERE listing_id = ? AND status = 'Reserved'",
                        (now, other_id),
                    )

        conn.execute(
            """
            INSERT INTO bookloop_moderation_logs (
                mod_id, admin_username, target_type, target_id, action, reason, created_at
            )
            VALUES (?, ?, 'listing', ?, ?, ?, ?)
            """,
            (_new_id("BM"), admin_username, listing_id, action, cleaned_reason, now),
        )
        conn.commit()
        return True, f"Listing {listing_id} updated to '{new_status}'."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Moderation failed: {exc}"
    finally:
        conn.close()


def admin_resolve_report(report_id, admin_username, resolution_status, notes="", also_suspend_listing=False):
    """Resolve a member report (Reviewed, Upheld, Dismissed) and optionally suspend its listing."""
    if resolution_status not in ("Reviewed", "Upheld", "Dismissed"):
        return False, "Invalid report resolution status."
    ok_n, cleaned_notes = _normalize_optional_text(notes, "Resolution notes", 400)
    if not ok_n:
        return False, cleaned_notes

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        report = conn.execute(
            "SELECT * FROM bookloop_reports WHERE report_id = ?",
            (report_id,),
        ).fetchone()
        if report is None:
            conn.rollback()
            return False, "Report not found."

        conn.execute(
            """
            UPDATE bookloop_reports
            SET status = ?, reviewed_at = ?, reviewed_by = ?, resolution_notes = ?
            WHERE report_id = ?
            """,
            (resolution_status, now, admin_username, cleaned_notes or None, report_id),
        )

        if also_suspend_listing and report["listing_id"]:
            conn.execute(
                """
                UPDATE bookloop_listings
                SET status = 'Suspended', updated_at = ?
                WHERE listing_id = ? AND status NOT IN ('Completed', 'Removed')
                """,
                (now, report["listing_id"]),
            )
            conn.execute(
                """
                INSERT INTO bookloop_moderation_logs (
                    mod_id, admin_username, target_type, target_id, action, reason, created_at
                )
                VALUES (?, ?, 'listing', ?, 'Suspend', ?, ?)
                """,
                (
                    _new_id("BM"),
                    admin_username,
                    report["listing_id"],
                    f"Suspended following report {report_id}: {cleaned_notes or report['reason']}",
                    now,
                ),
            )

        conn.execute(
            """
            INSERT INTO bookloop_moderation_logs (
                mod_id, admin_username, target_type, target_id, action, reason, created_at
            )
            VALUES (?, ?, 'report', ?, ?, ?, ?)
            """,
            (
                _new_id("BM"),
                admin_username,
                report_id,
                f"Report {resolution_status}",
                cleaned_notes or report["reason"],
                now,
            ),
        )
        conn.commit()
        return True, f"Report {report_id} marked as '{resolution_status}'."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Failed to resolve report: {exc}"
    finally:
        conn.close()


def admin_suspend_all_member_listings(member_id, admin_username, reason=""):
    """Suspend all active/paused listings for a reported member with audit trail."""
    ok_r, cleaned_reason = _normalize_optional_text(reason, "Suspension reason", 300)
    if not ok_r:
        return False, cleaned_reason
    cleaned_reason = cleaned_reason or "Listings suspended pending moderator review."

    conn = connect_db()
    now = _now_iso()
    try:
        conn.execute("BEGIN IMMEDIATE")
        res = conn.execute(
            """
            UPDATE bookloop_listings
            SET status = 'Suspended', updated_at = ?
            WHERE owner_member_id = ? AND status IN ('Active', 'Paused')
            """,
            (now, member_id),
        )
        conn.execute(
            """
            INSERT INTO bookloop_moderation_logs (
                mod_id, admin_username, target_type, target_id, action, reason, created_at
            )
            VALUES (?, ?, 'member', ?, 'Suspend Active Listings', ?, ?)
            """,
            (_new_id("BM"), admin_username, member_id, cleaned_reason, now),
        )
        conn.commit()
        return True, f"Suspended {res.rowcount} active listing(s) for member {member_id}."
    except sqlite3.Error as exc:
        conn.rollback()
        return False, f"Failed to suspend member listings: {exc}"
    finally:
        conn.close()
