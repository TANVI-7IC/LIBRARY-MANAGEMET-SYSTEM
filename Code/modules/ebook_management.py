import sqlite3

from modules.database_management import connect_db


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

        # ==========================================
        # READING HISTORY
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
        # PERFORMANCE INDEXES
        # ==========================================

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_ebook_approval
            ON digital_books(approval_status)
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

        connection.commit()

        return True, "E-Book database initialized successfully."

    except sqlite3.Error as error:

        connection.rollback()

        return False, f"E-Book database initialization failed: {error}"

    finally:
        connection.close()
import os
import uuid
import hashlib
import sqlite3

from datetime import datetime
from werkzeug.utils import secure_filename
from modules.database_management import connect_db, DB_PATH


# ==========================================
# E-BOOK STORAGE CONFIGURATION
# ==========================================

EBOOK_STORAGE = os.path.join(
    os.path.dirname(DB_PATH),
    "DigitalBooks"
)

MAX_PDF_SIZE = 25 * 1024 * 1024  # 25 MB


# ==========================================
# TEXT VALIDATION
# ==========================================

def validate_ebook_text(value, field_name, max_length):

    if not isinstance(value, str):
        return False, f"Invalid {field_name}."

    value = " ".join(value.split())

    if not value:
        return False, f"{field_name} is required."

    if len(value) > max_length:
        return False, f"{field_name} cannot exceed {max_length} characters."

    return True, value


# ==========================================
# SECURE PDF UPLOAD
# ==========================================

def upload_digital_book(uploaded_file, metadata, username, role):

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

    # Validate required metadata.
    validated = {}

    for field, max_length in (
        ("title", 200),
        ("author", 150),
        ("category", 80)
    ):

        valid, result = validate_ebook_text(
            metadata.get(field, ""),
            field.title(),
            max_length
        )

        if not valid:
            return False, result, None

        validated[field] = result

    # Validate optional metadata.
    for field, max_length in (
        ("genre", 80),
        ("description", 2000),
        ("publisher", 150),
        ("language", 50),
        ("isbn", 30)
    ):

        value = metadata.get(field, "")

        if not isinstance(value, str):
            return False, f"Invalid {field}.", None

        value = value.strip()

        if len(value) > max_length:
            return False, f"{field.title()} is too long.", None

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

    file_hash = hashlib.sha256(pdf_data).hexdigest()

    ebook_id = "EB" + uuid.uuid4().hex[:12].upper()
    stored_filename = ebook_id + ".pdf"

    os.makedirs(EBOOK_STORAGE, exist_ok=True)

    file_path = os.path.join(EBOOK_STORAGE, stored_filename)

    connection = None
    file_created = False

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
                download_allowed
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', 0)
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
            datetime.now().isoformat(timespec="seconds")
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

        return False, f"Digital book upload failed: {error}", None

    finally:
        if connection:
            connection.close()


# ==========================================
# ADMIN: VIEW PENDING AND ALL UPLOADS
# ==========================================

def get_ebook_submissions():

    connection = connect_db()

    try:
        rows = connection.execute("""
            SELECT
                ebook_id,
                title,
                author,
                category,
                genre,
                uploaded_by,
                uploaded_role,
                uploaded_at,
                approval_status,
                rejection_reason,
                file_size,
                download_allowed
            FROM digital_books
            ORDER BY uploaded_at DESC
        """).fetchall()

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

    if not isinstance(ebook_id, str) or not ebook_id.strip():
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
        """, (ebook_id.strip(),)).fetchone()

        if existing is None:
            return False, "Digital book not found."

        if existing["approval_status"] != "Pending":
            return False, "This submission has already been reviewed."

        permission = 1 if decision == "Approved" and download_allowed else 0

        cursor.execute("""
            UPDATE digital_books
            SET
                approval_status = ?,
                reviewed_by = ?,
                reviewed_at = ?,
                rejection_reason = ?,
                download_allowed = ?
            WHERE ebook_id = ?
              AND approval_status = 'Pending'
        """, (
            decision,
            reviewer.strip(),
            datetime.now().isoformat(timespec="seconds"),
            rejection_reason.strip() if decision == "Rejected" else None,
            permission,
            ebook_id.strip()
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

    if not isinstance(ebook_id, str) or not ebook_id.strip():
        return None, None

    connection = connect_db()

    try:
        book = connection.execute("""
            SELECT ebook_id, original_filename, stored_filename,
                   approval_status, download_allowed
            FROM digital_books
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
        """, (ebook_id.strip(),)).fetchone()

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

    if not isinstance(ebook_id, str) or not ebook_id.strip():
        return False, "Invalid digital book ID."

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            UPDATE digital_books
            SET download_allowed = ?
            WHERE ebook_id = ?
              AND approval_status = 'Approved'
        """, (
            1 if allowed else 0,
            ebook_id.strip()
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


# PUBLIC CATALOGUE: APPROVED BOOKS ONLY
# ==========================================

def get_approved_ebooks(search="", category=""):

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
                file_size,
                download_allowed,
                is_featured
            FROM digital_books
            WHERE approval_status = 'Approved'
        """

        parameters = []

        if search and isinstance(search, str):
            query += """
                AND (
                    title LIKE ?
                    OR author LIKE ?
                    OR category LIKE ?
                    OR genre LIKE ?
                )
            """

            term = "%" + search.strip() + "%"
            parameters.extend([term, term, term, term])

        if category and isinstance(category, str):
            query += " AND category = ?"
            parameters.append(category.strip())

        query += " ORDER BY is_featured DESC, title COLLATE NOCASE"

        rows = connection.execute(query, parameters).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()
