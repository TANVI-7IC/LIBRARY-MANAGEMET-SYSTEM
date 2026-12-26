import hashlib
import logging
import os
import re
import sqlite3
import threading
import uuid
from collections import OrderedDict
from datetime import datetime

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

from werkzeug.utils import secure_filename

from modules.book_covers import (
    delete_local_cover_file,
    fetch_and_cache_book_cover,
    save_uploaded_cover,
)
from modules.database_management import DB_PATH, connect_db

logger = logging.getLogger(__name__)

_PAGE_RENDER_CACHE = OrderedDict()
_PAGE_CACHE_LOCK = threading.Lock()
_MAX_RENDER_CACHE_ITEMS = 48
_MAX_RENDER_CACHE_BYTES = 3 * 1024 * 1024
_RENDER_SEMAPHORE = threading.BoundedSemaphore(4)
_MAX_RENDER_PIXEL_EDGE = 2200
_MIN_RENDER_SCALE = 1.0
_MAX_RENDER_SCALE = 2.2
_DEFAULT_RENDER_SCALE = 1.5


# ==========================================
# E-BOOK STORAGE CONFIGURATION
# ==========================================

EBOOK_STORAGE = os.path.join(
    os.path.dirname(DB_PATH),
    "DigitalBooks"
)

MAX_PDF_SIZE = 25 * 1024 * 1024  # 25 MB

_EBOOK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_SORT_CLAUSES = {
    "featured": "d.is_featured DESC, d.title COLLATE NOCASE ASC, d.ebook_id ASC",
    "newest": "d.uploaded_at DESC, d.ebook_id DESC",
    "title": "d.title COLLATE NOCASE ASC, d.ebook_id ASC",
    "most_read": "read_count DESC, d.is_featured DESC, d.title COLLATE NOCASE ASC",
}


# ==========================================
# SCHEMA & SAFE ADDITIVE MIGRATIONS
# ==========================================

def _column_exists(cursor, table_name, column_name):
    rows = cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(row[1] == column_name for row in rows)


def initialize_ebook_database():

    connection = connect_db()

    try:
        cursor = connection.cursor()

        # ==========================================
        # DIGITAL BOOK CATALOGUE
        # ==========================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS digital_books (
                ebook_id TEXT PRIMARY KEY,

                title TEXT NOT NULL,
                author TEXT NOT NULL,
                category TEXT NOT NULL,
                genre TEXT,
                description TEXT,

                publisher TEXT,
                publication_year INTEGER,
                language TEXT DEFAULT 'English',
                isbn TEXT,

                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL UNIQUE,
                file_size INTEGER NOT NULL,
                sha256 TEXT NOT NULL,

                uploaded_by TEXT NOT NULL,
                uploaded_role TEXT NOT NULL,
                uploaded_at TEXT NOT NULL,

                approval_status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK(approval_status IN (
                        'Pending',
                        'Approved',
                        'Rejected'
                    )),

                reviewed_by TEXT,
                reviewed_at TEXT,
                rejection_reason TEXT,

                download_allowed INTEGER NOT NULL DEFAULT 0
                    CHECK(download_allowed IN (0, 1)),

                is_featured INTEGER NOT NULL DEFAULT 0
                    CHECK(is_featured IN (0, 1))
            )
        """)

        # Safe idempotent column additions for Phase 2+
        additive_columns = (
            ("cover_image", "TEXT DEFAULT ''"),
            ("cover_source", "TEXT DEFAULT ''"),
            ("is_published", "INTEGER NOT NULL DEFAULT 1"),
            ("page_count", "INTEGER DEFAULT 0"),
            ("updated_at", "TEXT"),
        )
        for col_name, col_def in additive_columns:
            if not _column_exists(cursor, "digital_books", col_name):
                cursor.execute(
                    f"ALTER TABLE digital_books ADD COLUMN {col_name} {col_def}"
                )

        # ==========================================
        # READING HISTORY (REUSED IN PHASE 3+)
        # ==========================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ebook_reading_history (
                reading_id INTEGER PRIMARY KEY AUTOINCREMENT,

                ebook_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_role TEXT NOT NULL,

                first_opened_at TEXT NOT NULL,
                last_opened_at TEXT NOT NULL,

                reading_sessions INTEGER NOT NULL DEFAULT 1,
                current_page INTEGER NOT NULL DEFAULT 1,
                completion_percentage REAL NOT NULL DEFAULT 0,

                completed_at TEXT,

                UNIQUE(ebook_id, user_id),

                FOREIGN KEY(ebook_id)
                    REFERENCES digital_books(ebook_id)
                    ON DELETE CASCADE
            )
        """)

        # ==========================================
        # PAGE BOOKMARKS (PHASE 3 READER)
        # ==========================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ebook_bookmarks (
                bookmark_id INTEGER PRIMARY KEY AUTOINCREMENT,

                ebook_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                page_number INTEGER NOT NULL CHECK(page_number >= 1),
                label TEXT DEFAULT '',
                note TEXT DEFAULT '',
                created_at TEXT NOT NULL,

                UNIQUE(ebook_id, user_id, page_number),

                FOREIGN KEY(ebook_id)
                    REFERENCES digital_books(ebook_id)
                    ON DELETE CASCADE
            )
        """)

        # ==========================================
        # DOWNLOAD HISTORY
        # ==========================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ebook_downloads (
                download_id INTEGER PRIMARY KEY AUTOINCREMENT,

                ebook_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_role TEXT NOT NULL,
                downloaded_at TEXT NOT NULL,

                FOREIGN KEY(ebook_id)
                    REFERENCES digital_books(ebook_id)
                    ON DELETE CASCADE
            )
        """)

        # ==========================================
        # PERSONAL BOOKSHELF (SAVED E-BOOKS)
        # ==========================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ebook_bookshelf (
                shelf_id INTEGER PRIMARY KEY AUTOINCREMENT,

                ebook_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_role TEXT NOT NULL,
                saved_at TEXT NOT NULL,

                UNIQUE(ebook_id, user_id),

                FOREIGN KEY(ebook_id)
                    REFERENCES digital_books(ebook_id)
                    ON DELETE CASCADE
            )
        """)

        # ==========================================
        # PERFORMANCE INDEXES
        # ==========================================

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_approval
            ON digital_books(approval_status)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_published
            ON digital_books(approval_status, is_published)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_category
            ON digital_books(category, genre)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_title
            ON digital_books(title)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_author
            ON digital_books(author)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_reading_user
            ON ebook_reading_history(user_id, last_opened_at)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_download_user
            ON ebook_downloads(user_id, downloaded_at)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_bookshelf_user
            ON ebook_bookshelf(user_id, saved_at)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_bookmarks_user
            ON ebook_bookmarks(user_id, ebook_id, page_number)
        """)

        connection.commit()

        return True, "E-Book database initialized successfully."

    except sqlite3.Error as error:

        connection.rollback()

        return False, f"E-Book database initialization failed: {error}"

    finally:
        connection.close()


# ==========================================
# TEXT & ID VALIDATION
# ==========================================

def validate_ebook_id(ebook_id):
    if not isinstance(ebook_id, str):
        return False, None
    cleaned = ebook_id.strip()
    if not cleaned or not _EBOOK_ID_RE.match(cleaned):
        return False, None
    return True, cleaned


def validate_ebook_text(value, field_name, max_length):

    if not isinstance(value, str):
        return False, f"Invalid {field_name}."

    value = " ".join(value.split())

    if not value:
        return False, f"{field_name} is required."

    if len(value) > max_length:
        return False, f"{field_name} cannot exceed {max_length} characters."

    return True, value


def _validate_ebook_metadata(metadata):
    """Validate and normalize required and optional digital book metadata."""
    if not isinstance(metadata, dict):
        return False, "Invalid book information.", None

    validated = {}

    for field, max_length in (
        ("title", 200),
        ("author", 150),
        ("category", 80),
    ):
        valid, result = validate_ebook_text(
            metadata.get(field, ""),
            field.title(),
            max_length,
        )
        if not valid:
            return False, result, None
        validated[field] = result

    for field, max_length in (
        ("genre", 80),
        ("description", 2000),
        ("publisher", 150),
        ("language", 50),
        ("isbn", 30),
    ):
        value = metadata.get(field, "")
        if value is None:
            value = ""
        if not isinstance(value, str):
            return False, f"Invalid {field}.", None
        value = value.strip()
        if len(value) > max_length:
            return False, f"{field.title()} cannot exceed {max_length} characters.", None
        validated[field] = value or None

    year_value = metadata.get("publication_year", "")
    if year_value in (None, ""):
        publication_year = None
    else:
        try:
            publication_year = int(year_value)
            if not 1000 <= publication_year <= 2100:
                raise ValueError
        except (ValueError, TypeError):
            return False, "Enter a valid publication year.", None

    return True, validated, publication_year


# ==========================================
# SECURE PDF UPLOAD (WITH OPTIONAL COVER)
# ==========================================

def upload_digital_book(
    uploaded_file,
    metadata,
    username,
    role,
    cover_file=None,
    auto_fetch_cover=False,
):

    if role not in ("Admin", "Librarian"):
        return False, "You are not authorised to upload digital books.", None

    if not username or not isinstance(username, str):
        return False, "Invalid uploader account.", None

    if uploaded_file is None or not uploaded_file.filename:
        return False, "Please select a PDF file.", None

    if not isinstance(metadata, dict):
        return False, "Invalid book information.", None

    original_filename = secure_filename(uploaded_file.filename)

    if not original_filename or not original_filename.lower().endswith(".pdf"):
        return False, "Only PDF files are allowed.", None

    valid_meta, validated, publication_year = _validate_ebook_metadata(metadata)
    if not valid_meta:
        return False, validated, None

    # Read with a strict size limit.
    try:
        pdf_data = uploaded_file.stream.read(MAX_PDF_SIZE + 1)

    except Exception:
        return False, "Could not read the uploaded file.", None

    if not pdf_data:
        return False, "The uploaded PDF is empty.", None

    if len(pdf_data) > MAX_PDF_SIZE:
        return False, "PDF size cannot exceed 25 MB.", None

    # Validate PDF signature within the first 1024 bytes.
    if b"%PDF-" not in pdf_data[:1024]:
        return False, "The uploaded file is not a valid PDF.", None

    # Validate PDF structure and extract page count cleanly via PyMuPDF.
    detected_page_count = 0
    doc = None
    try:
        doc = fitz.open(stream=pdf_data, filetype="pdf")
        if doc.needs_pass:
            return False, "Encrypted or password-protected PDFs are not supported.", None
        detected_page_count = int(doc.page_count or 0)
        if detected_page_count < 1:
            return False, "The uploaded PDF contains no readable pages.", None
    except Exception:
        return False, "The uploaded file could not be opened as a valid PDF.", None
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass

    file_hash = hashlib.sha256(pdf_data).hexdigest()

    ebook_id = "EB" + uuid.uuid4().hex[:12].upper()
    stored_filename = ebook_id + ".pdf"

    # Validate and save optional cover image before committing PDF or DB row.
    cover_image = ""
    cover_source = ""
    if cover_file is not None and getattr(cover_file, "filename", ""):
        cover_ok, cover_res = save_uploaded_cover(cover_file, ebook_id)
        if not cover_ok:
            return False, cover_res, None
        cover_image = cover_res
        cover_source = "manual"
    elif auto_fetch_cover:
        try:
            fetched_path, fetched_source = fetch_and_cache_book_cover(
                ebook_id,
                validated["title"],
                validated["author"],
                validated.get("isbn"),
            )
            if fetched_path:
                cover_image = fetched_path
                cover_source = fetched_source or "auto"
        except Exception:
            cover_image = ""
            cover_source = ""

    os.makedirs(EBOOK_STORAGE, exist_ok=True)

    file_path = os.path.join(EBOOK_STORAGE, stored_filename)

    connection = None
    file_created = False
    now_iso = datetime.now().isoformat(timespec="seconds")

    try:
        # Exclusive creation prevents accidental file replacement.
        with open(file_path, "xb") as pdf_file:
            pdf_file.write(pdf_data)

        file_created = True

        connection = connect_db()

        connection.execute("""
            INSERT INTO digital_books (
                ebook_id,
                title,
                author,
                category,
                genre,
                description,
                publisher,
                publication_year,
                language,
                isbn,
                original_filename,
                stored_filename,
                file_size,
                sha256,
                uploaded_by,
                uploaded_role,
                uploaded_at,
                approval_status,
                download_allowed,
                cover_image,
                cover_source,
                is_published,
                page_count,
                updated_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                'Pending', 0, ?, ?, 1, ?, ?
            )
        """, (
            ebook_id,
            validated["title"],
            validated["author"],
            validated["category"],
            validated["genre"],
            validated["description"],
            validated["publisher"],
            publication_year,
            validated["language"],
            validated["isbn"],
            original_filename,
            stored_filename,
            len(pdf_data),
            file_hash,
            username,
            role,
            now_iso,
            cover_image,
            cover_source,
            detected_page_count,
            now_iso,
        ))

        connection.commit()

        return (
            True,
            "Digital book uploaded successfully and is awaiting Admin approval.",
            ebook_id
        )

    except (sqlite3.Error, OSError) as error:

        if connection:
            connection.rollback()

        if file_created and os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass

        if cover_image and cover_source == "manual":
            delete_local_cover_file(cover_image)

        return False, f"Digital book upload failed: {error}", None

    finally:
        if connection:
            connection.close()


# ==========================================
# ADMIN: VIEW PENDING AND ALL UPLOADS
# ==========================================

def get_ebook_admin_summary():
    """Return overall submission, publication, and featured counts for the Admin panel."""
    connection = connect_db()
    try:
        row = connection.execute("""
            SELECT
                COUNT(*) AS total,
                COALESCE(SUM(CASE WHEN approval_status = 'Pending' THEN 1 ELSE 0 END), 0) AS pending,
                COALESCE(SUM(CASE WHEN approval_status = 'Approved' THEN 1 ELSE 0 END), 0) AS approved,
                COALESCE(SUM(CASE WHEN approval_status = 'Rejected' THEN 1 ELSE 0 END), 0) AS rejected,
                COALESCE(SUM(CASE WHEN approval_status = 'Approved' AND COALESCE(is_published, 1) = 1 THEN 1 ELSE 0 END), 0) AS published,
                COALESCE(SUM(CASE WHEN approval_status = 'Approved' AND COALESCE(is_published, 1) = 0 THEN 1 ELSE 0 END), 0) AS unpublished,
                COALESCE(SUM(CASE WHEN approval_status = 'Approved' AND COALESCE(is_featured, 0) = 1 THEN 1 ELSE 0 END), 0) AS featured
            FROM digital_books
        """).fetchone()
        return dict(row) if row is not None else {
            "total": 0,
            "pending": 0,
            "approved": 0,
            "rejected": 0,
            "published": 0,
            "unpublished": 0,
            "featured": 0,
        }
    finally:
        connection.close()


def get_ebook_submission_categories():
    """Return sorted distinct categories across all submitted digital books."""
    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT DISTINCT category
            FROM digital_books
            WHERE TRIM(COALESCE(category, '')) != ''
            ORDER BY category COLLATE NOCASE ASC
        """).fetchall()
        return [row["category"] for row in rows]
    finally:
        connection.close()


def get_ebook_submissions(
    search="",
    approval_status="",
    publish_status="",
    category="",
    featured_filter="",
):
    """Return digital book submissions for Admin management with optional search and filters."""
    connection = connect_db()

    try:
        query = """
            SELECT
                ebook_id,
                title,
                author,
                category,
                genre,
                description,
                publisher,
                publication_year,
                language,
                isbn,
                uploaded_by,
                uploaded_role,
                uploaded_at,
                updated_at,
                approval_status,
                rejection_reason,
                file_size,
                download_allowed,
                COALESCE(cover_image, '') AS cover_image,
                COALESCE(cover_source, '') AS cover_source,
                COALESCE(is_published, 1) AS is_published,
                COALESCE(is_featured, 0) AS is_featured,
                COALESCE(page_count, 0) AS page_count
            FROM digital_books
            WHERE 1=1
        """
        parameters = []

        if search and isinstance(search, str) and search.strip():
            query += """
                AND (
                    title LIKE ?
                    OR author LIKE ?
                    OR category LIKE ?
                    OR COALESCE(genre, '') LIKE ?
                    OR COALESCE(isbn, '') LIKE ?
                )
            """
            term = "%" + search.strip() + "%"
            parameters.extend([term, term, term, term, term])

        if approval_status in ("Pending", "Approved", "Rejected"):
            query += " AND approval_status = ?"
            parameters.append(approval_status)

        if publish_status == "published":
            query += " AND approval_status = 'Approved' AND COALESCE(is_published, 1) = 1"
        elif publish_status == "unpublished":
            query += " AND approval_status = 'Approved' AND COALESCE(is_published, 1) = 0"

        if category and isinstance(category, str) and category.strip():
            query += " AND category = ?"
            parameters.append(category.strip())

        if featured_filter == "featured":
            query += " AND COALESCE(is_featured, 0) = 1"
        elif featured_filter == "standard":
            query += " AND COALESCE(is_featured, 0) = 0"

        query += " ORDER BY uploaded_at DESC, ebook_id DESC"

        rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    finally:
        connection.close()


# ==========================================
# ADMIN: APPROVE OR REJECT A DIGITAL BOOK
# ==========================================

def review_digital_book(
    ebook_id,
    reviewer,
    reviewer_role,
    decision,
    rejection_reason=None,
    download_allowed=False
):

    if reviewer_role != "Admin":
        return False, "Only Admin can approve or reject digital books."

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID."

    if not isinstance(reviewer, str) or not reviewer.strip():
        return False, "Invalid reviewer account."

    if decision not in ("Approved", "Rejected"):
        return False, "Invalid review decision."

    if decision == "Rejected":
        if not isinstance(rejection_reason, str) or not rejection_reason.strip():
            return False, "Please provide a rejection reason."

        if len(rejection_reason.strip()) > 500:
            return False, "Rejection reason cannot exceed 500 characters."

    connection = connect_db()

    try:
        cursor = connection.cursor()

        existing = cursor.execute("""
            SELECT approval_status
            FROM digital_books
            WHERE ebook_id = ?
        """, (cleaned_id,)).fetchone()

        if existing is None:
            return False, "Digital book not found."

        if existing["approval_status"] != "Pending":
            return False, "This submission has already been reviewed."

        permission = 1 if decision == "Approved" and download_allowed else 0
        now_iso = datetime.now().isoformat(timespec="seconds")

        cursor.execute("""
            UPDATE digital_books
            SET
                approval_status = ?,
                reviewed_by = ?,
                reviewed_at = ?,
                rejection_reason = ?,
                download_allowed = ?,
                updated_at = ?
            WHERE ebook_id = ?
              AND approval_status = 'Pending'
        """, (
            decision,
            reviewer.strip(),
            now_iso,
            rejection_reason.strip() if decision == "Rejected" else None,
            permission,
            now_iso,
            cleaned_id,
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return False, "The submission could not be updated."

        connection.commit()

        return True, f"Digital book {decision.lower()} successfully."

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Review failed: {error}"

    finally:
        connection.close()


def get_approved_ebook_file(ebook_id):

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return None, None

    connection = connect_db()

    try:
        book = connection.execute("""
            SELECT ebook_id, title, author, category,
                   original_filename, stored_filename, sha256,
                   approval_status, COALESCE(is_published, 1) AS is_published,
                   download_allowed, COALESCE(page_count, 0) AS page_count
            FROM digital_books
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
              AND COALESCE(is_published, 1) = 1
        """, (cleaned_id,)).fetchone()

    except sqlite3.Error:
        return None, None

    finally:
        connection.close()

    if book is None:
        return None, None

    stored_filename = book["stored_filename"]

    if not stored_filename:
        return None, None

    if os.path.basename(stored_filename) != stored_filename:
        return None, None

    if not stored_filename.lower().endswith(".pdf"):
        return None, None

    storage_directory = os.path.realpath(EBOOK_STORAGE)
    file_path = os.path.realpath(
        os.path.join(storage_directory, stored_filename)
    )

    if os.path.commonpath([storage_directory, file_path]) != storage_directory:
        return None, None

    if not os.path.isfile(file_path):
        return None, None

    return book, file_path


# ==========================================
# ADMIN: UPDATE E-BOOK DOWNLOAD PERMISSION
# ==========================================

def update_ebook_download_permission(ebook_id, allowed, reviewer_role):

    if reviewer_role != "Admin":
        return False, "Only Admin can change download permissions."

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID."

    connection = connect_db()

    try:
        cursor = connection.cursor()
        now_iso = datetime.now().isoformat(timespec="seconds")

        cursor.execute("""
            UPDATE digital_books
            SET download_allowed = ?,
                updated_at = ?
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
        """, (
            1 if allowed else 0,
            now_iso,
            cleaned_id,
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return False, "Approved digital book not found."

        connection.commit()

        message = (
            "Book downloads enabled successfully."
            if allowed else
            "Book downloads disabled successfully."
        )

        return True, message

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Permission update failed: {error}"

    finally:
        connection.close()


# ==========================================
# ADMIN: EDIT METADATA, COVER, PUBLISH & FEATURED
# ==========================================

def get_ebook_for_admin_edit(ebook_id):
    """Return safe E-Book metadata for the Admin edit form without filesystem paths."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return None

    connection = connect_db()
    try:
        row = connection.execute("""
            SELECT
                ebook_id,
                title,
                author,
                category,
                COALESCE(genre, '') AS genre,
                COALESCE(description, '') AS description,
                COALESCE(publisher, '') AS publisher,
                publication_year,
                COALESCE(language, 'English') AS language,
                COALESCE(isbn, '') AS isbn,
                uploaded_by,
                uploaded_role,
                uploaded_at,
                updated_at,
                approval_status,
                rejection_reason,
                file_size,
                download_allowed,
                COALESCE(cover_image, '') AS cover_image,
                COALESCE(cover_source, '') AS cover_source,
                COALESCE(is_published, 1) AS is_published,
                COALESCE(is_featured, 0) AS is_featured,
                COALESCE(page_count, 0) AS page_count
            FROM digital_books
            WHERE ebook_id = ?
        """, (cleaned_id,)).fetchone()
        return dict(row) if row is not None else None
    finally:
        connection.close()


def update_ebook_metadata(
    ebook_id,
    metadata,
    reviewer_role,
    cover_file=None,
    remove_cover=False,
):
    """Update E-Book metadata and optionally replace or remove its cover image."""
    if reviewer_role != "Admin":
        return False, "Only Admin can edit digital book details."

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID."

    valid_meta, validated, publication_year = _validate_ebook_metadata(metadata)
    if not valid_meta:
        return False, validated

    connection = connect_db()
    new_uploaded_cover = None

    try:
        existing = connection.execute("""
            SELECT
                ebook_id,
                COALESCE(cover_image, '') AS cover_image,
                COALESCE(cover_source, '') AS cover_source
            FROM digital_books
            WHERE ebook_id = ?
        """, (cleaned_id,)).fetchone()

        if existing is None:
            return False, "Digital book not found."

        old_cover = existing["cover_image"] or ""
        next_cover_image = old_cover
        next_cover_source = existing["cover_source"] or ""

        has_new_cover = (
            cover_file is not None
            and bool(getattr(cover_file, "filename", ""))
        )

        if has_new_cover:
            cover_ok, cover_result = save_uploaded_cover(
                cover_file,
                cleaned_id,
                previous_cover=None,
            )
            if not cover_ok:
                return False, cover_result
            new_uploaded_cover = cover_result
            next_cover_image = cover_result
            next_cover_source = "upload"
        elif remove_cover:
            next_cover_image = ""
            next_cover_source = ""

        now_iso = datetime.now().isoformat(timespec="seconds")

        cursor = connection.cursor()
        cursor.execute("""
            UPDATE digital_books
            SET
                title = ?,
                author = ?,
                category = ?,
                genre = ?,
                description = ?,
                publisher = ?,
                publication_year = ?,
                language = ?,
                isbn = ?,
                cover_image = ?,
                cover_source = ?,
                updated_at = ?
            WHERE ebook_id = ?
        """, (
            validated["title"],
            validated["author"],
            validated["category"],
            validated["genre"],
            validated["description"],
            validated["publisher"],
            publication_year,
            validated["language"] or "English",
            validated["isbn"],
            next_cover_image,
            next_cover_source,
            now_iso,
            cleaned_id,
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            if new_uploaded_cover:
                delete_local_cover_file(new_uploaded_cover)
            return False, "Digital book could not be updated."

        connection.commit()

        if old_cover and old_cover != next_cover_image:
            delete_local_cover_file(old_cover)

        return True, "E-Book details updated successfully."

    except sqlite3.Error as error:
        connection.rollback()
        if new_uploaded_cover:
            delete_local_cover_file(new_uploaded_cover)
        return False, f"Failed to update E-Book details: {error}"

    finally:
        connection.close()


def update_ebook_publish_status(ebook_id, published, reviewer_role):
    """Publish or unpublish an approved E-Book without altering approval_status or permissions."""
    if reviewer_role != "Admin":
        return False, "Only Admin can change publication status."

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID."

    connection = connect_db()
    try:
        existing = connection.execute("""
            SELECT approval_status
            FROM digital_books
            WHERE ebook_id = ?
        """, (cleaned_id,)).fetchone()

        if existing is None:
            return False, "Digital book not found."

        if existing["approval_status"] != "Approved":
            return False, "Only approved E-Books can be published or unpublished."

        now_iso = datetime.now().isoformat(timespec="seconds")
        cursor = connection.cursor()
        cursor.execute("""
            UPDATE digital_books
            SET is_published = ?,
                updated_at = ?
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
        """, (
            1 if published else 0,
            now_iso,
            cleaned_id,
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return False, "Publication status could not be updated."

        connection.commit()
        return True, (
            "E-Book published to the digital catalogue."
            if published
            else "E-Book unpublished and hidden from member views."
        )

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Publication update failed: {error}"

    finally:
        connection.close()


def update_ebook_featured_status(ebook_id, featured, reviewer_role):
    """Toggle featured status for an approved E-Book without bypassing publish visibility."""
    if reviewer_role != "Admin":
        return False, "Only Admin can update featured status."

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID."

    connection = connect_db()
    try:
        existing = connection.execute("""
            SELECT approval_status
            FROM digital_books
            WHERE ebook_id = ?
        """, (cleaned_id,)).fetchone()

        if existing is None:
            return False, "Digital book not found."

        if featured and existing["approval_status"] != "Approved":
            return False, "Only approved E-Books can be marked as featured."

        now_iso = datetime.now().isoformat(timespec="seconds")
        cursor = connection.cursor()
        cursor.execute("""
            UPDATE digital_books
            SET is_featured = ?,
                updated_at = ?
            WHERE ebook_id = ?
        """, (
            1 if featured else 0,
            now_iso,
            cleaned_id,
        ))

        if cursor.rowcount != 1:
            connection.rollback()
            return False, "Featured status could not be updated."

        connection.commit()
        return True, (
            "E-Book marked as featured."
            if featured
            else "E-Book removed from featured highlights."
        )

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Featured update failed: {error}"

    finally:
        connection.close()


# ==========================================
# CATALOGUE, DETAILS, BOOKSHELF & LOGGING
# ==========================================

def get_approved_ebook_categories():
    """Return sorted distinct categories from approved & published digital books."""
    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT DISTINCT category
            FROM digital_books
            WHERE approval_status = 'Approved'
              AND COALESCE(is_published, 1) = 1
              AND TRIM(COALESCE(category, '')) != ''
            ORDER BY category COLLATE NOCASE ASC
        """).fetchall()
        return [row["category"] for row in rows]
    finally:
        connection.close()


def get_approved_ebooks(
    search="",
    category="",
    download_filter="",
    featured_only=False,
    sort_by="featured",
    user_id=None,
):
    """Return approved & published E-Books with optional search, filters, sorting, and user shelf state."""
    connection = connect_db()

    try:
        clean_user = (
            user_id.strip() if isinstance(user_id, str) and user_id.strip() else ""
        )

        query = """
            SELECT
                d.ebook_id,
                d.title,
                d.author,
                d.category,
                d.genre,
                d.description,
                d.publisher,
                d.publication_year,
                d.language,
                d.isbn,
                d.file_size,
                d.uploaded_at,
                d.download_allowed,
                d.is_featured,
                COALESCE(d.cover_image, '') AS cover_image,
                COALESCE(d.cover_source, '') AS cover_source,
                COALESCE(d.page_count, 0) AS page_count,
                COALESCE(rs.total_sessions, 0) AS read_count
            FROM digital_books d
            LEFT JOIN (
                SELECT ebook_id, SUM(reading_sessions) AS total_sessions
                FROM ebook_reading_history
                GROUP BY ebook_id
            ) rs ON rs.ebook_id = d.ebook_id
            WHERE d.approval_status = 'Approved'
              AND COALESCE(d.is_published, 1) = 1
        """

        parameters = []

        if search and isinstance(search, str) and search.strip():
            query += """
                AND (
                    d.title LIKE ?
                    OR d.author LIKE ?
                    OR d.category LIKE ?
                    OR COALESCE(d.genre, '') LIKE ?
                    OR COALESCE(d.description, '') LIKE ?
                    OR COALESCE(d.isbn, '') LIKE ?
                )
            """
            term = "%" + search.strip() + "%"
            parameters.extend([term, term, term, term, term, term])

        if category and isinstance(category, str) and category.strip():
            query += " AND d.category = ?"
            parameters.append(category.strip())

        if download_filter == "allowed":
            query += " AND d.download_allowed = 1"
        elif download_filter == "restricted":
            query += " AND d.download_allowed = 0"

        if featured_only:
            query += " AND d.is_featured = 1"

        order_clause = _SORT_CLAUSES.get(sort_by, _SORT_CLAUSES["featured"])
        query += f" ORDER BY {order_clause}"

        rows = connection.execute(query, parameters).fetchall()
        results = [dict(row) for row in rows]

        saved_ids = set()
        progress_map = {}
        if clean_user and results:
            shelf_rows = connection.execute(
                "SELECT ebook_id FROM ebook_bookshelf WHERE user_id = ?",
                (clean_user,),
            ).fetchall()
            saved_ids = {r["ebook_id"] for r in shelf_rows}

            history_rows = connection.execute("""
                SELECT ebook_id, current_page, completion_percentage, last_opened_at
                FROM ebook_reading_history
                WHERE user_id = ?
            """, (clean_user,)).fetchall()
            progress_map = {
                r["ebook_id"]: dict(r) for r in history_rows
            }

        for item in results:
            eid = item["ebook_id"]
            item["is_saved"] = eid in saved_ids
            item["reading_progress"] = progress_map.get(eid)

        return results

    finally:
        connection.close()


def get_approved_ebook_detail(ebook_id, user_id=None):
    """Return safe public metadata, shelf state, and actual reading progress for an approved & published book."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return None

    connection = connect_db()
    try:
        row = connection.execute("""
            SELECT
                ebook_id,
                title,
                author,
                category,
                genre,
                description,
                publisher,
                publication_year,
                language,
                isbn,
                file_size,
                uploaded_at,
                download_allowed,
                is_featured,
                COALESCE(cover_image, '') AS cover_image,
                COALESCE(cover_source, '') AS cover_source,
                COALESCE(page_count, 0) AS page_count
            FROM digital_books
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
              AND COALESCE(is_published, 1) = 1
        """, (cleaned_id,)).fetchone()

        if row is None:
            return None

        book = dict(row)
        book["is_saved"] = False
        book["reading_progress"] = None

        if isinstance(user_id, str) and user_id.strip():
            clean_user = user_id.strip()
            shelf_hit = connection.execute(
                """
                SELECT 1 FROM ebook_bookshelf
                WHERE ebook_id = ? AND user_id = ?
                """,
                (cleaned_id, clean_user),
            ).fetchone()
            book["is_saved"] = shelf_hit is not None

            progress_row = connection.execute(
                """
                SELECT current_page, completion_percentage, last_opened_at,
                       reading_sessions, completed_at
                FROM ebook_reading_history
                WHERE ebook_id = ? AND user_id = ?
                """,
                (cleaned_id, clean_user),
            ).fetchone()
            if progress_row is not None:
                book["reading_progress"] = dict(progress_row)

        return book

    finally:
        connection.close()


def toggle_ebook_bookshelf(ebook_id, user_id, user_role):
    """Save or remove an approved & published E-Book on the logged-in user's personal bookshelf."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid digital book ID.", False

    if not isinstance(user_id, str) or not user_id.strip():
        return False, "Authentication is required.", False

    clean_user = user_id.strip()
    clean_role = (user_role or "Member").strip() or "Member"

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")

        existing = connection.execute("""
            SELECT shelf_id
            FROM ebook_bookshelf
            WHERE ebook_id = ? AND user_id = ?
        """, (cleaned_id, clean_user)).fetchone()

        if existing is not None:
            row = connection.execute(
                "SELECT title, approval_status, COALESCE(is_published, 1) AS is_published FROM digital_books WHERE ebook_id = ?",
                (cleaned_id,),
            ).fetchone()
            display_title = (
                row["title"]
                if row and row["approval_status"] == "Approved" and int(row["is_published"] or 0) == 1
                else "the selected E-Book"
            )
            connection.execute(
                "DELETE FROM ebook_bookshelf WHERE shelf_id = ? AND user_id = ?",
                (existing["shelf_id"], clean_user),
            )
            connection.commit()
            msg = (
                f"Removed \"{display_title}\" from your bookshelf."
                if display_title != "the selected E-Book"
                else "Removed book from your bookshelf."
            )
            return True, msg, False

        book = connection.execute("""
            SELECT ebook_id, title
            FROM digital_books
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
              AND COALESCE(is_published, 1) = 1
        """, (cleaned_id,)).fetchone()

        if book is None:
            connection.rollback()
            return False, "This E-Book is unavailable or not published.", False

        connection.execute("""
            INSERT OR IGNORE INTO ebook_bookshelf (
                ebook_id, user_id, user_role, saved_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            cleaned_id,
            clean_user,
            clean_role,
            datetime.now().isoformat(timespec="seconds"),
        ))
        connection.commit()
        return True, f"Saved \"{book['title']}\" to your bookshelf.", True

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Could not update your bookshelf: {error}", False

    finally:
        connection.close()


def log_ebook_download(ebook_id, user_id, user_role):
    """Record a verified, authorized E-Book download in ebook_downloads."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id or not isinstance(user_id, str) or not user_id.strip():
        return False

    connection = connect_db()
    try:
        connection.execute("""
            INSERT INTO ebook_downloads (
                ebook_id, user_id, user_role, downloaded_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            cleaned_id,
            user_id.strip(),
            (user_role or "Member").strip() or "Member",
            datetime.now().isoformat(timespec="seconds"),
        ))
        connection.commit()
        return True
    except sqlite3.Error:
        connection.rollback()
        return False
    finally:
        connection.close()


# ==========================================
# PHASE 3: PYMUPDF READER, SEARCH, PROGRESS & BOOKMARKS
# ==========================================

def _compute_completion_pct(current_page, total_pages):
    if total_pages <= 0:
        return 0.0
    if current_page >= total_pages:
        return 100.0
    pct = round((current_page / total_pages) * 100.0, 2)
    return min(pct, 99.99)


def _persist_page_count(ebook_id, page_count):
    if page_count <= 0:
        return
    connection = connect_db()
    try:
        connection.execute(
            "UPDATE digital_books SET page_count = ? WHERE ebook_id = ? AND COALESCE(page_count, 0) != ?",
            (int(page_count), ebook_id, int(page_count)),
        )
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
    finally:
        connection.close()


def get_approved_ebook_for_reader(ebook_id):
    """Resolve an approved & published PDF cleanly and determine verified page count."""
    book, file_path = get_approved_ebook_file(ebook_id)
    if book is None or not file_path:
        return None, None, 0

    doc = None
    try:
        doc = fitz.open(file_path)
        if doc.needs_pass or int(doc.page_count or 0) < 1:
            return None, None, 0
        total_pages = int(doc.page_count)
    except Exception:
        logger.warning("Failed to open PDF for reader: ebook_id=%s", ebook_id)
        return None, None, 0
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass

    if int(book["page_count"] or 0) != total_pages:
        _persist_page_count(book["ebook_id"], total_pages)

    safe_book = {
        "ebook_id": book["ebook_id"],
        "title": book["title"],
        "author": book["author"],
        "category": book["category"],
        "download_allowed": int(book["download_allowed"] or 0),
        "total_pages": total_pages,
        "sha256": book["sha256"],
    }
    return safe_book, file_path, total_pages


def _clamp_render_scale(raw_scale):
    if raw_scale in (None, ""):
        return _DEFAULT_RENDER_SCALE
    try:
        val = float(raw_scale)
    except (TypeError, ValueError):
        return _DEFAULT_RENDER_SCALE
    if not (_MIN_RENDER_SCALE <= val <= _MAX_RENDER_SCALE):
        return max(_MIN_RENDER_SCALE, min(val, _MAX_RENDER_SCALE))
    return round(val, 2)


def render_ebook_page_image(ebook_id, page_number, dpi_scale=None):
    """Render a single PDF page to PNG bytes via PyMuPDF with bounded cache and dimensions."""
    try:
        if isinstance(page_number, bool):
            return False, "Invalid page number.", 0, 0
        page_num = int(page_number)
    except (TypeError, ValueError):
        return False, "Invalid page number.", 0, 0

    if page_num < 1:
        return False, "Page number out of range.", 0, 0

    book, file_path = get_approved_ebook_file(ebook_id)
    if book is None or not file_path:
        return False, "Book unavailable.", 0, 0

    scale = _clamp_render_scale(dpi_scale)
    cache_key = (book["ebook_id"], book["sha256"], page_num, scale)
    download_allowed = int(book["download_allowed"] or 0)

    with _PAGE_CACHE_LOCK:
        cached = _PAGE_RENDER_CACHE.get(cache_key)
        if cached is not None:
            _PAGE_RENDER_CACHE.move_to_end(cache_key)
            return True, cached, download_allowed, page_num

    acquired = _RENDER_SEMAPHORE.acquire(timeout=10)
    if not acquired:
        return False, "Reader is busy. Please retry.", 0, 0

    doc = None
    try:
        doc = fitz.open(file_path)
        if doc.needs_pass or doc.page_count < 1:
            return False, "PDF document could not be read.", 0, 0

        total_pages = int(doc.page_count)
        if page_num > total_pages:
            return False, "Page number out of range.", 0, 0

        page = doc.load_page(page_num - 1)
        rect = page.rect
        max_dim = max(float(rect.width), float(rect.height), 1.0)
        effective_scale = scale
        if max_dim * effective_scale > _MAX_RENDER_PIXEL_EDGE:
            effective_scale = _MAX_RENDER_PIXEL_EDGE / max_dim

        pix = page.get_pixmap(
            matrix=fitz.Matrix(effective_scale, effective_scale),
            alpha=False,
        )
        png_bytes = pix.tobytes("png")
    except Exception:
        logger.warning("PyMuPDF page render failed for ebook_id=%s page=%s", ebook_id, page_num)
        return False, "Failed to render page.", 0, 0
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
        _RENDER_SEMAPHORE.release()

    if len(png_bytes) <= _MAX_RENDER_CACHE_BYTES:
        with _PAGE_CACHE_LOCK:
            _PAGE_RENDER_CACHE[cache_key] = png_bytes
            _PAGE_RENDER_CACHE.move_to_end(cache_key)
            while len(_PAGE_RENDER_CACHE) > _MAX_RENDER_CACHE_ITEMS:
                _PAGE_RENDER_CACHE.popitem(last=False)

    return True, png_bytes, download_allowed, page_num


def search_ebook_text(ebook_id, query, max_results=40):
    """Search extracted text inside an approved & published PDF using PyMuPDF."""
    if not isinstance(query, str):
        return False, None, "Please enter a search term.", 400

    cleaned_query = " ".join(query.split())
    if not cleaned_query:
        return False, None, "Search query cannot be empty.", 400
    if len(cleaned_query) > 120:
        return False, None, "Search query cannot exceed 120 characters.", 400

    book, file_path = get_approved_ebook_file(ebook_id)
    if book is None or not file_path:
        return False, None, "Book unavailable.", 404

    pattern = re.compile(re.escape(cleaned_query), re.IGNORECASE)
    matches = []
    total_occurrences = 0
    extractable_chars = 0

    doc = None
    try:
        doc = fitz.open(file_path)
        if doc.needs_pass or doc.page_count < 1:
            return False, None, "Unable to search this PDF.", 400

        for idx in range(doc.page_count):
            page_text = doc.load_page(idx).get_text("text") or ""
            normalized = " ".join(page_text.split())
            extractable_chars += len(normalized)
            if not normalized:
                continue

            found = list(pattern.finditer(normalized))
            if not found:
                continue

            total_occurrences += len(found)
            if len(matches) < max_results:
                first_hit = found[0]
                start = max(0, first_hit.start() - 55)
                end = min(len(normalized), first_hit.end() + 75)
                prefix = ("..." if start > 0 else "") + normalized[start:first_hit.start()]
                matched_text = normalized[first_hit.start():first_hit.end()]
                suffix = normalized[first_hit.end():end] + ("..." if end < len(normalized) else "")
                matches.append(
                    {
                        "page": idx + 1,
                        "count": len(found),
                        "prefix": prefix,
                        "match": matched_text,
                        "suffix": suffix,
                    }
                )
    except Exception:
        logger.warning("PyMuPDF text search failed for ebook_id=%s", ebook_id)
        return False, None, "Document search failed.", 500
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass

    has_text = extractable_chars > 0
    notice = ""
    if not has_text:
        notice = "No extractable text found in this document (it may be a scanned or image-only PDF)."
    elif total_occurrences == 0:
        notice = "No matching text found in this document."

    return True, {
        "query": cleaned_query,
        "total_occurrences": total_occurrences,
        "matched_pages": len(matches),
        "has_extractable_text": has_text,
        "truncated": total_occurrences > 0 and len(matches) >= max_results,
        "notice": notice,
        "matches": matches,
    }, "", 200


def get_ebook_reading_progress(ebook_id, user_id):
    """Return strictly user-scoped reading progress for an approved book."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id or not isinstance(user_id, str) or not user_id.strip():
        return None

    connection = connect_db()
    try:
        row = connection.execute(
            """
            SELECT ebook_id, current_page, completion_percentage,
                   reading_sessions, first_opened_at, last_opened_at, completed_at
            FROM ebook_reading_history
            WHERE ebook_id = ? AND user_id = ?
            """,
            (cleaned_id, user_id.strip()),
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def record_ebook_open(ebook_id, user_id, user_role, total_pages=None):
    """Create or update reading history when an authenticated user opens the reader."""
    if not isinstance(user_id, str) or not user_id.strip():
        return None

    book, _path, resolved_pages = get_approved_ebook_for_reader(ebook_id)
    if book is None or resolved_pages < 1:
        return None

    total = max(int(total_pages or resolved_pages), 1)
    clean_user = user_id.strip()
    clean_role = (user_role or "Member").strip() or "Member"
    now_iso = datetime.now().isoformat(timespec="seconds")

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT reading_id, current_page, reading_sessions, completed_at
            FROM ebook_reading_history
            WHERE ebook_id = ? AND user_id = ?
            """,
            (book["ebook_id"], clean_user),
        ).fetchone()

        if existing is None:
            initial_page = 1
            pct = _compute_completion_pct(initial_page, total)
            completed_at = now_iso if total == 1 else None
            connection.execute(
                """
                INSERT INTO ebook_reading_history (
                    ebook_id, user_id, user_role,
                    first_opened_at, last_opened_at,
                    reading_sessions, current_page,
                    completion_percentage, completed_at
                )
                VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    book["ebook_id"],
                    clean_user,
                    clean_role,
                    now_iso,
                    now_iso,
                    initial_page,
                    pct,
                    completed_at,
                ),
            )
            sessions = 1
        else:
            initial_page = min(max(int(existing["current_page"] or 1), 1), total)
            pct = _compute_completion_pct(initial_page, total)
            sessions = int(existing["reading_sessions"] or 0) + 1
            completed_at = existing["completed_at"] or (now_iso if initial_page >= total else None)
            connection.execute(
                """
                UPDATE ebook_reading_history
                SET last_opened_at = ?,
                    reading_sessions = ?,
                    current_page = ?,
                    completion_percentage = ?,
                    completed_at = ?
                WHERE reading_id = ? AND user_id = ?
                """,
                (
                    now_iso,
                    sessions,
                    initial_page,
                    pct,
                    completed_at,
                    existing["reading_id"],
                    clean_user,
                ),
            )

        connection.commit()
        return {
            "ebook_id": book["ebook_id"],
            "current_page": initial_page,
            "total_pages": total,
            "completion_percentage": pct,
            "reading_sessions": sessions,
            "last_opened_at": now_iso,
            "completed_at": completed_at,
        }
    except sqlite3.Error:
        connection.rollback()
        return None
    finally:
        connection.close()


def update_ebook_progress(ebook_id, user_id, user_role, current_page, total_pages=None):
    """Persist validated user reading progress strictly scoped to authenticated user_id."""
    if not isinstance(user_id, str) or not user_id.strip():
        return False, "Authentication is required.", None, 401

    try:
        if isinstance(current_page, bool):
            raise ValueError
        page_num = int(current_page)
    except (TypeError, ValueError):
        return False, "Invalid page number.", None, 400

    book, _path, resolved_pages = get_approved_ebook_for_reader(ebook_id)
    if book is None or resolved_pages < 1:
        return False, "Book not found or unavailable.", None, 404

    total = max(int(total_pages or resolved_pages), 1)
    if page_num < 1 or page_num > total:
        return False, f"Page number must be between 1 and {total}.", None, 400

    pct = _compute_completion_pct(page_num, total)
    clean_user = user_id.strip()
    clean_role = (user_role or "Member").strip() or "Member"
    now_iso = datetime.now().isoformat(timespec="seconds")

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing = connection.execute(
            """
            SELECT reading_id, completed_at
            FROM ebook_reading_history
            WHERE ebook_id = ? AND user_id = ?
            """,
            (book["ebook_id"], clean_user),
        ).fetchone()

        completed_at = (
            (existing["completed_at"] if existing else None)
            or (now_iso if page_num == total else None)
        )

        if existing is None:
            connection.execute(
                """
                INSERT INTO ebook_reading_history (
                    ebook_id, user_id, user_role,
                    first_opened_at, last_opened_at,
                    reading_sessions, current_page,
                    completion_percentage, completed_at
                )
                VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (
                    book["ebook_id"],
                    clean_user,
                    clean_role,
                    now_iso,
                    now_iso,
                    page_num,
                    pct,
                    completed_at,
                ),
            )
        else:
            connection.execute(
                """
                UPDATE ebook_reading_history
                SET last_opened_at = ?,
                    current_page = ?,
                    completion_percentage = ?,
                    completed_at = ?
                WHERE reading_id = ? AND user_id = ?
                """,
                (
                    now_iso,
                    page_num,
                    pct,
                    completed_at,
                    existing["reading_id"],
                    clean_user,
                ),
            )

        connection.commit()
        return True, "Progress updated.", {
            "ebook_id": book["ebook_id"],
            "current_page": page_num,
            "total_pages": total,
            "completion_percentage": pct,
            "last_opened_at": now_iso,
            "completed_at": completed_at,
        }, 200
    except sqlite3.Error:
        connection.rollback()
        return False, "Could not update reading progress.", None, 500
    finally:
        connection.close()


def get_ebook_bookmarks(ebook_id, user_id):
    """Return all bookmarks created by user_id for ebook_id."""
    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id or not isinstance(user_id, str) or not user_id.strip():
        return []

    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT bookmark_id, ebook_id, page_number, label, note, created_at
            FROM ebook_bookmarks
            WHERE ebook_id = ? AND user_id = ?
            ORDER BY page_number ASC, bookmark_id ASC
            """,
            (cleaned_id, user_id.strip()),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def add_ebook_bookmark(ebook_id, user_id, page_number, label="", note=""):
    """Add a validated, duplicate-free page bookmark scoped to user_id."""
    if not isinstance(user_id, str) or not user_id.strip():
        return False, "Authentication is required.", None, 401

    try:
        if isinstance(page_number, bool):
            raise ValueError
        page_num = int(page_number)
    except (TypeError, ValueError):
        return False, "Invalid page number.", None, 400

    book, _path, total_pages = get_approved_ebook_for_reader(ebook_id)
    if book is None or total_pages < 1:
        return False, "Book not found or unavailable.", None, 404

    if page_num < 1 or page_num > total_pages:
        return False, f"Page number must be between 1 and {total_pages}.", None, 400

    clean_label = " ".join(str(label or "").split())[:80]
    clean_note = str(note or "").strip()[:300]
    clean_user = user_id.strip()
    now_iso = datetime.now().isoformat(timespec="seconds")

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        dup = connection.execute(
            """
            SELECT bookmark_id FROM ebook_bookmarks
            WHERE ebook_id = ? AND user_id = ? AND page_number = ?
            """,
            (book["ebook_id"], clean_user, page_num),
        ).fetchone()
        if dup is not None:
            connection.rollback()
            return False, f"Page {page_num} is already bookmarked.", None, 409

        cursor = connection.execute(
            """
            INSERT INTO ebook_bookmarks (
                ebook_id, user_id, page_number, label, note, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                book["ebook_id"],
                clean_user,
                page_num,
                clean_label or f"Page {page_num}",
                clean_note,
                now_iso,
            ),
        )
        bookmark_id = cursor.lastrowid
        connection.commit()
        return True, "Bookmark saved.", {
            "bookmark_id": bookmark_id,
            "ebook_id": book["ebook_id"],
            "page_number": page_num,
            "label": clean_label or f"Page {page_num}",
            "note": clean_note,
            "created_at": now_iso,
        }, 201
    except sqlite3.IntegrityError:
        connection.rollback()
        return False, f"Page {page_num} is already bookmarked.", None, 409
    except sqlite3.Error:
        connection.rollback()
        return False, "Could not save bookmark.", None, 500
    finally:
        connection.close()


def delete_ebook_bookmark(bookmark_id, ebook_id, user_id):
    """Delete a bookmark only if it belongs to ebook_id and user_id."""
    if not isinstance(user_id, str) or not user_id.strip():
        return False, "Authentication is required.", 401

    valid_id, cleaned_id = validate_ebook_id(ebook_id)
    if not valid_id:
        return False, "Invalid book ID.", 404

    try:
        if isinstance(bookmark_id, bool):
            raise ValueError
        b_id = int(bookmark_id)
        if b_id < 1:
            raise ValueError
    except (TypeError, ValueError):
        return False, "Invalid bookmark ID.", 404

    connection = connect_db()
    try:
        cursor = connection.execute(
            """
            DELETE FROM ebook_bookmarks
            WHERE bookmark_id = ? AND ebook_id = ? AND user_id = ?
            """,
            (b_id, cleaned_id, user_id.strip()),
        )
        connection.commit()
        if cursor.rowcount != 1:
            return False, "Bookmark not found.", 404
        return True, "Bookmark removed.", 200
    except sqlite3.Error:
        connection.rollback()
        return False, "Could not remove bookmark.", 500
    finally:
        connection.close()


# ==========================================
# PHASE 4: PERSONAL BOOKSHELF & READING STATS
# ==========================================

def _canonical_user_id(user_id):
    if not isinstance(user_id, str):
        return ""
    return user_id.strip()


def _sanitize_book_visibility(row_dict):
    """Mask private metadata when a book is no longer Approved and Published."""
    is_available = (
        row_dict.get("approval_status") == "Approved"
        and int(row_dict.get("is_published") if row_dict.get("is_published") is not None else 1) == 1
    )
    row_dict["is_available"] = is_available
    if not is_available:
        row_dict["title"] = "Unavailable Digital Edition"
        row_dict["author"] = "Restricted / Unpublished"
        row_dict["category"] = "Unavailable"
        row_dict["cover_image"] = ""
        row_dict["download_allowed"] = 0
    row_dict.pop("approval_status", None)
    row_dict.pop("is_published", None)
    return row_dict


def get_user_ebook_bookshelf(user_id, limit=50):
    """Return books saved to user_id's personal bookshelf, newest save first."""
    clean_user = _canonical_user_id(user_id)
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT
                s.shelf_id,
                s.ebook_id,
                s.saved_at,
                d.title,
                d.author,
                d.category,
                COALESCE(d.cover_image, '') AS cover_image,
                COALESCE(d.download_allowed, 0) AS download_allowed,
                COALESCE(d.page_count, 0) AS page_count,
                d.approval_status,
                COALESCE(d.is_published, 1) AS is_published,
                h.current_page,
                h.completion_percentage
            FROM ebook_bookshelf s
            JOIN digital_books d ON d.ebook_id = s.ebook_id
            LEFT JOIN ebook_reading_history h
                ON h.ebook_id = s.ebook_id AND h.user_id = s.user_id
            WHERE s.user_id = ?
            ORDER BY s.saved_at DESC, s.shelf_id DESC
            LIMIT ?
        """, (clean_user, max(int(limit), 1))).fetchall()
        return [_sanitize_book_visibility(dict(row)) for row in rows]
    finally:
        connection.close()


def get_user_ebooks_in_progress(user_id, limit=24):
    """Return approved & published E-Books actively being read (< 100% and not completed), most recent first."""
    clean_user = _canonical_user_id(user_id)
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT
                h.reading_id,
                h.ebook_id,
                h.current_page,
                h.completion_percentage,
                h.reading_sessions,
                h.first_opened_at,
                h.last_opened_at,
                d.title,
                d.author,
                d.category,
                COALESCE(d.cover_image, '') AS cover_image,
                COALESCE(d.page_count, 0) AS page_count
            FROM ebook_reading_history h
            JOIN digital_books d ON d.ebook_id = h.ebook_id
            WHERE h.user_id = ?
              AND h.completed_at IS NULL
              AND h.completion_percentage < 100
              AND d.approval_status = 'Approved'
              AND COALESCE(d.is_published, 1) = 1
            ORDER BY h.last_opened_at DESC, h.reading_id DESC
            LIMIT ?
        """, (clean_user, max(int(limit), 1))).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_user_completed_ebooks(user_id, limit=50):
    """Return E-Books genuinely completed (100% and completed_at recorded), newest completion first."""
    clean_user = _canonical_user_id(user_id)
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT
                h.reading_id,
                h.ebook_id,
                h.current_page,
                h.completion_percentage,
                h.reading_sessions,
                h.last_opened_at,
                h.completed_at,
                d.title,
                d.author,
                d.category,
                COALESCE(d.cover_image, '') AS cover_image,
                COALESCE(d.page_count, 0) AS page_count,
                d.approval_status,
                COALESCE(d.is_published, 1) AS is_published
            FROM ebook_reading_history h
            JOIN digital_books d ON d.ebook_id = h.ebook_id
            WHERE h.user_id = ?
              AND h.completion_percentage >= 100
              AND h.completed_at IS NOT NULL
            ORDER BY h.completed_at DESC, h.last_opened_at DESC
            LIMIT ?
        """, (clean_user, max(int(limit), 1))).fetchall()
        return [_sanitize_book_visibility(dict(row)) for row in rows]
    finally:
        connection.close()


def get_user_ebook_reading_history(user_id, limit=30):
    """Return user's E-Book reading history ordered by most recently opened, handling unavailable items safely."""
    clean_user = _canonical_user_id(user_id)
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT
                h.reading_id,
                h.ebook_id,
                h.first_opened_at,
                h.last_opened_at,
                h.reading_sessions,
                h.current_page,
                h.completion_percentage,
                h.completed_at,
                d.title,
                d.author,
                d.category,
                COALESCE(d.cover_image, '') AS cover_image,
                COALESCE(d.page_count, 0) AS page_count,
                d.approval_status,
                COALESCE(d.is_published, 1) AS is_published
            FROM ebook_reading_history h
            JOIN digital_books d ON d.ebook_id = h.ebook_id
            WHERE h.user_id = ?
            ORDER BY h.last_opened_at DESC, h.reading_id DESC
            LIMIT ?
        """, (clean_user, max(int(limit), 1))).fetchall()
        return [_sanitize_book_visibility(dict(row)) for row in rows]
    finally:
        connection.close()


def get_user_ebook_bookmarks(user_id, limit=50):
    """Return user's saved bookmarks across all E-Books, newest first."""
    clean_user = _canonical_user_id(user_id)
    if not clean_user:
        return []

    connection = connect_db()
    try:
        rows = connection.execute("""
            SELECT
                b.bookmark_id,
                b.ebook_id,
                b.page_number,
                b.label,
                b.note,
                b.created_at,
                d.title,
                d.author,
                d.category,
                COALESCE(d.cover_image, '') AS cover_image,
                d.approval_status,
                COALESCE(d.is_published, 1) AS is_published
            FROM ebook_bookmarks b
            JOIN digital_books d ON d.ebook_id = b.ebook_id
            WHERE b.user_id = ?
            ORDER BY b.created_at DESC, b.bookmark_id DESC
            LIMIT ?
        """, (clean_user, max(int(limit), 1))).fetchall()
        return [_sanitize_book_visibility(dict(row)) for row in rows]
    finally:
        connection.close()


def get_user_ebook_statistics(user_id):
    """Compute real, user-scoped E-Book reading statistics without fabricated metrics."""
    clean_user = _canonical_user_id(user_id)
    empty = {
        "saved_books": 0,
        "started_books": 0,
        "in_progress_books": 0,
        "completed_books": 0,
        "total_sessions": 0,
        "avg_completion": 0.0,
        "total_bookmarks": 0,
        "last_activity": None,
    }
    if not clean_user:
        return empty

    connection = connect_db()
    try:
        row = connection.execute("""
            SELECT
                (SELECT COUNT(DISTINCT ebook_id)
                 FROM ebook_bookshelf
                 WHERE user_id = ?) AS saved_books,
                (SELECT COUNT(*)
                 FROM ebook_reading_history
                 WHERE user_id = ?) AS started_books,
                (SELECT COUNT(*)
                 FROM ebook_reading_history h
                 JOIN digital_books d ON d.ebook_id = h.ebook_id
                 WHERE h.user_id = ?
                   AND h.completed_at IS NULL
                   AND h.completion_percentage < 100
                   AND d.approval_status = 'Approved'
                   AND COALESCE(d.is_published, 1) = 1) AS in_progress_books,
                (SELECT COUNT(*)
                 FROM ebook_reading_history
                 WHERE user_id = ?
                   AND completion_percentage >= 100
                   AND completed_at IS NOT NULL) AS completed_books,
                (SELECT COALESCE(SUM(reading_sessions), 0)
                 FROM ebook_reading_history
                 WHERE user_id = ?) AS total_sessions,
                (SELECT ROUND(COALESCE(AVG(completion_percentage), 0), 1)
                 FROM ebook_reading_history
                 WHERE user_id = ?) AS avg_completion,
                (SELECT COUNT(*)
                 FROM ebook_bookmarks
                 WHERE user_id = ?) AS total_bookmarks,
                (SELECT MAX(last_opened_at)
                 FROM ebook_reading_history
                 WHERE user_id = ?) AS last_activity
        """, (clean_user,) * 8).fetchone()

        if row is None:
            return empty

        return {
            "saved_books": int(row["saved_books"] or 0),
            "started_books": int(row["started_books"] or 0),
            "in_progress_books": int(row["in_progress_books"] or 0),
            "completed_books": int(row["completed_books"] or 0),
            "total_sessions": int(row["total_sessions"] or 0),
            "avg_completion": float(row["avg_completion"] or 0.0),
            "total_bookmarks": int(row["total_bookmarks"] or 0),
            "last_activity": row["last_activity"],
        }
    finally:
        connection.close()
