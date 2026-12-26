
import sqlite3
import os
import re
import math
import calendar

from datetime import date, datetime, timedelta


# ==========================================================
# DATABASE PATH CONFIGURATION
# ==========================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )
)

DB_FOLDER = os.path.join(BASE_DIR, "Database")
os.makedirs(DB_FOLDER, exist_ok=True)

DB_PATH = os.path.join(DB_FOLDER, "library.db")


# ==========================================================
# INPUT VALIDATION UTILITIES
# ==========================================================

def validate_required_text(value, field_name, max_length=100):

    if not isinstance(value, str):
        return False, f"{field_name} must be text."

    value = " ".join(value.split())

    if not value:
        return False, f"{field_name} cannot be empty."

    if len(value) > max_length:
        return False, f"{field_name} cannot exceed {max_length} characters."

    if not any(char.isalnum() for char in value):
        return False, f"{field_name} must contain letters or numbers."

    return True, value


def validate_id(value, field_name="ID"):

    if not isinstance(value, str):
        return False, f"Invalid {field_name}."

    value = value.strip()

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", value):
        return False, (
            f"{field_name} can contain only letters, numbers, "
            "_ and -."
        )

    return True, value


def validate_positive_integer(value, field_name="Value"):

    try:
        if isinstance(value, bool):
            raise ValueError

        number = int(value)

        if str(value).strip() != str(number) and not isinstance(value, int):
            raise ValueError

        if number <= 0:
            return False, f"{field_name} must be greater than zero."

        return True, number

    except (ValueError, TypeError):
        return False, f"{field_name} must be a positive whole number."


def validate_non_negative_number(value, field_name="Value"):

    try:
        number = float(value)

        if not math.isfinite(number) or number < 0:
            return False, f"{field_name} must be a valid non-negative number."

        return True, round(number, 2)

    except (ValueError, TypeError):
        return False, f"{field_name} must be a valid number."


def validate_payment_amount(value):

    valid, result = validate_non_negative_number(
        value, "Payment amount"
    )

    if not valid:
        return False, result

    if result <= 0:
        return False, "Payment amount must be greater than zero."

    return True, result


def validate_email(email):

    if not isinstance(email, str):
        return False, "Invalid email address."

    email = email.strip()

    pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"

    if not re.fullmatch(pattern, email):
        return False, "Please enter a valid email address."

    return True, email


def validate_date(value, field_name="Date"):

    if not isinstance(value, str):
        return False, f"{field_name} must be in YYYY-MM-DD format."

    try:
        parsed = date.fromisoformat(value.strip())
        return True, parsed.isoformat()

    except ValueError:
        return False, f"{field_name} must be in YYYY-MM-DD format."


def parse_membership_date(value):

    if not value:
        return None

    for date_format in ("%Y-%m-%d", "%d-%m-%Y"):

        try:
            return datetime.strptime(
                value.strip(), date_format
            ).date()

        except ValueError:
            continue

    raise ValueError("Invalid membership date format.")


# ==========================================================
# DATABASE CONNECTION
# ==========================================================

def connect_db():

    connection = sqlite3.connect(
        DB_PATH,
        timeout=15
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")

    return connection


# ==========================================================
# DATABASE INITIALIZATION
# ==========================================================

def initialize_database():

    connection = connect_db()

    try:

        cursor = connection.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS members (
                member_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT,
                category TEXT NOT NULL,
                registration_date TEXT,
                validity INTEGER,
                expiry_date TEXT,
                status TEXT
            )
        """)

        member_columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(members)").fetchall()
        }
        if "email" not in member_columns:
            cursor.execute("ALTER TABLE members ADD COLUMN email TEXT")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                category TEXT,
                isbn TEXT UNIQUE,
                publisher TEXT,
                total_copies INTEGER NOT NULL DEFAULT 1
                    CHECK(total_copies >= 0),
                available_copies INTEGER NOT NULL DEFAULT 1
                    CHECK(available_copies >= 0),
                shelf_location TEXT,
                added_on TEXT,
                description TEXT,
                subjects TEXT,
                tags TEXT,
                cover_url TEXT,
                cover_image TEXT,
                cover_source TEXT,
                language TEXT DEFAULT 'English',
                CHECK(available_copies <= total_copies)
            )
        """)

        book_columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(books)").fetchall()
        }
        for col_name, col_type in (
            ("description", "TEXT"),
            ("subjects", "TEXT"),
            ("tags", "TEXT"),
            ("cover_url", "TEXT"),
            ("cover_image", "TEXT"),
            ("cover_source", "TEXT"),
            ("language", "TEXT DEFAULT 'English'"),
        ):
            if col_name not in book_columns:
                cursor.execute(f"ALTER TABLE books ADD COLUMN {col_name} {col_type}")

        # Backward-compatible backfill from cover_url -> cover_image
        cursor.execute("""
            UPDATE books
            SET cover_image = cover_url
            WHERE (cover_image IS NULL OR TRIM(cover_image) = '')
              AND cover_url IS NOT NULL AND TRIM(cover_url) != ''
        """)
        cursor.execute("""
            UPDATE books
            SET language = 'English'
            WHERE language IS NULL OR TRIM(language) = ''
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id TEXT NOT NULL,
                member_id TEXT NOT NULL,
                issue_date TEXT NOT NULL,
                due_date TEXT NOT NULL,
                return_date TEXT,
                fine_amount REAL DEFAULT 0,
                status TEXT DEFAULT 'Issued',

                FOREIGN KEY(book_id)
                    REFERENCES books(book_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY(member_id)
                    REFERENCES members(member_id)
                    ON DELETE RESTRICT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS fine_payments (
                payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL,
                amount_paid REAL NOT NULL CHECK(amount_paid > 0),
                payment_date TEXT NOT NULL,
                payment_method TEXT NOT NULL,
                reference_id TEXT UNIQUE,

                FOREIGN KEY(transaction_id)
                    REFERENCES transactions(transaction_id)
                    ON DELETE RESTRICT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'Staff',
                created_at TEXT
            )
        """)

        # ==============================================
        # BOOK RESERVATION TABLE
        # ==============================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS reservations (

                reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,

                book_id TEXT NOT NULL,

                member_id TEXT NOT NULL,

                reservation_date TEXT NOT NULL,

                status TEXT NOT NULL DEFAULT 'Waiting'
                    CHECK(status IN (
                        'Waiting',
                        'Ready',
                        'Completed',
                        'Cancelled'
                    )),

                ready_since TEXT,

                FOREIGN KEY(book_id)
                    REFERENCES books(book_id)
                    ON DELETE RESTRICT,

                FOREIGN KEY(member_id)
                    REFERENCES members(member_id)
                    ON DELETE RESTRICT
            )
        """)

        reservation_columns = {
            row["name"]
            for row in cursor.execute("PRAGMA table_info(reservations)").fetchall()
        }
        if "ready_since" not in reservation_columns:
            cursor.execute("ALTER TABLE reservations ADD COLUMN ready_since TEXT")

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reservation_book
            ON reservations(book_id, status, reservation_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_reservation_member
            ON reservations(member_id, status)
        """)


        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_member
            ON transactions(member_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_book
            ON transactions(book_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_transaction_status
            ON transactions(status)
        """)

        # ==============================================
        # LIBRARY SETTINGS TABLE
        # ==============================================

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS library_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS email_logs (
                log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                notification_key TEXT NOT NULL,
                notification_type TEXT NOT NULL,
                member_id TEXT,
                recipient_email TEXT NOT NULL,
                loan_id INTEGER,
                reservation_id INTEGER,
                reminder_date TEXT NOT NULL,
                subject TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('Sent', 'Failed')),
                error_message TEXT,
                created_at TEXT NOT NULL
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_email_logs_key_status
            ON email_logs(notification_key, status)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_email_logs_type
            ON email_logs(notification_type)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_email_logs_status
            ON email_logs(status)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_email_logs_date
            ON email_logs(reminder_date)
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS member_activity (
                activity_id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id TEXT NOT NULL,
                activity_type TEXT NOT NULL
                    CHECK(activity_type IN ('search', 'book_view', 'dismiss')),
                book_id TEXT,
                search_query TEXT,
                category TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(book_id) REFERENCES books(book_id) ON DELETE CASCADE
            )
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_member_activity_lookup
            ON member_activity(member_id, activity_type, created_at)
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_dismissals (
                member_id TEXT NOT NULL,
                book_id TEXT NOT NULL,
                dismiss_count INTEGER NOT NULL DEFAULT 1,
                last_dismissed_at TEXT NOT NULL,
                PRIMARY KEY (member_id, book_id),
                FOREIGN KEY(member_id) REFERENCES members(member_id) ON DELETE CASCADE,
                FOREIGN KEY(book_id) REFERENCES books(book_id) ON DELETE CASCADE
            )
        """)

        default_settings = [
            ("library_name", "Smart Library"),
            ("fine_per_day", "5"),
            ("student_limit", "3"),
            ("teacher_limit", "5"),
            ("public_limit", "2"),
            ("loan_period", "14"),
            ("email_notifications_enabled", "true"),
            ("due_reminder_days_before", "2"),
            ("send_due_today_reminder", "true"),
            ("overdue_reminder_frequency_days", "1"),
            ("fine_reminder_frequency_days", "3"),
            ("daily_reminder_hour", "09"),
            ("daily_reminder_minute", "00"),
            ("reservation_expiry_days", "3"),
            ("rec_weight_personal", "0.60"),
            ("rec_weight_related", "0.25"),
            ("rec_weight_discovery", "0.15")
        ]

        cursor.executemany("""
            INSERT OR IGNORE INTO library_settings
            (setting_key, setting_value)
            VALUES (?, ?)
        """, default_settings)

        from modules.bookloop_management import initialize_bookloop_database
        initialize_bookloop_database(connection)

        connection.commit()

        print("Database initialized successfully!")

        return True

    except sqlite3.Error as error:

        connection.rollback()
        print("Database initialization error:", error)

        return False

    finally:
        connection.close()


# ==========================================================
# ADD MEMBER
# ==========================================================

def add_member_to_db(member):

    if not isinstance(member, dict):
        print("Invalid member details.")
        return False

    connection = connect_db()

    try:
        member_id = member.get("member_id")
        valid, result = validate_id(member_id, "Member ID")

        if not valid:
            print(result)
            return False

        member_id = result.upper()

        valid, name = validate_required_text(
            member.get("name"), "Member name", 50
        )

        if not valid:
            print(name)
            return False

        category = member.get("category")

        if category not in ("Student", "Teacher", "Public"):
            print("Invalid member category.")
            return False

        valid, validity = validate_positive_integer(
            member.get("validity"), "Membership validity"
        )

        if not valid:
            print(validity)
            return False

        registration = parse_membership_date(
            member.get("registration_date")
        )

        if registration is None:
            print("Registration date is required.")
            return False

        explicit_expiry = parse_membership_date(member.get("expiry_date"))
        if explicit_expiry is not None:
            if explicit_expiry < registration:
                print("Expiry date cannot be before registration date.")
                return False
            expiry = explicit_expiry
        else:
            month_index = registration.year * 12 + registration.month - 1 + validity
            expiry_year, expiry_month_index = divmod(month_index, 12)
            expiry_month = expiry_month_index + 1
            expiry_day = min(
                registration.day,
                calendar.monthrange(expiry_year, expiry_month)[1]
            )
            expiry = date(expiry_year, expiry_month, expiry_day)

        requested_status = member.get("status", "Active")

        if requested_status not in ("Active", "Expired", "Inactive"):
            print("Invalid member status.")
            return False

        status = (
            "Inactive" if requested_status == "Inactive"
            else "Expired" if (expiry < date.today() or requested_status == "Expired")
            else "Active"
        )

        raw_email = member.get("email")
        if raw_email is None:
            email = ""
        elif not isinstance(raw_email, str):
            print("Invalid email address.")
            return False
        else:
            email = raw_email.strip()

        if email:
            valid, email_result = validate_email(email)
            if not valid:
                print(email_result)
                return False
            email = email_result

        existing = connection.execute("""
            SELECT member_id
            FROM members
            WHERE UPPER(member_id) = ?
        """, (member_id,)).fetchone()

        if existing:
            print("Member ID already exists!")
            return False

        connection.execute("""
            INSERT INTO members (
                member_id, name, email, category,
                registration_date, validity, expiry_date, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            member_id,
            name,
            email,
            category,
            registration.strftime("%d-%m-%Y"),
            validity,
            expiry.strftime("%d-%m-%Y"),
            status
        ))

        connection.commit()
        print("Member saved successfully!")
        return True

    except (ValueError, TypeError) as error:
        connection.rollback()
        print("Invalid member details:", error)
        return False

    except sqlite3.Error as error:
        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        connection.close()


# ==========================================================
# ADD BOOK
# ==========================================================

def add_book_to_db(book):

    if not isinstance(book, dict):
        print("Invalid book details.")
        return False

    connection = connect_db()

    try:

        valid, book_id = validate_id(
            book.get("book_id"), "Book ID"
        )

        if not valid:
            print(book_id)
            return False

        valid, title = validate_required_text(
            book.get("title"), "Book title"
        )

        if not valid:
            print(title)
            return False

        valid, author = validate_required_text(
            book.get("author"), "Author"
        )

        if not valid:
            print(author)
            return False

        valid, total = validate_positive_integer(
            book.get("total_copies", 1), "Total copies"
        )

        if not valid:
            print(total)
            return False

        optional_fields = {}

        for field in ("category", "publisher", "shelf_location"):

            value = book.get(field, "")

            if not isinstance(value, str) or len(value.strip()) > 100:
                print(f"Invalid {field}.")
                return False

            optional_fields[field] = value.strip()

        isbn = book.get("isbn")

        if isbn:
            valid, isbn = validate_id(isbn, "ISBN")

            if not valid:
                print(isbn)
                return False
        else:
            isbn = None

        description = (book.get("description") or "").strip()[:1000] if isinstance(book.get("description"), str) else ""
        subjects = (book.get("subjects") or "").strip()[:300] if isinstance(book.get("subjects"), str) else ""
        tags = (book.get("tags") or "").strip()[:300] if isinstance(book.get("tags"), str) else ""
        cover_image = (
            (book.get("cover_image") or book.get("cover_url") or "").strip()[:500]
            if isinstance(book.get("cover_image") or book.get("cover_url"), str)
            else ""
        )
        cover_source = (book.get("cover_source") or "").strip()[:40] if isinstance(book.get("cover_source"), str) else ""
        language = (book.get("language") or "English").strip()[:50] if isinstance(book.get("language"), str) and book.get("language").strip() else "English"

        connection.execute("""
            INSERT INTO books (
                book_id,
                title,
                author,
                category,
                isbn,
                publisher,
                total_copies,
                available_copies,
                shelf_location,
                added_on,
                description,
                subjects,
                tags,
                cover_url,
                cover_image,
                cover_source,
                language
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            book_id,
            title,
            author,
            optional_fields["category"],
            isbn,
            optional_fields["publisher"],
            total,
            total,
            optional_fields["shelf_location"],
            date.today().isoformat(),
            description,
            subjects,
            tags,
            cover_image,
            cover_image,
            cover_source,
            language
        ))

        connection.commit()

        print("Book added successfully!")

        return True

    except sqlite3.IntegrityError:

        connection.rollback()
        print("Book ID or ISBN already exists!")
        return False

    except sqlite3.Error as error:

        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        connection.close()


# ==========================================================
# VIEW ALL BOOKS
# ==========================================================

def get_all_books():

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT *
            FROM books
            ORDER BY title
        """).fetchall()

    finally:
        connection.close()


# ==========================================================
# SEARCH BOOK
# ==========================================================


def search_book_in_db(keyword, category=None, availability=None):

    if not isinstance(keyword, str):
        return []

    connection = connect_db()

    try:
        search_term = f"%{keyword.strip()}%"

        query = """
            SELECT *
            FROM books
            WHERE (
                book_id LIKE ?
                OR title LIKE ?
                OR author LIKE ?
                OR category LIKE ?
                OR isbn LIKE ?
            )
        """

        parameters = [
            search_term,
            search_term,
            search_term,
            search_term,
            search_term
        ]

        if category:
            query += " AND category LIKE ?"
            parameters.append(f"%{category.strip()}%")

        if availability == "available":
            query += " AND available_copies > 0"

        elif availability == "unavailable":
            query += " AND available_copies = 0"

        query += " ORDER BY title"

        return connection.execute(
            query, parameters
        ).fetchall()

    finally:
        connection.close()

# ==========================================================
# DELETE BOOK
# ==========================================================

def delete_book_from_db(book_id):

    valid, result = validate_id(book_id, "Book ID")

    if not valid:
        print(result)
        return False

    connection = connect_db()

    try:

        cursor = connection.execute("""
            DELETE FROM books
            WHERE book_id = ?
        """, (result,))

        connection.commit()

        return cursor.rowcount > 0

    except sqlite3.IntegrityError:

        connection.rollback()
        print("Cannot delete a book with transaction history.")
        return False

    except sqlite3.Error as error:

        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        connection.close()


# ==========================================================
# ISSUE BOOK
# ==========================================================

def issue_book_to_db(book_id, member_id, due_date):

    connection = connect_db()

    try:
        connection.execute("BEGIN IMMEDIATE")

        valid, book_result = validate_id(book_id, "Book ID")
        if not valid:
            raise ValueError(book_result)

        valid, member_result = validate_id(member_id, "Member ID")
        if not valid:
            raise ValueError(member_result)

        book_id = book_result
        member_id = member_result.upper()

        valid, date_result = validate_date(due_date, "Due Date")
        if not valid:
            raise ValueError(date_result)

        due_date_obj = date.fromisoformat(date_result)

        if due_date_obj <= date.today():
            raise ValueError("Due date must be a future date.")

        member = connection.execute("""
            SELECT *
            FROM members
            WHERE UPPER(member_id) = ?
        """, (member_id,)).fetchone()

        if member is None:
            raise ValueError("Member not found.")

        expiry = parse_membership_date(member["expiry_date"])

        if expiry is None or expiry < date.today():
            connection.execute("""
                UPDATE members
                SET status = 'Expired'
                WHERE member_id = ?
            """, (member["member_id"],))

            connection.commit()
            raise ValueError("Membership has expired.")

        if member["status"] != "Active":
            raise ValueError("Membership is not active.")

        saved_settings = _read_library_settings(connection)

        limits = {
            "Student": int(saved_settings.get("student_limit", 3)),
            "Teacher": int(saved_settings.get("teacher_limit", 5)),
            "Public": int(saved_settings.get("public_limit", 2))
        }

        category = member["category"]

        if category not in limits:
            raise ValueError("Invalid member category.")

        active_count = connection.execute("""
            SELECT COUNT(*)
            FROM transactions
            WHERE member_id = ?
              AND status = 'Issued'
        """, (member["member_id"],)).fetchone()[0]

        if active_count >= limits[category]:
            raise ValueError(
                f"{category} borrowing limit is {limits[category]} books."
            )

        book = connection.execute("""
            SELECT *
            FROM books
            WHERE UPPER(book_id) = UPPER(?)
        """, (book_id,)).fetchone()

        if book is None:
            raise ValueError("Book not found.")

        canonical_book_id = book["book_id"]

        duplicate = connection.execute("""
            SELECT transaction_id
            FROM transactions
            WHERE book_id = ?
              AND member_id = ?
              AND status = 'Issued'
        """, (
            canonical_book_id,
            member["member_id"]
        )).fetchone()

        if duplicate:
            raise ValueError(
                "This member has already borrowed this book."
            )

        # Check whether this member has a Ready reservation
        ready_reservation = connection.execute("""
            SELECT reservation_id
            FROM reservations
            WHERE book_id = ?
              AND member_id = ?
              AND status = 'Ready'
            ORDER BY reservation_id ASC
            LIMIT 1
        """, (
            canonical_book_id,
            member["member_id"]
        )).fetchone()

        is_reserved_collection = ready_reservation is not None

        # Check whether another member holds the reservation
        if not is_reserved_collection and book["available_copies"] <= 0:

            other_ready = connection.execute("""
                SELECT reservation_id
                FROM reservations
                WHERE book_id = ?
                  AND status = 'Ready'
                LIMIT 1
            """, (canonical_book_id,)).fetchone()

            if other_ready:
                raise ValueError(
                    "This book is reserved for another member."
                )

            raise ValueError("Book is currently unavailable.")

        # Insert the issue transaction
        connection.execute("""
            INSERT INTO transactions (
                book_id,
                member_id,
                issue_date,
                due_date,
                status,
                fine_amount
            )
            VALUES (?, ?, ?, ?, 'Issued', 0)
        """, (
            canonical_book_id,
            member["member_id"],
            date.today().isoformat(),
            date_result
        ))

        if is_reserved_collection:

            # Complete the reservation
            cursor = connection.execute("""
                UPDATE reservations
                SET status = 'Completed'
                WHERE reservation_id = ?
                  AND status = 'Ready'
            """, (ready_reservation["reservation_id"],))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Reservation status changed. Please try again."
                )

        else:

            # Reduce availability for an ordinary issue
            cursor = connection.execute("""
                UPDATE books
                SET available_copies = available_copies - 1
                WHERE book_id = ?
                  AND available_copies > 0
            """, (canonical_book_id,))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Book availability changed. Try again."
                )

        connection.commit()

        if is_reserved_collection:
            return (
                f"Reserved book '{book['title']}' collected successfully "
                f"by {member['name']}! Reservation completed."
            )

        return (
            f"Book '{book['title']}' issued successfully "
            f"to {member['name']}!"
        )

    except ValueError as error:
        connection.rollback()
        return str(error)

    except sqlite3.Error as error:
        connection.rollback()
        return f"Database error: {error}"

    finally:
        connection.close()

# ==========================================================
# RETURN BOOK AND CALCULATE FINE
# ==========================================================

def return_book_to_db(transaction_id, fine_per_day=None):

    valid, transaction_result = validate_positive_integer(
        transaction_id, "Transaction ID"
    )

    if not valid:
        return transaction_result

    transaction_id = transaction_result

    connection = connect_db()

    try:
        connection.execute("BEGIN IMMEDIATE")

        if fine_per_day is None:
            saved_settings = _read_library_settings(connection)
            fine_per_day = float(saved_settings.get("fine_per_day", 5))

        valid, fine_result = validate_non_negative_number(
            fine_per_day, "Fine per day"
        )

        if not valid:
            raise ValueError(fine_result)

        fine_per_day = fine_result

        transaction = connection.execute("""
            SELECT transaction_id, book_id, due_date, status
            FROM transactions
            WHERE transaction_id = ?
              AND status = 'Issued'
        """, (transaction_id,)).fetchone()

        if transaction is None:
            raise ValueError("Active transaction not found.")

        due_date = date.fromisoformat(transaction["due_date"])
        today = date.today()

        overdue_days = max((today - due_date).days, 0)
        fine = round(overdue_days * fine_per_day, 2)

        # Update transaction as returned
        connection.execute("""
            UPDATE transactions
            SET return_date = ?,
                fine_amount = ?,
                status = 'Returned'
            WHERE transaction_id = ?
              AND status = 'Issued'
        """, (
            today.isoformat(),
            fine,
            transaction_id
        ))

        # ==================================================
        # RESERVATION QUEUE PRIORITY
        # ==================================================

        # Find the first person waiting for this book
        next_reservation = connection.execute("""
            SELECT reservation_id
            FROM reservations
            WHERE book_id = ?
              AND status = 'Waiting'
            ORDER BY reservation_id ASC
            LIMIT 1
        """, (transaction["book_id"],)).fetchone()

        if next_reservation:

            # Mark the first reservation as Ready
            connection.execute("""
                UPDATE reservations
                SET status = 'Ready',
                    ready_since = ?
                WHERE reservation_id = ?
            """, (today.isoformat(), next_reservation["reservation_id"]))

            reservation_message = (
                "\nBook reserved for the next member in the queue."
            )

        else:

            # No waiting reservation: make the book available
            cursor = connection.execute("""
                UPDATE books
                SET available_copies = available_copies + 1
                WHERE book_id = ?
                  AND available_copies < total_copies
            """, (transaction["book_id"],))

            if cursor.rowcount != 1:
                raise ValueError("Book availability integrity error.")

            reservation_message = (
                "\nNo waiting reservations. Book is now available."
            )

        connection.commit()

        _trigger_email_hook("send_book_return_confirmation", transaction_id)
        if next_reservation:
            _trigger_email_hook(
                "send_reservation_available_notification",
                next_reservation["reservation_id"],
            )

        return (
            "Book returned successfully!\n"
            f"Return Date: {today.isoformat()}\n"
            f"Due Date: {due_date.isoformat()}\n"
            f"Overdue Days: {overdue_days}\n"
            f"Fine Per Day: Rs. {fine_per_day:.2f}\n"
            f"Total Fine: Rs. {fine:.2f}"
            f"{reservation_message}"
        )

    except (ValueError, TypeError) as error:
        connection.rollback()
        return f"Return failed: {error}"

    except sqlite3.Error as error:
        connection.rollback()
        return f"Database error: {error}"

    finally:
        connection.close()


# ==========================================================
# RENEW BOOK
# ==========================================================

def renew_book_in_db(transaction_id, additional_days=7):

    valid, transaction_result = validate_positive_integer(
        transaction_id, "Transaction ID"
    )

    if not valid:
        return transaction_result

    transaction_id = transaction_result

    valid, days_result = validate_positive_integer(
        additional_days, "Additional days"
    )

    if not valid:
        return days_result

    additional_days = days_result

    connection = connect_db()

    try:
        connection.execute("BEGIN IMMEDIATE")

        transaction = connection.execute("""
            SELECT transaction_id, book_id, member_id, due_date
            FROM transactions
            WHERE transaction_id = ?
              AND status = 'Issued'
        """, (transaction_id,)).fetchone()

        if transaction is None:
            raise ValueError("Active transaction not found.")

        member = connection.execute("""
            SELECT status, expiry_date
            FROM members
            WHERE member_id = ?
        """, (transaction["member_id"],)).fetchone()

        if member is None or member["status"] != "Active":
            raise ValueError("Member account is not active.")

        expiry = parse_membership_date(member["expiry_date"])
        if expiry is None or expiry < date.today():
            raise ValueError("Membership has expired.")

        current_due_date = date.fromisoformat(
            transaction["due_date"]
        )

        if current_due_date < date.today():
            raise ValueError(
                "Overdue books cannot be renewed. Please return the book first."
            )

        reservation = connection.execute("""
            SELECT reservation_id
            FROM reservations
            WHERE book_id = ?
              AND status IN ('Waiting', 'Ready')
            LIMIT 1
        """, (transaction["book_id"],)).fetchone()

        if reservation:
            raise ValueError(
                "Renewal denied. Another member has reserved this book."
            )

        new_due_date = (
            current_due_date + timedelta(days=additional_days)
        )

        connection.execute("""
            UPDATE transactions
            SET due_date = ?
            WHERE transaction_id = ?
              AND status = 'Issued'
        """, (
            new_due_date.isoformat(),
            transaction_id
        ))

        connection.commit()

        _trigger_email_hook("send_book_return_confirmation", transaction_id)
        if next_reservation:
            _trigger_email_hook(
                "send_reservation_available_notification",
                next_reservation["reservation_id"],
            )

        return (
            "Book renewed successfully!\n"
            f"Transaction ID: {transaction_id}\n"
            f"Previous Due Date: {current_due_date.isoformat()}\n"
            f"New Due Date: {new_due_date.isoformat()}"
        )

    except (ValueError, TypeError) as error:
        connection.rollback()
        return f"Renewal failed: {error}"

    except sqlite3.Error as error:
        connection.rollback()
        return f"Database error: {error}"

    finally:
        connection.close()

     
# ==========================================================
# RECORD FINE PAYMENT
# ==========================================================

def record_fine_payment(
    transaction_id,
    amount_paid,
    payment_method,
    reference_id=None
):

    valid, transaction_id = validate_positive_integer(
        transaction_id, "Transaction ID"
    )

    if not valid:
        return transaction_id

    valid, amount_paid = validate_payment_amount(amount_paid)

    if not valid:
        return amount_paid

    valid, payment_method = validate_required_text(
        payment_method, "Payment method", 30
    )

    if not valid:
        return payment_method

    if reference_id is not None:

        if not isinstance(reference_id, str):
            return "Invalid reference ID."

        reference_id = reference_id.strip() or None

        if reference_id and len(reference_id) > 100:
            return "Reference ID cannot exceed 100 characters."

    connection = connect_db()

    try:

        connection.execute("BEGIN IMMEDIATE")

        transaction = connection.execute("""
            SELECT fine_amount, status
            FROM transactions
            WHERE transaction_id = ?
        """, (transaction_id,)).fetchone()

        if transaction is None:
            raise ValueError("Transaction not found.")

        if transaction["status"] != "Returned":
            raise ValueError(
                "Fine payment is allowed only after book return."
            )

        total_fine = float(transaction["fine_amount"] or 0)

        if total_fine <= 0:
            raise ValueError("No fine is pending for this transaction.")

        payment_data = connection.execute("""
            SELECT COALESCE(SUM(amount_paid), 0)
            FROM fine_payments
            WHERE transaction_id = ?
        """, (transaction_id,)).fetchone()

        total_paid = float(payment_data[0])

        pending = round(total_fine - total_paid, 2)

        if pending <= 0:
            raise ValueError("This fine has already been fully paid.")

        if amount_paid > pending + 0.000001:
            raise ValueError(
                f"Payment exceeds pending fine. "
                f"Pending amount: Rs. {pending:.2f}"
            )

        cursor = connection.execute("""
            INSERT INTO fine_payments (
                transaction_id,
                amount_paid,
                payment_date,
                payment_method,
                reference_id
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            transaction_id,
            amount_paid,
            date.today().isoformat(),
            payment_method,
            reference_id
        ))
        payment_id = cursor.lastrowid

        connection.commit()

        remaining = round(pending - amount_paid, 2)

        _trigger_email_hook(
            "send_payment_confirmation",
            transaction_id,
            amount_paid,
            payment_method,
            remaining,
            payment_id=payment_id,
        )

        return (
            "Fine payment recorded successfully!\n"
            f"Amount Paid: Rs. {amount_paid:.2f}\n"
            f"Remaining Fine: Rs. {remaining:.2f}"
        )

    except ValueError as error:

        connection.rollback()
        return str(error)

    except sqlite3.IntegrityError:

        connection.rollback()
        return "Duplicate reference ID or invalid payment record."

    except sqlite3.Error as error:

        connection.rollback()
        return f"Database error while recording payment: {error}"

    finally:
        connection.close()


# ==========================================================
# FINE PAYMENT SUMMARY
# ==========================================================

def get_fine_payment_summary(transaction_id):

    connection = connect_db()

    try:

        transaction = connection.execute("""
            SELECT fine_amount, status
            FROM transactions
            WHERE transaction_id = ?
        """, (transaction_id,)).fetchone()

        if transaction is None:
            return None

        payment_data = connection.execute("""
            SELECT
                COALESCE(SUM(amount_paid), 0) AS total_paid,
                COUNT(payment_id) AS payment_count
            FROM fine_payments
            WHERE transaction_id = ?
        """, (transaction_id,)).fetchone()

        total_fine = float(transaction["fine_amount"] or 0)
        total_paid = float(payment_data["total_paid"] or 0)

        pending = max(round(total_fine - total_paid, 2), 0)

        return {
            "transaction_id": transaction_id,
            "total_fine": total_fine,
            "total_paid": total_paid,
            "pending_amount": pending,
            "payment_count": payment_data["payment_count"],
            "payment_status": (
                "No Fine" if total_fine <= 0
                else "Paid" if pending <= 0
                else "Partially Paid" if total_paid > 0
                else "Pending"
            )
        }

    finally:
        connection.close()


# ==========================================================
# FINE PAYMENT HISTORY
# ==========================================================

def get_fine_payment_history(transaction_id):

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT
                payment_id,
                transaction_id,
                amount_paid,
                payment_date,
                payment_method,
                reference_id
            FROM fine_payments
            WHERE transaction_id = ?
            ORDER BY payment_id DESC
        """, (transaction_id,)).fetchall()

    finally:
        connection.close()


# ==========================================================
# TRANSACTION HISTORY
# ==========================================================

def get_all_transactions():

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT
                t.transaction_id,
                t.book_id,
                b.title,
                t.member_id,
                m.name AS member_name,
                t.issue_date,
                t.due_date,
                t.return_date,
                t.fine_amount,
                t.status
            FROM transactions t
            JOIN books b ON t.book_id = b.book_id
            JOIN members m ON t.member_id = m.member_id
            ORDER BY t.transaction_id DESC
        """).fetchall()

    finally:
        connection.close()


# ==========================================================
# OVERDUE TRANSACTIONS
# ==========================================================

def get_overdue_transactions():

    connection = connect_db()

    try:

        today = date.today().isoformat()

        return connection.execute("""
            SELECT
                t.transaction_id,
                t.book_id,
                b.title,
                t.member_id,
                m.name AS member_name,
                t.issue_date,
                t.due_date,
                t.status,
                CAST(
                    julianday(?) - julianday(t.due_date)
                    AS INTEGER
                ) AS overdue_days
            FROM transactions t
            JOIN books b ON t.book_id = b.book_id
            JOIN members m ON t.member_id = m.member_id
            WHERE t.status = 'Issued'
              AND t.due_date < ?
            ORDER BY t.due_date ASC
        """, (today, today)).fetchall()

    finally:
        connection.close()


# ==========================================================
# UPDATE BOOK
# ==========================================================

def update_book_in_db(
    book_id,
    title,
    author,
    category,
    isbn,
    publisher,
    total_copies,
    shelf_location,
    language=None
):

    valid, book_id = validate_id(book_id, "Book ID")

    if not valid:
        return False

    valid, title = validate_required_text(title, "Book title")

    if not valid:
        return False

    valid, author = validate_required_text(author, "Author")

    if not valid:
        return False

    valid, total_copies = validate_positive_integer(
        total_copies, "Total copies"
    )

    if not valid:
        return False

    for value in (category, publisher, shelf_location):

        if not isinstance(value, str) or len(value.strip()) > 100:
            return False

    category = category.strip()
    publisher = publisher.strip()
    shelf_location = shelf_location.strip()

    if isbn:
        valid, isbn = validate_id(isbn, "ISBN")

        if not valid:
            return False
    else:
        isbn = None

    connection = connect_db()

    try:

        connection.execute("BEGIN IMMEDIATE")

        book = connection.execute("""
            SELECT total_copies, available_copies
            FROM books
            WHERE book_id = ?
        """, (book_id,)).fetchone()

        if book is None:
            connection.rollback()
            return False

        issued_copies = (
            book["total_copies"] - book["available_copies"]
        )

        if total_copies < issued_copies:
            connection.rollback()
            print(
                f"Cannot reduce total copies below "
                f"the {issued_copies} currently issued copies."
            )
            return False

        available = total_copies - issued_copies

        clean_language = (
            language.strip()[:50]
            if isinstance(language, str) and language.strip()
            else None
        )

        connection.execute("""
            UPDATE books
            SET title = ?,
                author = ?,
                category = ?,
                isbn = ?,
                publisher = ?,
                total_copies = ?,
                available_copies = ?,
                shelf_location = ?,
                language = COALESCE(?, language, 'English')
            WHERE book_id = ?
        """, (
            title,
            author,
            category,
            isbn,
            publisher,
            total_copies,
            available,
            shelf_location,
            clean_language,
            book_id
        ))

        connection.commit()

        return True

    except sqlite3.IntegrityError:

        connection.rollback()
        print("ISBN already exists.")
        return False

    except sqlite3.Error as error:

        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        connection.close()


# ==========================================================
# LIBRARY DASHBOARD STATISTICS
# ==========================================================

def get_library_statistics():

    connection = connect_db()

    try:

        today = date.today().isoformat()

        return connection.execute("""
            SELECT

                (SELECT COUNT(*)
                 FROM books) AS total_books,

                (SELECT COALESCE(SUM(total_copies), 0)
                 FROM books) AS total_copies,

                (SELECT COALESCE(SUM(available_copies), 0)
                 FROM books) AS available_copies,

                (SELECT COALESCE(SUM(total_copies - available_copies), 0)
                 FROM books) AS issued_copies,

                (SELECT COUNT(*)
                 FROM members) AS total_members,

                (SELECT COUNT(*)
                 FROM members
                 WHERE status = 'Active') AS active_members,

                (SELECT COUNT(*)
                 FROM transactions
                 WHERE status = 'Issued') AS currently_issued,

                (SELECT COUNT(*)
                 FROM transactions
                 WHERE status = 'Issued'
                   AND due_date < ?) AS overdue_books,

                (SELECT COALESCE(SUM(fine_amount), 0)
                 FROM transactions
                 WHERE status = 'Returned') AS total_fines

        """, (today,)).fetchone()

    finally:
        connection.close()


# ==========================================================
# CATEGORY ANALYTICS
# ==========================================================

def get_category_statistics():

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT
                COALESCE(NULLIF(TRIM(category), ''), 'Uncategorized') AS category,
                COUNT(*) AS total_titles,
                SUM(total_copies) AS total_copies,
                SUM(available_copies) AS available_copies
            FROM books
            GROUP BY COALESCE(NULLIF(TRIM(category), ''), 'Uncategorized')
            ORDER BY total_titles DESC
        """).fetchall()

    finally:
        connection.close()


# ==========================================================
# MOST BORROWED BOOKS
# ==========================================================

def get_most_borrowed_books():

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT
                b.book_id,
                b.title,
                b.author,
                COUNT(t.transaction_id) AS borrow_count
            FROM transactions t
            JOIN books b ON t.book_id = b.book_id
            GROUP BY b.book_id, b.title, b.author
            ORDER BY borrow_count DESC
            LIMIT 10
        """).fetchall()

    finally:
        connection.close()


# ==========================================================
# MEMBER BORROWING STATISTICS
# ==========================================================

def get_member_borrowing_statistics():

    connection = connect_db()

    try:

        return connection.execute("""
            SELECT
                m.member_id,
                m.name,
                COUNT(t.transaction_id) AS total_borrowed,

                SUM(
                    CASE WHEN t.status = 'Issued'
                    THEN 1 ELSE 0 END
                ) AS currently_issued,

                SUM(
                    CASE WHEN t.status = 'Returned'
                    THEN 1 ELSE 0 END
                ) AS returned_books,

                COALESCE(SUM(t.fine_amount), 0) AS total_fines

            FROM members m

            LEFT JOIN transactions t
                ON m.member_id = t.member_id

            GROUP BY m.member_id, m.name

            ORDER BY total_borrowed DESC
        """).fetchall()

    finally:
        connection.close()


# ==========================================================
# DATABASE INTEGRITY CHECK
# ==========================================================

def check_database_integrity():

    connection = connect_db()

    try:

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        return {
            "integrity_check": [
                row[0] for row in integrity
            ],
            "foreign_key_errors": [
                tuple(row) for row in foreign_keys
            ],
            "status": (
                "Healthy"
                if len(integrity) == 1
                and integrity[0][0] == "ok"
                and not foreign_keys
                else "Issues Found"
            )
        }

    finally:
        connection.close()



# ==========================================================
# LOW STOCK ALERTS
# ==========================================================

def get_low_stock_books(threshold=2):

    connection = connect_db()

    try:
        return connection.execute("""
            SELECT
                book_id,
                title,
                author,
                total_copies,
                available_copies
            FROM books
            WHERE available_copies <= ?
            ORDER BY available_copies ASC, title
        """, (threshold,)).fetchall()

    finally:
        connection.close()

# ==========================================================
# GET ALL MEMBERS
# ==========================================================

def get_all_members():

    connection = connect_db()

    try:
        rows = connection.execute("""
            SELECT *
            FROM members
            ORDER BY member_id
        """).fetchall()

        members = []

        for row in rows:
            member = dict(row)

            try:
                expiry = parse_membership_date(member.get("expiry_date"))

                if (
                    expiry is not None
                    and expiry < date.today()
                    and member.get("status") != "Inactive"
                ):
                    member["status"] = "Expired"

            except (ValueError, TypeError, AttributeError):
                pass

            members.append(member)

        return members

    except sqlite3.Error as error:
        print("Error retrieving members:", error)
        return []

    finally:
        connection.close()


def get_all_reservations():
    connection = connect_db()
    try:
        return connection.execute("""
            SELECT r.reservation_id, r.book_id, b.title,
                   r.member_id, m.name AS member_name,
                   r.reservation_date, r.status
            FROM reservations r
            JOIN books b ON b.book_id = r.book_id
            JOIN members m ON m.member_id = r.member_id
            ORDER BY r.reservation_id DESC
        """).fetchall()
    finally:
        connection.close()


def cancel_reservation_in_db(reservation_id):
    valid, reservation_id = validate_positive_integer(
        reservation_id, "Reservation ID"
    )
    if not valid:
        return reservation_id

    connection = connect_db()
    try:
        connection.execute("BEGIN IMMEDIATE")

        reservation = connection.execute("""
            SELECT reservation_id, book_id, status
            FROM reservations
            WHERE reservation_id = ?
        """, (reservation_id,)).fetchone()

        if reservation is None:
            raise ValueError("Reservation not found.")

        if reservation["status"] not in ("Waiting", "Ready"):
            raise ValueError(
                "Only Waiting or Ready reservations can be cancelled."
            )

        next_waiting = None
        if reservation["status"] == "Ready":
            next_waiting = connection.execute("""
                SELECT reservation_id
                FROM reservations
                WHERE book_id = ? AND status = 'Waiting'
                ORDER BY reservation_id ASC
                LIMIT 1
            """, (reservation["book_id"],)).fetchone()

            if next_waiting:
                connection.execute("""
                    UPDATE reservations
                    SET status = 'Ready',
                        ready_since = ?
                    WHERE reservation_id = ?
                """, (date.today().isoformat(), next_waiting["reservation_id"]))
            else:
                cursor = connection.execute("""
                    UPDATE books
                    SET available_copies = available_copies + 1
                    WHERE book_id = ?
                    AND available_copies < total_copies
                """, (reservation["book_id"],))

                if cursor.rowcount != 1:
                    raise ValueError(
                        "Could not restore book availability."
                    )

        connection.execute("""
            UPDATE reservations
            SET status = 'Cancelled'
            WHERE reservation_id = ?
        """, (reservation_id,))

        connection.commit()

        _trigger_email_hook(
            "send_reservation_cancelled_notification",
            reservation_id,
            reason="Cancelled by library staff.",
            status_label="Cancelled",
        )
        if next_waiting:
            _trigger_email_hook(
                "send_reservation_available_notification",
                next_waiting["reservation_id"],
            )

        return "Reservation cancelled successfully."

    except (ValueError, TypeError) as error:
        connection.rollback()
        return str(error)

    except sqlite3.Error as error:
        connection.rollback()
        return f"Database error: {error}"

    finally:
        connection.close()

def get_member_portal_data(member_id):
    """Fetch profile, borrowing history, reservations and fines."""

    connection = connect_db()

    try:
        member = connection.execute("""
            SELECT *
            FROM members
            WHERE UPPER(member_id) = UPPER(?)
        """, (member_id.strip(),)).fetchone()

        if member is None:
            return None

        canonical_member_id = member["member_id"]

        transactions = connection.execute("""
            SELECT
                t.transaction_id,
                t.book_id,
                b.title,
                b.author,
                COALESCE(NULLIF(b.cover_image, ''), b.cover_url, '') AS cover_image,
                t.issue_date,
                t.due_date,
                t.return_date,
                t.fine_amount,
                t.status,
                COALESCE(SUM(fp.amount_paid), 0) AS amount_paid
            FROM transactions t
            LEFT JOIN books b ON t.book_id = b.book_id
            LEFT JOIN fine_payments fp
                ON t.transaction_id = fp.transaction_id
            WHERE t.member_id = ?
            GROUP BY t.transaction_id
            ORDER BY t.transaction_id DESC
        """, (canonical_member_id,)).fetchall()

        reservations = connection.execute("""
            SELECT
                r.reservation_id,
                r.book_id,
                b.title,
                b.author,
                COALESCE(NULLIF(b.cover_image, ''), b.cover_url, '') AS cover_image,
                r.reservation_date,
                r.status
            FROM reservations r
            LEFT JOIN books b ON r.book_id = b.book_id
            WHERE r.member_id = ?
            ORDER BY r.reservation_id DESC
        """, (canonical_member_id,)).fetchall()

        transaction_data = []
        total_outstanding_fine = 0

        for transaction in transactions:
            item = dict(transaction)

            outstanding = max(
                0,
                round(
                    float(item["fine_amount"] or 0)
                    - float(item["amount_paid"] or 0),
                    2
                )
            )

            item["outstanding_fine"] = outstanding
            total_outstanding_fine += outstanding
            transaction_data.append(item)

        # --------------------------------------------------
        # HYBRID PERSONALIZED BOOK RECOMMENDATIONS (2.0)
        # --------------------------------------------------
        from modules.recommendation_engine import generate_member_recommendations

        rec_result = generate_member_recommendations(connection, canonical_member_id)

        return {
            "member": dict(member),
            "transactions": transaction_data,
            "reservations": [dict(row) for row in reservations],
            "total_outstanding_fine": round(
                total_outstanding_fine, 2
            ),
            "recommendations": rec_result["recommendations"],
            "recommendation_sections": rec_result["sections"],
            "interest_profile": rec_result["interest_profile"],
        }

    finally:
        connection.close()


# ==========================================================
# LIBRARY SETTINGS
# ==========================================================

def _read_library_settings(connection):
    rows = connection.execute("""
        SELECT setting_key, setting_value
        FROM library_settings
    """).fetchall()

    return {
        row["setting_key"]: row["setting_value"]
        for row in rows
    }


def get_library_settings():

    connection = connect_db()

    try:
        return _read_library_settings(connection)

    finally:
        connection.close()


def get_transactions_with_pending_fines():
    """Return returned transactions that still have an unpaid fine balance."""

    connection = connect_db()

    try:
        rows = connection.execute("""
            SELECT
                t.transaction_id,
                t.book_id,
                b.title,
                t.member_id,
                m.name AS member_name,
                t.fine_amount,
                COALESCE(SUM(fp.amount_paid), 0) AS amount_paid
            FROM transactions t
            JOIN books b ON t.book_id = b.book_id
            JOIN members m ON t.member_id = m.member_id
            LEFT JOIN fine_payments fp ON t.transaction_id = fp.transaction_id
            WHERE t.status = 'Returned'
              AND COALESCE(t.fine_amount, 0) > 0
            GROUP BY t.transaction_id
            HAVING ROUND(COALESCE(t.fine_amount, 0) - COALESCE(SUM(fp.amount_paid), 0), 2) > 0
            ORDER BY t.transaction_id DESC
        """).fetchall()

        results = []
        for row in rows:
            item = dict(row)
            total_fine = float(item["fine_amount"] or 0)
            paid = float(item["amount_paid"] or 0)
            item["pending_amount"] = max(round(total_fine - paid, 2), 0.0)
            results.append(item)

        return results

    finally:
        connection.close()


def get_monthly_borrowing_summary():
    """Return monthly borrowing counts for trend display and forecast readiness."""

    connection = connect_db()

    try:
        rows = connection.execute("""
            SELECT
                strftime('%Y-%m', issue_date) AS month,
                COUNT(*) AS borrow_count
            FROM transactions
            WHERE issue_date IS NOT NULL
            GROUP BY strftime('%Y-%m', issue_date)
            ORDER BY month ASC
        """).fetchall()

        return [dict(row) for row in rows]

    finally:
        connection.close()


def update_library_settings(settings):

    allowed_keys = {
        "library_name",
        "fine_per_day",
        "student_limit",
        "teacher_limit",
        "public_limit",
        "loan_period"
    }

    if not isinstance(settings, dict):
        return False, "Invalid settings data."

    if set(settings.keys()) != allowed_keys:
        return False, "Invalid or missing settings."

    valid, library_name = validate_required_text(
        str(settings["library_name"]),
        "Library name",
        100
    )

    if not valid:
        return False, library_name

    try:
        fine_per_day = float(settings["fine_per_day"])

        if not math.isfinite(fine_per_day) or fine_per_day < 0:
            raise ValueError

        limits = {}

        for key in ("student_limit", "teacher_limit", "public_limit", "loan_period"):
            value = str(settings[key]).strip()

            if not re.fullmatch(r"\d+", value) or int(value) <= 0:
                raise ValueError

            limits[key] = int(value)

    except (ValueError, TypeError):
        return False, "Fine and borrowing limits must contain valid numbers."

    values = {
        "library_name": library_name,
        "fine_per_day": str(round(fine_per_day, 2)),
        **{key: str(value) for key, value in limits.items()}
    }

    connection = connect_db()

    try:
        connection.executemany("""
            INSERT INTO library_settings (setting_key, setting_value)
            VALUES (?, ?)
            ON CONFLICT(setting_key)
            DO UPDATE SET setting_value = excluded.setting_value
        """, list(values.items()))

        connection.commit()

        return True, "Library settings updated successfully."

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Could not update settings: {error}"

    finally:
        connection.close()


DEFAULT_EMAIL_SETTINGS = {
    "email_notifications_enabled": "true",
    "due_reminder_days_before": "2",
    "send_due_today_reminder": "true",
    "overdue_reminder_frequency_days": "1",
    "fine_reminder_frequency_days": "3",
    "daily_reminder_hour": "09",
    "daily_reminder_minute": "00",
    "reservation_expiry_days": "3"
}


def get_email_settings():
    """Return email notification settings with safe defaults."""

    settings = dict(DEFAULT_EMAIL_SETTINGS)
    saved = get_library_settings()
    for key in DEFAULT_EMAIL_SETTINGS:
        if key in saved and saved[key] is not None:
            settings[key] = str(saved[key])
    return settings


def update_email_settings(settings):
    """Validate and persist email notification settings."""

    if not isinstance(settings, dict):
        return False, "Invalid notification settings."

    enabled = str(settings.get("email_notifications_enabled", "false")).strip().lower()
    due_today = str(settings.get("send_due_today_reminder", "false")).strip().lower()
    if enabled not in ("true", "false") or due_today not in ("true", "false"):
        return False, "Invalid toggle value for notification settings."

    try:
        due_days = int(str(settings.get("due_reminder_days_before", "")).strip())
        overdue_freq = int(str(settings.get("overdue_reminder_frequency_days", "")).strip())
        fine_freq = int(str(settings.get("fine_reminder_frequency_days", "")).strip())
        res_expiry = int(str(settings.get("reservation_expiry_days", "")).strip())
        hour = int(str(settings.get("daily_reminder_hour", "")).strip())
        minute = int(str(settings.get("daily_reminder_minute", "")).strip())
    except (ValueError, TypeError):
        return False, "Schedule and frequency values must be valid whole numbers."

    if not (1 <= due_days <= 14):
        return False, "Days before due date must be between 1 and 14."
    if not (1 <= overdue_freq <= 30):
        return False, "Overdue reminder frequency must be between 1 and 30 days."
    if not (1 <= fine_freq <= 30):
        return False, "Fine reminder frequency must be between 1 and 30 days."
    if not (1 <= res_expiry <= 30):
        return False, "Reservation expiry days must be between 1 and 30."
    if not (0 <= hour <= 23) or not (0 <= minute <= 59):
        return False, "Schedule time must use valid 24-hour HH:MM values."

    values = {
        "email_notifications_enabled": enabled,
        "due_reminder_days_before": str(due_days),
        "send_due_today_reminder": due_today,
        "overdue_reminder_frequency_days": str(overdue_freq),
        "fine_reminder_frequency_days": str(fine_freq),
        "reservation_expiry_days": str(res_expiry),
        "daily_reminder_hour": f"{hour:02d}",
        "daily_reminder_minute": f"{minute:02d}"
    }

    connection = connect_db()
    try:
        connection.executemany("""
            INSERT INTO library_settings (setting_key, setting_value)
            VALUES (?, ?)
            ON CONFLICT(setting_key)
            DO UPDATE SET setting_value = excluded.setting_value
        """, list(values.items()))
        connection.commit()
        return True, "Email notification settings saved successfully."
    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Could not save notification settings: {error}"
    finally:
        connection.close()


def update_member_email(member_id, email):
    """Validate and update an existing member's email address."""

    if not isinstance(member_id, str) or not member_id.strip():
        return False, "Member ID is required."

    valid, email_result = validate_email(email)
    if not valid:
        return False, email_result

    connection = connect_db()
    try:
        member = connection.execute(
            "SELECT member_id FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id.strip(),)
        ).fetchone()

        if member is None:
            return False, "Member not found."

        connection.execute(
            "UPDATE members SET email = ? WHERE member_id = ?",
            (email_result, member["member_id"])
        )
        connection.commit()
        return True, f"Email updated for member {member['member_id']}."
    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Database error: {error}"
    finally:
        connection.close()


def _trigger_email_hook(func_name, *args, **kwargs):
    """Best-effort dispatch to email_notifications without impacting DB operations."""
    try:
        from modules import email_notifications
        handler = getattr(email_notifications, func_name, None)
        if handler:
            handler(*args, **kwargs)
    except Exception as error:
        print(f"Email notification hook error ({func_name}): {error}")


def record_member_activity(
    member_id,
    activity_type,
    book_id=None,
    search_query=None,
    category=None,
    created_at=None,
):
    """Record private member browsing/search/dismissal activity."""

    if not isinstance(member_id, str) or not member_id.strip():
        return False
    if activity_type not in ("search", "book_view", "dismiss"):
        return False

    connection = connect_db()
    try:
        member = connection.execute(
            "SELECT member_id FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id.strip(),),
        ).fetchone()
        if member is None:
            return False

        canonical_book_id = None
        if isinstance(book_id, str) and book_id.strip():
            book = connection.execute(
                "SELECT book_id, category FROM books WHERE UPPER(book_id) = UPPER(?)",
                (book_id.strip(),),
            ).fetchone()
            if book is None:
                return False
            canonical_book_id = book["book_id"]
            if not category:
                category = book["category"]

        cleaned_query = (
            " ".join(search_query.split())[:120]
            if isinstance(search_query, str) and search_query.strip()
            else None
        )
        if activity_type == "search" and not cleaned_query:
            return False

        timestamp = created_at or datetime.now().isoformat(timespec="seconds")
        connection.execute(
            """
            INSERT INTO member_activity (
                member_id, activity_type, book_id, search_query, category, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                member["member_id"],
                activity_type,
                canonical_book_id,
                cleaned_query,
                category.strip() if isinstance(category, str) and category.strip() else None,
                timestamp,
            ),
        )
        connection.commit()
        return True
    except sqlite3.Error:
        connection.rollback()
        return False
    finally:
        connection.close()


def update_book_cover_in_db(book_id, cover_image, cover_source="manual"):
    """Update a book's cover_image, cover_url, and cover_source."""

    if not isinstance(book_id, str) or not book_id.strip():
        return False

    clean_path = (cover_image or "").strip()[:500]
    clean_source = (cover_source or "manual").strip()[:40]

    connection = connect_db()
    try:
        cursor = connection.execute(
            """
            UPDATE books
            SET cover_image = ?,
                cover_url = ?,
                cover_source = ?
            WHERE UPPER(book_id) = UPPER(?)
            """,
            (clean_path, clean_path, clean_source, book_id.strip()),
        )
        connection.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        connection.rollback()
        return False
    finally:
        connection.close()


def remove_book_cover_in_db(book_id):
    """Clear a book's cover image fields in the database."""

    if not isinstance(book_id, str) or not book_id.strip():
        return False, None

    connection = connect_db()
    try:
        row = connection.execute(
            "SELECT book_id, cover_image FROM books WHERE UPPER(book_id) = UPPER(?)",
            (book_id.strip(),),
        ).fetchone()
        if row is None:
            return False, None

        old_cover = row["cover_image"]
        connection.execute(
            """
            UPDATE books
            SET cover_image = '',
                cover_url = '',
                cover_source = ''
            WHERE book_id = ?
            """,
            (row["book_id"],),
        )
        connection.commit()
        return True, old_cover
    except sqlite3.Error:
        connection.rollback()
        return False, None
    finally:
        connection.close()


def record_recommendation_dismissal(member_id, book_id):
    """Track when a member dismisses a recommended book."""

    if not isinstance(member_id, str) or not isinstance(book_id, str):
        return False

    connection = connect_db()
    try:
        member = connection.execute(
            "SELECT member_id FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id.strip(),),
        ).fetchone()
        book = connection.execute(
            "SELECT book_id, category FROM books WHERE UPPER(book_id) = UPPER(?)",
            (book_id.strip(),),
        ).fetchone()
        if member is None or book is None:
            return False

        now_iso = datetime.now().isoformat(timespec="seconds")
        connection.execute(
            """
            INSERT INTO recommendation_dismissals (
                member_id, book_id, dismiss_count, last_dismissed_at
            )
            VALUES (?, ?, 1, ?)
            ON CONFLICT(member_id, book_id) DO UPDATE SET
                dismiss_count = recommendation_dismissals.dismiss_count + 1,
                last_dismissed_at = excluded.last_dismissed_at
            """,
            (member["member_id"], book["book_id"], now_iso),
        )
        connection.execute(
            """
            INSERT INTO member_activity (
                member_id, activity_type, book_id, category, created_at
            )
            VALUES (?, 'dismiss', ?, ?, ?)
            """,
            (member["member_id"], book["book_id"], book["category"], now_iso),
        )
        connection.commit()
        return True
    except sqlite3.Error:
        connection.rollback()
        return False
    finally:
        connection.close()


def update_book_cover_in_db(book_id, cover_image, cover_source="manual"):
    """Update a book's cover_image, cover_url, and cover_source."""

    if not isinstance(book_id, str) or not book_id.strip():
        return False

    clean_path = (cover_image or "").strip()[:500]
    clean_source = (cover_source or "manual").strip()[:40]

    connection = connect_db()
    try:
        cursor = connection.execute(
            """
            UPDATE books
            SET cover_image = ?,
                cover_url = ?,
                cover_source = ?
            WHERE UPPER(book_id) = UPPER(?)
            """,
            (clean_path, clean_path, clean_source, book_id.strip()),
        )
        connection.commit()
        return cursor.rowcount > 0
    except sqlite3.Error:
        connection.rollback()
        return False
    finally:
        connection.close()


def remove_book_cover_in_db(book_id):
    """Clear a book's cover image fields in the database."""

    if not isinstance(book_id, str) or not book_id.strip():
        return False, None

    connection = connect_db()
    try:
        row = connection.execute(
            "SELECT book_id, cover_image FROM books WHERE UPPER(book_id) = UPPER(?)",
            (book_id.strip(),),
        ).fetchone()
        if row is None:
            return False, None

        old_cover = row["cover_image"]
        connection.execute(
            """
            UPDATE books
            SET cover_image = '',
                cover_url = '',
                cover_source = ''
            WHERE book_id = ?
            """,
            (row["book_id"],),
        )
        connection.commit()
        return True, old_cover
    except sqlite3.Error:
        connection.rollback()
        return False, None
    finally:
        connection.close()

