import os
import smtplib
import sqlite3
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from zoneinfo import ZoneInfo

ENV_PATH = Path(__file__).resolve().parents[2] / ".env"

try:
    from dotenv import load_dotenv
    load_dotenv(ENV_PATH, override=False)
except ImportError:
    load_dotenv = None

_last_env_mtime = ENV_PATH.stat().st_mtime if ENV_PATH.exists() else None

from jinja2 import Environment, FileSystemLoader, select_autoescape

from modules.database_management import (
    connect_db,
    get_email_settings,
    get_library_settings,
    validate_email,
)

IST = ZoneInfo("Asia/Kolkata")
TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

_jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def ist_now():
    """Return the current datetime in Asia/Kolkata."""
    return datetime.now(IST)


def ist_today():
    """Return today's date in Asia/Kolkata."""
    return ist_now().date()


def connect():
    return connect_db()


_PLACEHOLDER_VALUES = {
    "your-library-email@gmail.com",
    "your-16-char-gmail-app-password",
}


def _is_real_credential(value):
    cleaned = (value or "").strip()
    return bool(cleaned) and cleaned not in _PLACEHOLDER_VALUES


def refresh_env_if_updated():
    """Reload .env if the file on disk was modified after process startup."""
    global _last_env_mtime

    if load_dotenv is None or not ENV_PATH.exists():
        return False

    current_mtime = ENV_PATH.stat().st_mtime
    if _last_env_mtime is None or current_mtime != _last_env_mtime:
        load_dotenv(ENV_PATH, override=True)
        _last_env_mtime = current_mtime
        return True

    return False


def get_smtp_status():
    """Return SMTP configuration status without exposing secrets."""

    refresh_env_if_updated()

    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    port_raw = os.getenv("SMTP_PORT", "587").strip() or "587"
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() != "false"
    sender = os.getenv("LIBRARY_EMAIL", "").strip()
    password = os.getenv("LIBRARY_EMAIL_PASSWORD", "")

    sender_ok = _is_real_credential(sender)
    password_ok = _is_real_credential(password)
    configured = sender_ok and password_ok
    return {
        "configured": configured,
        "env_file_exists": ENV_PATH.exists(),
        "smtp_host": host,
        "smtp_port": port_raw,
        "use_tls": use_tls,
        "sender_configured": sender_ok,
        "password_configured": password_ok,
        "sender_masked": _mask_email(sender) if sender_ok else "Not set",
        "timezone": "Asia/Kolkata",
    }


def diagnose_email_config():
    """Safe diagnostic reporting only boolean configuration flags."""
    status = get_smtp_status()
    return {
        "env_file_exists": status["env_file_exists"],
        "email_configured": status["sender_configured"],
        "password_configured": status["password_configured"],
        "smtp_ready": status["configured"],
    }


def _mask_email(email):
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    prefix = local[:2] if len(local) >= 2 else local[:1]
    return f"{prefix}***@{domain}"


def render_email_template(template_name, **context):
    """Render an HTML email template from Code/templates/emails/."""

    settings = get_library_settings()
    library_name = context.pop(
        "library_name",
        settings.get("library_name", "Smart Library"),
    )
    template = _jinja_env.get_template(f"emails/{template_name}")
    return template.render(library_name=library_name, **context)


def send_email_message(receiver, subject, text_body, html_body=None):
    """Send an email over SMTP with TLS. Returns (success, error_message)."""

    refresh_env_if_updated()

    valid, email_or_err = validate_email(receiver or "")
    if not valid:
        return False, email_or_err

    receiver = email_or_err
    sender = os.getenv("LIBRARY_EMAIL", "").strip()
    password = os.getenv("LIBRARY_EMAIL_PASSWORD", "")
    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() != "false"
    from_name = os.getenv("SMTP_FROM_NAME", "").strip()

    try:
        port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    except ValueError:
        return False, "Invalid SMTP_PORT configuration."

    if not _is_real_credential(sender) or not _is_real_credential(password):
        return False, "Email credentials are not configured."

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{from_name} <{sender}>" if from_name else sender
    message["To"] = receiver
    message.set_content(text_body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            if use_tls:
                server.starttls()
            server.login(sender, password)
            server.send_message(message)
        return True, None
    except (smtplib.SMTPException, OSError, ValueError) as error:
        safe_error = str(error).replace(password, "***") if password else str(error)
        return False, safe_error


def send_email(receiver, subject, body):
    """Backward-compatible plain-text email sender returning bool."""
    success, _ = send_email_message(receiver, subject, body)
    return success


def _already_sent(connection, notification_key):
    row = connection.execute(
        """
        SELECT 1
        FROM email_logs
        WHERE notification_key = ?
          AND status = 'Sent'
        LIMIT 1
        """,
        (notification_key,),
    ).fetchone()
    return row is not None


def _within_frequency_window(
    connection, notification_type, loan_id, today_date, frequency_days
):
    if frequency_days <= 1:
        return False

    row = connection.execute(
        """
        SELECT MAX(reminder_date) AS last_sent
        FROM email_logs
        WHERE notification_type = ?
          AND loan_id = ?
          AND status = 'Sent'
        """,
        (notification_type, loan_id),
    ).fetchone()

    if not row or not row["last_sent"]:
        return False

    try:
        last_sent = date.fromisoformat(row["last_sent"])
    except ValueError:
        return False

    return (today_date - last_sent).days < frequency_days


def _log_email_attempt(
    connection,
    *,
    notification_key,
    notification_type,
    member_id,
    recipient_email,
    loan_id,
    reservation_id,
    reminder_date,
    subject,
    status,
    error_message=None,
):
    connection.execute(
        """
        INSERT INTO email_logs (
            notification_key,
            notification_type,
            member_id,
            recipient_email,
            loan_id,
            reservation_id,
            reminder_date,
            subject,
            status,
            error_message,
            created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            notification_key,
            notification_type,
            member_id,
            recipient_email,
            loan_id,
            reservation_id,
            reminder_date,
            subject,
            status,
            error_message,
            ist_now().isoformat(timespec="seconds"),
        ),
    )
    connection.commit()


def dispatch_notification(
    connection,
    *,
    notification_type,
    reference_id,
    reminder_date,
    recipient_email,
    subject,
    text_body,
    html_body=None,
    member_id=None,
    loan_id=None,
    reservation_id=None,
    deduplicate=True,
):
    """Send a notification with duplicate prevention and email_logs audit logging."""

    notification_key = f"{notification_type}:{reference_id}:{reminder_date}"

    if deduplicate and _already_sent(connection, notification_key):
        return False, "Skipped duplicate"

    success, error_msg = send_email_message(
        recipient_email, subject, text_body, html_body
    )

    _log_email_attempt(
        connection,
        notification_key=notification_key,
        notification_type=notification_type,
        member_id=member_id,
        recipient_email=(recipient_email or "").strip(),
        loan_id=loan_id,
        reservation_id=reservation_id,
        reminder_date=reminder_date,
        subject=subject,
        status="Sent" if success else "Failed",
        error_message=error_msg,
    )

    return success, error_msg


# ==========================================================
# AUTOMATED SCHEDULED REMINDERS
# ==========================================================


def _process_upcoming_and_due_today(connection, email_settings, today):
    sent = 0
    failed = 0
    skipped = 0

    days_before = int(email_settings.get("due_reminder_days_before", 2))
    upcoming_date = (today + timedelta(days=days_before)).isoformat()
    today_iso = today.isoformat()

    upcoming_rows = connection.execute(
        """
        SELECT t.transaction_id, t.issue_date, t.due_date,
               m.member_id, m.name, m.email, b.title
        FROM transactions t
        JOIN members m ON m.member_id = t.member_id
        JOIN books b ON b.book_id = t.book_id
        WHERE t.status = 'Issued'
          AND t.due_date = ?
          AND m.email IS NOT NULL
          AND TRIM(m.email) != ''
        """,
        (upcoming_date,),
    ).fetchall()

    for item in upcoming_rows:
        subject = f"Reminder: '{item['title']}' is due in {days_before} days"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Your borrowed book '{item['title']}' (Issued: {item['issue_date']}) "
            f"is due on {item['due_date']} (in {days_before} days).\n\n"
            "Please return or renew it on time.\n\nSmart Library"
        )
        html_body = render_email_template(
            "upcoming_due.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            issue_date=item["issue_date"],
            due_date=item["due_date"],
            days_remaining=days_before,
        )
        ok, msg = dispatch_notification(
            connection,
            notification_type="upcoming_due",
            reference_id=item["transaction_id"],
            reminder_date=today_iso,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            loan_id=item["transaction_id"],
        )
        if ok:
            sent += 1
        elif msg == "Skipped duplicate":
            skipped += 1
        else:
            failed += 1

    if email_settings.get("send_due_today_reminder", "true") == "true":
        due_today_rows = connection.execute(
            """
            SELECT t.transaction_id, t.issue_date, t.due_date,
                   m.member_id, m.name, m.email, b.title
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            JOIN books b ON b.book_id = t.book_id
            WHERE t.status = 'Issued'
              AND t.due_date = ?
              AND m.email IS NOT NULL
              AND TRIM(m.email) != ''
            """,
            (today_iso,),
        ).fetchall()

        for item in due_today_rows:
            subject = f"Due Today: '{item['title']}' must be returned today"
            text_body = (
                f"Hello {item['name']},\n\n"
                f"Your borrowed book '{item['title']}' (Issued: {item['issue_date']}) "
                f"is due today ({item['due_date']}).\n\n"
                "Please return or renew it before closing.\n\nSmart Library"
            )
            html_body = render_email_template(
                "due_today.html",
                subject=subject,
                member_name=item["name"],
                book_title=item["title"],
                issue_date=item["issue_date"],
                due_date=item["due_date"],
            )
            ok, msg = dispatch_notification(
                connection,
                notification_type="due_today",
                reference_id=item["transaction_id"],
                reminder_date=today_iso,
                recipient_email=item["email"],
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                member_id=item["member_id"],
                loan_id=item["transaction_id"],
            )
            if ok:
                sent += 1
            elif msg == "Skipped duplicate":
                skipped += 1
            else:
                failed += 1

    return sent, failed, skipped


def _process_overdue_notifications(connection, email_settings, lib_settings, today):
    sent = 0
    failed = 0
    skipped = 0

    freq_days = int(email_settings.get("overdue_reminder_frequency_days", 1))
    fine_per_day = float(lib_settings.get("fine_per_day", 5))
    today_iso = today.isoformat()

    overdue_rows = connection.execute(
        """
        SELECT t.transaction_id, t.due_date,
               m.member_id, m.name, m.email, b.title
        FROM transactions t
        JOIN members m ON m.member_id = t.member_id
        JOIN books b ON b.book_id = t.book_id
        WHERE t.status = 'Issued'
          AND t.due_date < ?
          AND m.email IS NOT NULL
          AND TRIM(m.email) != ''
        """,
        (today_iso,),
    ).fetchall()

    for item in overdue_rows:
        if _within_frequency_window(
            connection, "overdue_book", item["transaction_id"], today, freq_days
        ):
            skipped += 1
            continue

        due_obj = date.fromisoformat(item["due_date"])
        overdue_days = max((today - due_obj).days, 1)
        estimated_fine = round(overdue_days * fine_per_day, 2)

        subject = f"Overdue Notice: '{item['title']}' ({overdue_days} days late)"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Your borrowed book '{item['title']}' was due on {item['due_date']} "
            f"and is overdue by {overdue_days} day(s).\n"
            f"Estimated accrued fine: Rs. {estimated_fine:.2f}.\n\n"
            "Please return the book as soon as possible.\n\nSmart Library"
        )
        html_body = render_email_template(
            "overdue_book.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            due_date=item["due_date"],
            overdue_days=overdue_days,
            estimated_fine=estimated_fine,
        )
        ok, msg = dispatch_notification(
            connection,
            notification_type="overdue_book",
            reference_id=item["transaction_id"],
            reminder_date=today_iso,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            loan_id=item["transaction_id"],
        )
        if ok:
            sent += 1
        elif msg == "Skipped duplicate":
            skipped += 1
        else:
            failed += 1

    return sent, failed, skipped


def _process_outstanding_fine_reminders(connection, email_settings, today):
    sent = 0
    failed = 0
    skipped = 0

    freq_days = int(email_settings.get("fine_reminder_frequency_days", 3))
    today_iso = today.isoformat()

    fine_rows = connection.execute(
        """
        SELECT
            t.transaction_id,
            b.title,
            m.member_id,
            m.name,
            m.email,
            t.fine_amount,
            COALESCE(SUM(fp.amount_paid), 0) AS amount_paid
        FROM transactions t
        JOIN books b ON b.book_id = t.book_id
        JOIN members m ON m.member_id = t.member_id
        LEFT JOIN fine_payments fp ON fp.transaction_id = t.transaction_id
        WHERE t.status = 'Returned'
          AND COALESCE(t.fine_amount, 0) > 0
          AND m.email IS NOT NULL
          AND TRIM(m.email) != ''
        GROUP BY t.transaction_id
        HAVING ROUND(COALESCE(t.fine_amount, 0) - COALESCE(SUM(fp.amount_paid), 0), 2) > 0
        """
    ).fetchall()

    for item in fine_rows:
        if _within_frequency_window(
            connection, "outstanding_fine", item["transaction_id"], today, freq_days
        ):
            skipped += 1
            continue

        outstanding = round(
            float(item["fine_amount"] or 0) - float(item["amount_paid"] or 0), 2
        )
        subject = f"Outstanding Library Fine Reminder (Rs. {outstanding:.2f})"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"You have an outstanding fine of Rs. {outstanding:.2f} for '{item['title']}' "
            f"(Transaction #{item['transaction_id']}).\n"
            "Payment Instructions: Please visit the library circulation desk to pay via "
            "Cash, UPI, Card, or Bank Transfer.\n\nSmart Library"
        )
        html_body = render_email_template(
            "outstanding_fine.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            transaction_id=item["transaction_id"],
            outstanding_amount=outstanding,
        )
        ok, msg = dispatch_notification(
            connection,
            notification_type="outstanding_fine",
            reference_id=item["transaction_id"],
            reminder_date=today_iso,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            loan_id=item["transaction_id"],
        )
        if ok:
            sent += 1
        elif msg == "Skipped duplicate":
            skipped += 1
        else:
            failed += 1

    return sent, failed, skipped


def _process_reservation_notifications(connection, email_settings, today):
    sent = 0
    failed = 0
    skipped = 0

    expiry_days = int(email_settings.get("reservation_expiry_days", 3))
    today_iso = today.isoformat()

    # 1. Expire old Ready reservations
    ready_rows = connection.execute(
        """
        SELECT r.reservation_id, r.book_id, r.member_id, r.ready_since,
               r.reservation_date, m.name, m.email, b.title
        FROM reservations r
        JOIN members m ON m.member_id = r.member_id
        JOIN books b ON b.book_id = r.book_id
        WHERE r.status = 'Ready'
        """
    ).fetchall()

    for item in ready_rows:
        anchor_str = item["ready_since"] or item["reservation_date"]
        try:
            anchor_date = date.fromisoformat(anchor_str)
        except (TypeError, ValueError):
            continue

        if (today - anchor_date).days >= expiry_days:
            try:
                connection.execute("BEGIN IMMEDIATE")
                cur = connection.execute(
                    """
                    UPDATE reservations
                    SET status = 'Cancelled'
                    WHERE reservation_id = ? AND status = 'Ready'
                    """,
                    (item["reservation_id"],),
                )
                if cur.rowcount == 1:
                    next_waiting = connection.execute(
                        """
                        SELECT reservation_id
                        FROM reservations
                        WHERE book_id = ? AND status = 'Waiting'
                        ORDER BY reservation_id ASC
                        LIMIT 1
                        """,
                        (item["book_id"],),
                    ).fetchone()
                    if next_waiting:
                        connection.execute(
                            """
                            UPDATE reservations
                            SET status = 'Ready', ready_since = ?
                            WHERE reservation_id = ?
                            """,
                            (today_iso, next_waiting["reservation_id"]),
                        )
                    else:
                        connection.execute(
                            """
                            UPDATE books
                            SET available_copies = available_copies + 1
                            WHERE book_id = ? AND available_copies < total_copies
                            """,
                            (item["book_id"],),
                        )
                connection.commit()
            except sqlite3.Error:
                connection.rollback()
                continue

            if item["email"] and item["email"].strip():
                ok, msg = _send_reservation_cancelled_on_conn(
                    connection,
                    item["reservation_id"],
                    reason=f"Pickup window of {expiry_days} day(s) expired.",
                    status_label="Expired",
                    reminder_date=today_iso,
                )
                if ok:
                    sent += 1
                elif msg == "Skipped duplicate":
                    skipped += 1
                else:
                    failed += 1

    # 2. Notify remaining Ready reservations that have not yet been notified
    current_ready = connection.execute(
        """
        SELECT r.reservation_id, r.ready_since, r.reservation_date,
               m.member_id, m.name, m.email, b.title
        FROM reservations r
        JOIN members m ON m.member_id = r.member_id
        JOIN books b ON b.book_id = r.book_id
        WHERE r.status = 'Ready'
          AND m.email IS NOT NULL
          AND TRIM(m.email) != ''
        """
    ).fetchall()

    for item in current_ready:
        ready_anchor = item["ready_since"] or item["reservation_date"] or today_iso
        subject = f"Reserved Book Ready for Pickup: '{item['title']}'"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Your reserved book '{item['title']}' (Reservation #{item['reservation_id']}) "
            f"is ready for pickup. Please collect it within {expiry_days} day(s).\n\nSmart Library"
        )
        html_body = render_email_template(
            "reservation_available.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            reservation_id=item["reservation_id"],
            expiry_days=expiry_days,
        )
        ok, msg = dispatch_notification(
            connection,
            notification_type="reservation_available",
            reference_id=item["reservation_id"],
            reminder_date=ready_anchor,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            reservation_id=item["reservation_id"],
        )
        if ok:
            sent += 1
        elif msg == "Skipped duplicate":
            skipped += 1
        else:
            failed += 1

    return sent, failed, skipped


def run_daily_notifications(force=False):
    """Run all automated daily reminders and return an execution summary."""

    email_settings = get_email_settings()
    if not force and email_settings.get("email_notifications_enabled", "true") != "true":
        return {
            "skipped_disabled": True,
            "sent": 0,
            "failed": 0,
            "skipped_duplicates": 0,
        }

    lib_settings = get_library_settings()
    today = ist_today()
    connection = connect_db()

    try:
        s1, f1, k1 = _process_upcoming_and_due_today(connection, email_settings, today)
        s2, f2, k2 = _process_overdue_notifications(
            connection, email_settings, lib_settings, today
        )
        s3, f3, k3 = _process_outstanding_fine_reminders(connection, email_settings, today)
        s4, f4, k4 = _process_reservation_notifications(connection, email_settings, today)

        summary = {
            "skipped_disabled": False,
            "sent": s1 + s2 + s3 + s4,
            "failed": f1 + f2 + f3 + f4,
            "skipped_duplicates": k1 + k2 + k3 + k4,
            "run_date": today.isoformat(),
        }
        return summary
    finally:
        connection.close()


# ==========================================================
# IMMEDIATE EVENT NOTIFICATION TRIGGERS
# ==========================================================


def send_book_return_confirmation(transaction_id):
    """Send return receipt email after a book is checked in."""

    email_settings = get_email_settings()
    if email_settings.get("email_notifications_enabled", "true") != "true":
        return False, "Notifications disabled"

    connection = connect_db()
    try:
        item = connection.execute(
            """
            SELECT t.transaction_id, t.due_date, t.return_date, t.fine_amount,
                   m.member_id, m.name, m.email, b.title
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            JOIN books b ON b.book_id = t.book_id
            WHERE t.transaction_id = ?
            """,
            (transaction_id,),
        ).fetchone()

        if not item or not (item["email"] or "").strip():
            return False, "No recipient email"

        fine_amount = float(item["fine_amount"] or 0)
        return_date = item["return_date"] or ist_today().isoformat()
        subject = f"Book Return Confirmation: '{item['title']}'"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Your book '{item['title']}' (Transaction #{item['transaction_id']}) "
            f"was returned on {return_date}.\n"
            f"Fine Recorded: Rs. {fine_amount:.2f}\n\nSmart Library"
        )
        html_body = render_email_template(
            "book_return_confirmation.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            transaction_id=item["transaction_id"],
            due_date=item["due_date"],
            return_date=return_date,
            fine_amount=fine_amount,
        )
        return dispatch_notification(
            connection,
            notification_type="book_return_confirmation",
            reference_id=item["transaction_id"],
            reminder_date=return_date,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            loan_id=item["transaction_id"],
        )
    finally:
        connection.close()


def send_payment_confirmation(
    transaction_id, amount_paid, payment_method, remaining_amount, payment_id=None
):
    """Send fine payment receipt email after successful payment."""

    email_settings = get_email_settings()
    if email_settings.get("email_notifications_enabled", "true") != "true":
        return False, "Notifications disabled"

    connection = connect_db()
    try:
        item = connection.execute(
            """
            SELECT t.transaction_id, m.member_id, m.name, m.email, b.title
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            JOIN books b ON b.book_id = t.book_id
            WHERE t.transaction_id = ?
            """,
            (transaction_id,),
        ).fetchone()

        if not item or not (item["email"] or "").strip():
            return False, "No recipient email"

        today_iso = ist_today().isoformat()
        ref_id = f"{transaction_id}-{payment_id or ist_now().strftime('%H%M%S%f')}"
        subject = f"Fine Payment Confirmation (Rs. {float(amount_paid):.2f})"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Thank you for your payment of Rs. {float(amount_paid):.2f} via {payment_method} "
            f"for '{item['title']}' (Transaction #{item['transaction_id']}).\n"
            f"Remaining Balance: Rs. {float(remaining_amount):.2f}\n\nSmart Library"
        )
        html_body = render_email_template(
            "payment_confirmation.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            transaction_id=item["transaction_id"],
            amount_paid=float(amount_paid),
            payment_method=payment_method,
            remaining_amount=float(remaining_amount),
        )
        return dispatch_notification(
            connection,
            notification_type="payment_confirmation",
            reference_id=ref_id,
            reminder_date=today_iso,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            loan_id=item["transaction_id"],
        )
    finally:
        connection.close()


def send_reservation_available_notification(reservation_id):
    """Notify member immediately when a reserved book becomes Ready."""

    email_settings = get_email_settings()
    if email_settings.get("email_notifications_enabled", "true") != "true":
        return False, "Notifications disabled"

    expiry_days = int(email_settings.get("reservation_expiry_days", 3))
    connection = connect_db()
    try:
        item = connection.execute(
            """
            SELECT r.reservation_id, r.ready_since, r.reservation_date,
                   m.member_id, m.name, m.email, b.title
            FROM reservations r
            JOIN members m ON m.member_id = r.member_id
            JOIN books b ON b.book_id = r.book_id
            WHERE r.reservation_id = ?
              AND r.status = 'Ready'
            """,
            (reservation_id,),
        ).fetchone()

        if not item or not (item["email"] or "").strip():
            return False, "No recipient email"

        anchor = item["ready_since"] or item["reservation_date"] or ist_today().isoformat()
        subject = f"Reserved Book Ready for Pickup: '{item['title']}'"
        text_body = (
            f"Hello {item['name']},\n\n"
            f"Your reserved book '{item['title']}' (Reservation #{item['reservation_id']}) "
            f"is now ready for pickup. Please collect it within {expiry_days} day(s).\n\nSmart Library"
        )
        html_body = render_email_template(
            "reservation_available.html",
            subject=subject,
            member_name=item["name"],
            book_title=item["title"],
            reservation_id=item["reservation_id"],
            expiry_days=expiry_days,
        )
        return dispatch_notification(
            connection,
            notification_type="reservation_available",
            reference_id=item["reservation_id"],
            reminder_date=anchor,
            recipient_email=item["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=item["member_id"],
            reservation_id=item["reservation_id"],
        )
    finally:
        connection.close()


def _send_reservation_cancelled_on_conn(
    connection, reservation_id, reason, status_label, reminder_date
):
    item = connection.execute(
        """
        SELECT r.reservation_id, m.member_id, m.name, m.email, b.title
        FROM reservations r
        JOIN members m ON m.member_id = r.member_id
        JOIN books b ON b.book_id = r.book_id
        WHERE r.reservation_id = ?
        """,
        (reservation_id,),
    ).fetchone()

    if not item or not (item["email"] or "").strip():
        return False, "No recipient email"

    subject = f"Reservation {status_label}: '{item['title']}'"
    text_body = (
        f"Hello {item['name']},\n\n"
        f"Your reservation #{item['reservation_id']} for '{item['title']}' "
        f"has been {status_label.lower()}.\nReason: {reason}\n\nSmart Library"
    )
    html_body = render_email_template(
        "reservation_cancelled.html",
        subject=subject,
        member_name=item["name"],
        book_title=item["title"],
        reservation_id=item["reservation_id"],
        reason=reason,
        status_label=status_label,
    )
    return dispatch_notification(
        connection,
        notification_type="reservation_cancelled",
        reference_id=item["reservation_id"],
        reminder_date=reminder_date,
        recipient_email=item["email"],
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        member_id=item["member_id"],
        reservation_id=item["reservation_id"],
    )


def send_reservation_cancelled_notification(
    reservation_id, reason="Cancelled by library staff", status_label="Cancelled"
):
    """Notify member when a reservation is cancelled or expired."""

    email_settings = get_email_settings()
    if email_settings.get("email_notifications_enabled", "true") != "true":
        return False, "Notifications disabled"

    connection = connect_db()
    try:
        return _send_reservation_cancelled_on_conn(
            connection,
            reservation_id,
            reason=reason,
            status_label=status_label,
            reminder_date=ist_today().isoformat(),
        )
    finally:
        connection.close()


def send_test_email(recipient_email):
    """Send a test email from the Admin dashboard and record it in email_logs."""

    valid, email_or_err = validate_email(recipient_email or "")
    if not valid:
        return False, email_or_err

    recipient_email = email_or_err
    today_iso = ist_today().isoformat()
    subject = "Smart Library - Test Email Notification"
    text_body = (
        "Hello,\n\n"
        "This is a test email from Smart Library Management System.\n"
        "If you received this email, your SMTP configuration is working correctly.\n\n"
        "Smart Library"
    )
    html_body = render_email_template(
        "email_base.html",
        subject=subject,
    ).replace(
        "Library Notification",
        "SMTP Test Email Successful",
    )
    # Build clean dedicated HTML for test email
    html_body = (
        "<!DOCTYPE html><html><body style=\"font-family:'Segoe UI',Arial,sans-serif;"
        "background:#f4f6fb;padding:28px;\">"
        "<div style=\"max-width:560px;margin:auto;background:#fff;border-radius:14px;"
        "overflow:hidden;border:1px solid #e2e8f0;\">"
        "<div style=\"background:linear-gradient(120deg,#101d40,#0f766e);padding:24px;color:#fff;\">"
        "<h2 style=\"margin:0;\">Smart Library - Test Email</h2></div>"
        "<div style=\"padding:24px;color:#334155;font-size:15px;line-height:1.6;\">"
        "<p>This test confirms that your Smart Library SMTP configuration is working.</p>"
        f"<p><strong>Timestamp (IST):</strong> {ist_now().strftime('%Y-%m-%d %H:%M:%S %Z')}</p>"
        "</div></div></body></html>"
    )

    connection = connect_db()
    try:
        ref_id = ist_now().strftime("%Y%m%d%H%M%S%f")
        ok, error_msg = dispatch_notification(
            connection,
            notification_type="test_email",
            reference_id=ref_id,
            reminder_date=today_iso,
            recipient_email=recipient_email,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            deduplicate=False,
        )
        if ok:
            return True, f"Test email sent successfully to {recipient_email}."
        return False, f"Failed to send test email: {error_msg}"
    finally:
        connection.close()


# ==========================================================
# DASHBOARD ANALYTICS & LOG QUERIES
# ==========================================================


def get_email_dashboard_metrics():
    """Aggregate delivery stats and pending reminders for Admin dashboard."""

    email_settings = get_email_settings()
    today = ist_today()
    today_iso = today.isoformat()
    days_before = int(email_settings.get("due_reminder_days_before", 2))
    upcoming_iso = (today + timedelta(days=days_before)).isoformat()
    fine_freq = int(email_settings.get("fine_reminder_frequency_days", 3))

    connection = connect_db()
    try:
        counts = connection.execute(
            """
            SELECT
                COUNT(*) AS total_emails,
                SUM(CASE WHEN status = 'Sent' THEN 1 ELSE 0 END) AS successful_deliveries,
                SUM(CASE WHEN status = 'Failed' THEN 1 ELSE 0 END) AS failed_attempts,
                SUM(CASE WHEN notification_type = 'overdue_book' AND status = 'Sent' THEN 1 ELSE 0 END) AS overdue_sent
            FROM email_logs
            """
        ).fetchone()

        active_overdue = connection.execute(
            """
            SELECT COUNT(*)
            FROM transactions
            WHERE status = 'Issued' AND due_date < ?
            """,
            (today_iso,),
        ).fetchone()[0]

        pending_due = connection.execute(
            """
            SELECT COUNT(*)
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            WHERE t.status = 'Issued'
              AND t.due_date IN (?, ?)
              AND m.email IS NOT NULL AND TRIM(m.email) != ''
              AND NOT EXISTS (
                  SELECT 1 FROM email_logs el
                  WHERE el.loan_id = t.transaction_id
                    AND el.reminder_date = ?
                    AND el.notification_type IN ('upcoming_due', 'due_today')
                    AND el.status = 'Sent'
              )
            """,
            (upcoming_iso, today_iso, today_iso),
        ).fetchone()[0]

        pending_overdue = connection.execute(
            """
            SELECT COUNT(*)
            FROM transactions t
            JOIN members m ON m.member_id = t.member_id
            WHERE t.status = 'Issued'
              AND t.due_date < ?
              AND m.email IS NOT NULL AND TRIM(m.email) != ''
              AND NOT EXISTS (
                  SELECT 1 FROM email_logs el
                  WHERE el.loan_id = t.transaction_id
                    AND el.reminder_date = ?
                    AND el.notification_type = 'overdue_book'
                    AND el.status = 'Sent'
              )
            """,
            (today_iso, today_iso),
        ).fetchone()[0]

        pending_fines = connection.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT t.transaction_id
                FROM transactions t
                JOIN members m ON m.member_id = t.member_id
                LEFT JOIN fine_payments fp ON fp.transaction_id = t.transaction_id
                WHERE t.status = 'Returned'
                  AND COALESCE(t.fine_amount, 0) > 0
                  AND m.email IS NOT NULL AND TRIM(m.email) != ''
                GROUP BY t.transaction_id
                HAVING ROUND(COALESCE(t.fine_amount, 0) - COALESCE(SUM(fp.amount_paid), 0), 2) > 0
                   AND NOT EXISTS (
                       SELECT 1 FROM email_logs el
                       WHERE el.loan_id = t.transaction_id
                         AND el.notification_type = 'outstanding_fine'
                         AND el.status = 'Sent'
                         AND julianday(?) - julianday(el.reminder_date) < ?
                   )
            )
            """,
            (today_iso, fine_freq),
        ).fetchone()[0]

        return {
            "total_emails": counts["total_emails"] or 0,
            "successful_deliveries": counts["successful_deliveries"] or 0,
            "failed_attempts": counts["failed_attempts"] or 0,
            "overdue_notifications": counts["overdue_sent"] or 0,
            "active_overdue_loans": active_overdue or 0,
            "pending_reminders": (pending_due or 0) + (pending_overdue or 0) + (pending_fines or 0),
        }
    finally:
        connection.close()


def get_email_logs(
    search="", notification_type="", status="", date_filter="", limit=200
):
    """Fetch filtered email notification history."""

    connection = connect_db()
    try:
        query = """
            SELECT
                el.log_id,
                el.notification_type,
                el.member_id,
                m.name AS member_name,
                el.recipient_email,
                el.loan_id,
                el.reservation_id,
                el.reminder_date,
                el.subject,
                el.status,
                el.error_message,
                el.created_at
            FROM email_logs el
            LEFT JOIN members m ON m.member_id = el.member_id
            WHERE 1=1
        """
        params = []

        if search:
            term = f"%{search.strip()}%"
            query += (
                " AND (el.recipient_email LIKE ? OR el.subject LIKE ? "
                "OR COALESCE(el.member_id, '') LIKE ? OR COALESCE(m.name, '') LIKE ?)"
            )
            params.extend([term, term, term, term])

        if notification_type:
            query += " AND el.notification_type = ?"
            params.append(notification_type.strip())

        if status:
            query += " AND el.status = ?"
            params.append(status.strip())

        if date_filter:
            query += " AND el.reminder_date = ?"
            params.append(date_filter.strip())

        query += " ORDER BY el.log_id DESC LIMIT ?"
        params.append(int(limit))

        return [dict(row) for row in connection.execute(query, params).fetchall()]
    finally:
        connection.close()


if __name__ == "__main__":
    print(run_daily_notifications())
