
import hashlib
import secrets
import hmac
from datetime import datetime

from modules.database_management import connect_db


# Password security settings
HASH_ALGORITHM = "sha256"
ITERATIONS = 600000


def hash_password(password):
    """Create a secure password hash with a random salt."""

    salt = secrets.token_bytes(16)

    password_hash = hashlib.pbkdf2_hmac(
        HASH_ALGORITHM,
        password.encode("utf-8"),
        salt,
        ITERATIONS
    )

    return (
        f"pbkdf2_{HASH_ALGORITHM}$"
        f"{ITERATIONS}$"
        f"{salt.hex()}$"
        f"{password_hash.hex()}"
    )


def verify_password(password, stored_hash):
    """Verify a password against its stored hash."""

    try:
        algorithm, iterations, salt_hex, hash_hex = stored_hash.split("$")

        if algorithm != "pbkdf2_sha256":
            return False

        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(hash_hex)

        actual_hash = hashlib.pbkdf2_hmac(
            HASH_ALGORITHM,
            password.encode("utf-8"),
            salt,
            int(iterations)
        )

        return hmac.compare_digest(actual_hash, expected_hash)

    except (ValueError, TypeError):
        return False


def register_user(username, password, role="Staff"):
    """Register a Staff or Librarian account."""

    username = username.strip()

    if not username:
        return False, "Username cannot be empty."

    if len(username) < 3:
        return False, "Username must contain at least 3 characters."

    if not password or len(password) < 8:
        return False, "Password must contain at least 8 characters."

    if role not in ("Staff", "Librarian"):
        return False, "Invalid role. Choose Staff or Librarian."

    password_hash = hash_password(password)

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT username
            FROM users
            WHERE LOWER(username) = LOWER(?)
        """, (username,))

        if cursor.fetchone():
            return False, "Username already exists."

        cursor.execute("""
            INSERT INTO users (
                username, password_hash, role, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            username,
            password_hash,
            role,
            datetime.now().isoformat(timespec="seconds")
        ))

        connection.commit()
        return True, f"{role} account registered successfully!"

    except Exception as error:
        connection.rollback()
        return False, f"Registration failed: {error}"

    finally:
        connection.close()


def register_member_user(member_id, password):
    """Create a login account for an existing active library member."""

    member_id = member_id.strip()

    if not member_id:
        return False, "Member ID cannot be empty."

    if not password or len(password) < 8:
        return False, "Password must contain at least 8 characters."

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT member_id, status, expiry_date
            FROM members
            WHERE UPPER(member_id) = UPPER(?)
        """, (member_id,))

        member = cursor.fetchone()

        if member is None:
            return False, "Member ID does not exist."

        canonical_member_id = member["member_id"]

        if (member["status"] or "").strip().lower() != "active":
            return False, "Only active members can receive portal accounts."

        if member["expiry_date"]:
            expiry_value = member["expiry_date"].strip()
            expiry = None

            for date_format in ("%Y-%m-%d", "%d-%m-%Y"):
                try:
                    expiry = datetime.strptime(
                        expiry_value, date_format
                    ).date()
                    break
                except ValueError:
                    continue

            if expiry is None:
                return False, "Member expiry date is invalid."

            if expiry < datetime.now().date():
                return False, "Membership has expired."

        cursor.execute("""
            SELECT username
            FROM users
            WHERE LOWER(username) = LOWER(?)
        """, (canonical_member_id,))

        if cursor.fetchone():
            return False, "A login account already exists for this Member ID."

        password_hash = hash_password(password)

        cursor.execute("""
            INSERT INTO users (
                username, password_hash, role, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            canonical_member_id,
            password_hash,
            "Member",
            datetime.now().isoformat(timespec="seconds")
        ))

        connection.commit()
        return True, "Member portal account created successfully!"

    except Exception as error:
        connection.rollback()
        return False, f"Member registration failed: {error}"

    finally:
        connection.close()


def login_user(username, password):
    """Authenticate a user."""

    username = username.strip()

    if not username or not password:
        return False, "Username and password are required."

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute("""
            SELECT username, password_hash, role
            FROM users
            WHERE LOWER(username) = LOWER(?)
        """, (username,))

        user = cursor.fetchone()

        if user is None:
            return False, "Invalid username or password."

        if not verify_password(password, user["password_hash"]):
            return False, "Invalid username or password."

        return True, {
            "username": user["username"],
            "role": user["role"]
        }

    finally:
        connection.close()


def setup_first_admin(username, password):
    """Create the first Admin account only once."""

    username = username.strip()

    if not username:
        return False, "Username cannot be empty."

    if len(username) < 3:
        return False, "Username must contain at least 3 characters."

    if not password or len(password) < 8:
        return False, "Password must contain at least 8 characters."

    connection = connect_db()

    try:
        cursor = connection.cursor()
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute(
            "SELECT username FROM users WHERE role = ? LIMIT 1",
            ("Admin",)
        )

        if cursor.fetchone():
            connection.rollback()
            return False, "An Admin account already exists. Setup is disabled."

        cursor.execute("""
            SELECT username
            FROM users
            WHERE LOWER(username) = LOWER(?)
        """, (username,))

        if cursor.fetchone():
            connection.rollback()
            return False, "Username already exists."

        password_hash = hash_password(password)

        cursor.execute("""
            INSERT INTO users (
                username, password_hash, role, created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            username,
            password_hash,
            "Admin",
            datetime.now().isoformat(timespec="seconds")
        ))

        connection.commit()
        return True, "First Admin account created successfully!"

    except Exception as error:
        connection.rollback()
        return False, f"Admin setup failed: {error}"

    finally:
        connection.close()


ROLE_PERMISSIONS = {
    "Admin": [
        "view_books", "search_books", "manage_books",
        "issue_return_books", "manage_members",
        "view_transactions", "view_overdue",
        "view_analytics", "manage_fines",
        "manage_reservations", "manage_users"
    ],

    "Librarian": [
        "view_books", "search_books", "manage_books",
        "issue_return_books", "manage_members",
        "view_transactions", "view_overdue",
        "view_analytics", "manage_fines",
        "manage_reservations"
    ],

    "Staff": [
        "view_books", "search_books", "issue_return_books",
        "view_transactions", "view_overdue"
    ],

    "Member": [
        "view_books", "search_books",
        "view_own_transactions",
        "view_own_reservations",
        "view_own_fines"
    ]
}


def has_permission(role, permission):
    """Check whether a role has permission for an operation."""

    allowed_permissions = ROLE_PERMISSIONS.get(role, [])
    return permission in allowed_permissions


if __name__ == "__main__":

    from getpass import getpass

    print("\n--- FIRST ADMIN SETUP ---")

    username = input("Create Admin username: ").strip()
    password = getpass("Create Admin password: ")
    confirm = getpass("Confirm Admin password: ")

    if password != confirm:
        print("Passwords do not match.")
    else:
        success, message = setup_first_admin(username, password)
        print(message)
