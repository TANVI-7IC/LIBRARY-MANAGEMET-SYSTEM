import os
import sqlite3
import smtplib
from pathlib import Path
from datetime import date, timedelta
from email.message import EmailMessage


DB_PATH = Path(__file__).resolve().parents[1] / "Database" / "library.db"


def connect():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def send_email(receiver, subject, body):
    sender = os.getenv("LIBRARY_EMAIL")
    password = os.getenv("LIBRARY_EMAIL_PASSWORD")

    if not sender or not password:
        print("Email credentials are not configured.")
        return False

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = receiver
    message.set_content(body)

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(sender, password)
            server.send_message(message)

        return True

    except Exception as error:
        print("Email error:", error)
        return False


def prepare_email_database(connection):
    columns = [
        row["name"]
        for row in connection.execute(
            "PRAGMA table_info(members)"
        ).fetchall()
    ]

    if "email" not in columns:
        connection.execute(
            "ALTER TABLE members ADD COLUMN email TEXT"
        )

    connection.execute("""
        CREATE TABLE IF NOT EXISTS email_notification_log (
            notification_key TEXT PRIMARY KEY,
            sent_at TEXT NOT NULL
        )
    """)

    connection.commit()


def send_once(connection, key, receiver, subject, body):
    existing = connection.execute("""
        SELECT notification_key
        FROM email_notification_log
        WHERE notification_key = ?
    """, (key,)).fetchone()

    if existing:
        return

    if send_email(receiver, subject, body):
        connection.execute("""
            INSERT OR IGNORE INTO email_notification_log
            (notification_key, sent_at)
            VALUES (?, ?)
        """, (key, date.today().isoformat()))
        connection.commit()


def run_daily_notifications():
    connection = connect()

    try:
        prepare_email_database(connection)

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        today = date.today().isoformat()

        # DUE TOMORROW
        due_books = connection.execute("""
            SELECT t.transaction_id, t.due_date,
                   m.name, m.email, b.title
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            JOIN books b ON b.book_id = t.book_id
            WHERE t.status = 'Issued'
              AND t.due_date = ?
              AND m.email IS NOT NULL
              AND TRIM(m.email) != ''
        """, (tomorrow,)).fetchall()

        for item in due_books:
            send_once(
                connection,
                f"due:{item['transaction_id']}",
                item["email"],
                "Library Book Due Tomorrow",
                f"Hello {item['name']},\n\n"
                f"Your borrowed book '{item['title']}' "
                f"is due tomorrow ({item['due_date']}).\n\n"
                "Please return or renew it on time.\n\n"
                "Smart Library"
            )

        # OVERDUE BOOKS
        overdue_books = connection.execute("""
            SELECT t.transaction_id, t.due_date,
                   m.name, m.email, b.title
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            JOIN books b ON b.book_id = t.book_id
            WHERE t.status = 'Issued'
              AND t.due_date < ?
              AND m.email IS NOT NULL
              AND TRIM(m.email) != ''
        """, (today,)).fetchall()

        for item in overdue_books:
            send_once(
                connection,
                f"overdue:{item['transaction_id']}:{today}",
                item["email"],
                "Library Book Overdue",
                f"Hello {item['name']},\n\n"
                f"Your book '{item['title']}' was due on "
                f"{item['due_date']} and is overdue.\n\n"
                "Please return it as soon as possible. "
                "Applicable library fines may apply.\n\n"
                "Smart Library"
            )

        # RESERVATION READY
        ready_books = connection.execute("""
            SELECT r.reservation_id, m.name, m.email, b.title
            FROM reservations r
            JOIN members m ON m.member_id = r.member_id
            JOIN books b ON b.book_id = r.book_id
            WHERE r.status = 'Ready'
              AND m.email IS NOT NULL
              AND TRIM(m.email) != ''
        """).fetchall()

        for item in ready_books:
            send_once(
                connection,
                f"reservation:{item['reservation_id']}",
                item["email"],
                "Your Reserved Library Book Is Ready",
                f"Hello {item['name']},\n\n"
                f"Your reserved book '{item['title']}' "
                "is now ready for collection.\n\n"
                "Please visit the library to collect it.\n\n"
                "Smart Library"
            )

        print("Daily email notification process completed.")

    finally:
        connection.close()


if __name__ == "__main__":
    run_daily_notifications()
