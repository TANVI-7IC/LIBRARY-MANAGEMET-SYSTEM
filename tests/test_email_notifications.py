import os
import re
import smtplib
import sys
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT_DIR / "Code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

os.environ["DISABLE_SCHEDULER"] = "true"

import modules.database_management as dm  # noqa: E402
import modules.email_notifications as en  # noqa: E402
import modules.notification_scheduler as ns  # noqa: E402
from modules.authentication_management import (  # noqa: E402
    register_member_user,
    register_user,
    setup_first_admin,
)
from modules.reservation_management import reserve_book  # noqa: E402
import app as flask_app  # noqa: E402


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_library.db"
    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    monkeypatch.setenv("LIBRARY_EMAIL", "library-bot@gmail.com")
    monkeypatch.setenv("LIBRARY_EMAIL_PASSWORD", "super-secret-app-pw")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")

    assert dm.initialize_database() is True
    assert setup_first_admin("admin", "AdminPass123")[0]
    assert register_user("staff1", "StaffPass123", "Staff")[0]
    assert register_user("lib1", "LibrarianPass123", "Librarian")[0]

    assert dm.add_book_to_db(
        {
            "book_id": "BK101",
            "title": "Design Patterns",
            "author": "GoF",
            "category": "Software",
            "isbn": "9780201633610",
            "publisher": "Addison-Wesley",
            "total_copies": "2",
            "shelf_location": "S-1",
        }
    )
    assert dm.add_book_to_db(
        {
            "book_id": "BK102",
            "title": "Clean Architecture",
            "author": "Robert Martin",
            "category": "Software",
            "isbn": "9780134494166",
            "publisher": "Prentice Hall",
            "total_copies": "1",
            "shelf_location": "S-2",
        }
    )

    today = en.ist_today()
    assert dm.add_member_to_db(
        {
            "member_id": "M101",
            "name": "Asha Verma",
            "email": "asha@example.com",
            "category": "Student",
            "registration_date": today.isoformat(),
            "validity": "60",
            "expiry_date": (today + timedelta(days=60)).isoformat(),
            "status": "Active",
        }
    )
    assert dm.add_member_to_db(
        {
            "member_id": "M102",
            "name": "Rohan Nair",
            "email": "rohan@example.com",
            "category": "Public",
            "registration_date": today.isoformat(),
            "validity": "60",
            "expiry_date": (today + timedelta(days=60)).isoformat(),
            "status": "Active",
        }
    )
    assert register_member_user("M101", "MemberPass123")[0]

    flask_app.app.config["TESTING"] = True
    return tmp_path


def _mock_smtp_success():
    sent_messages = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            self.host = host
            self.port = port

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self):
            pass

        def login(self, user, pw):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)

    return FakeSMTP, sent_messages


def _login_client(client, username, password):
    resp = client.get("/login")
    token = re.search(
        r'name="csrf_token"\s+value="([^"]+)"', resp.get_data(as_text=True)
    ).group(1)
    return client.post(
        "/login",
        data={"csrf_token": token, "username": username, "password": password},
        follow_redirects=True,
    )


def _extract_csrf(html_text):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_text)
    assert match, "CSRF token not found in HTML"
    return match.group(1)


def test_smtp_config_missing_and_masked(test_env, monkeypatch):
    status = en.get_smtp_status()
    assert status["configured"] is True
    assert status["timezone"] == "Asia/Kolkata"
    assert "super-secret-app-pw" not in str(status)

    monkeypatch.delenv("LIBRARY_EMAIL_PASSWORD", raising=False)
    ok, err = en.send_email_message("asha@example.com", "Hi", "Body")
    assert ok is False
    assert "not configured" in err.lower()

    monkeypatch.setenv("LIBRARY_EMAIL", "your-library-email@gmail.com")
    monkeypatch.setenv("LIBRARY_EMAIL_PASSWORD", "your-16-char-gmail-app-password")
    placeholder_status = en.get_smtp_status()
    assert placeholder_status["configured"] is False
    ok_ph, err_ph = en.send_email_message("asha@example.com", "Hi", "Body")
    assert ok_ph is False
    assert "not configured" in err_ph.lower()

    diag = en.diagnose_email_config()
    assert set(diag.keys()) == {
        "env_file_exists",
        "email_configured",
        "password_configured",
        "smtp_ready",
    }
    assert diag["email_configured"] is False
    assert diag["password_configured"] is False
    assert diag["smtp_ready"] is False


def test_env_hot_reload_on_modification(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "LIBRARY_EMAIL=your-library-email@gmail.com\n"
        "LIBRARY_EMAIL_PASSWORD=your-16-char-gmail-app-password\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(en, "ENV_PATH", env_file)
    monkeypatch.setattr(en, "_last_env_mtime", None)
    monkeypatch.setenv("LIBRARY_EMAIL", "your-library-email@gmail.com")
    monkeypatch.setenv("LIBRARY_EMAIL_PASSWORD", "your-16-char-gmail-app-password")

    assert en.diagnose_email_config()["smtp_ready"] is False

    env_file.write_text(
        "LIBRARY_EMAIL=updated@gmail.com\n"
        "LIBRARY_EMAIL_PASSWORD=abcdefghijklmnop\n",
        encoding="utf-8",
    )
    os.utime(env_file, (env_file.stat().st_atime + 2, env_file.stat().st_mtime + 2))
    diag = en.diagnose_email_config()
    assert diag["email_configured"] is True
    assert diag["password_configured"] is True
    assert diag["smtp_ready"] is True


def test_member_email_update_and_privacy(test_env):
    ok, _ = dm.update_member_email("m101", "asha.new@example.com")
    assert ok is True
    bad, msg = dm.update_member_email("m101", "not-an-email")
    assert bad is False
    assert "valid email" in msg.lower()

    client = flask_app.app.test_client()
    # Staff cannot view or update member emails
    _login_client(client, "staff1", "StaffPass123")
    staff_members = client.get("/members")
    assert staff_members.status_code == 200
    assert b"asha.new@example.com" not in staff_members.data
    assert b"Update Email" not in staff_members.data

    # Admin can view and update member emails
    client.get("/logout")
    _login_client(client, "admin", "AdminPass123")
    admin_members = client.get("/members")
    assert b"asha.new@example.com" in admin_members.data
    csrf = _extract_csrf(admin_members.get_data(as_text=True))
    upd = client.post(
        "/members/update-email",
        data={
            "csrf_token": csrf,
            "member_id": "M101",
            "email": "asha.updated@example.com",
        },
        follow_redirects=True,
    )
    assert b"asha.updated@example.com" in upd.data


def test_due_date_reminders_and_duplicate_prevention(test_env):
    today = en.ist_today()
    FakeSMTP, sent = _mock_smtp_success()

    # 2 days before due + due today (issued via DB then set exact due dates)
    dm.issue_book_to_db("BK101", "M101", (today + timedelta(days=2)).isoformat())
    dm.issue_book_to_db("BK102", "M102", (today + timedelta(days=2)).isoformat())

    conn = dm.connect_db()
    conn.execute("UPDATE transactions SET due_date = ? WHERE book_id = 'BK102'", (today.isoformat(),))
    conn.commit()
    conn.close()

    with patch("modules.email_notifications.smtplib.SMTP", FakeSMTP):
        summary1 = en.run_daily_notifications()
        assert summary1["sent"] == 2
        assert summary1["failed"] == 0

        # Second run on same day must skip duplicates
        summary2 = en.run_daily_notifications()
        assert summary2["sent"] == 0
        assert summary2["skipped_duplicates"] >= 2

    assert len(sent) == 2
    subjects = {m["Subject"] for m in sent}
    assert any("due in 2 days" in s.lower() for s in subjects)
    assert any("due today" in s.lower() for s in subjects)


def test_overdue_frequency_and_returned_exclusion(test_env):
    today = en.ist_today()
    FakeSMTP, sent = _mock_smtp_success()

    dm.update_email_settings(
        {
            "email_notifications_enabled": "true",
            "due_reminder_days_before": "2",
            "send_due_today_reminder": "true",
            "overdue_reminder_frequency_days": "3",
            "fine_reminder_frequency_days": "3",
            "reservation_expiry_days": "3",
            "daily_reminder_hour": "09",
            "daily_reminder_minute": "00",
        }
    )

    dm.issue_book_to_db("BK101", "M101", (today + timedelta(days=5)).isoformat())
    tx_id = dm.get_all_transactions()[0]["transaction_id"]

    conn = dm.connect_db()
    conn.execute(
        "UPDATE transactions SET due_date = ? WHERE transaction_id = ?",
        ((today - timedelta(days=4)).isoformat(), tx_id),
    )
    conn.commit()
    conn.close()

    with patch("modules.email_notifications.smtplib.SMTP", FakeSMTP):
        # Day 0: sends 1 overdue notice
        s1 = en.run_daily_notifications()
        assert s1["sent"] == 1

        # Day +1: skipped due to 3-day frequency
        with patch("modules.email_notifications.ist_today", return_value=today + timedelta(days=1)):
            s2 = en.run_daily_notifications()
            assert s2["sent"] == 0

        # Day +3: sends next overdue notice
        with patch("modules.email_notifications.ist_today", return_value=today + timedelta(days=3)):
            s3 = en.run_daily_notifications()
            assert s3["sent"] == 1

        # Return book -> sends return confirmation; afterwards NO overdue reminders
        dm.return_book_to_db(tx_id)
        count_after_return = len(sent)

        with patch("modules.email_notifications.ist_today", return_value=today + timedelta(days=10)):
            en.run_daily_notifications()
            overdue_logs = en.get_email_logs(notification_type="overdue_book")
            assert len(overdue_logs) == 2  # none sent after return
            assert count_after_return == 3


def test_fine_reminders_never_mark_paid_and_payment_confirmation(test_env):
    today = en.ist_today()
    FakeSMTP, sent = _mock_smtp_success()

    dm.issue_book_to_db("BK101", "M101", (today + timedelta(days=5)).isoformat())
    tx_id = dm.get_all_transactions()[0]["transaction_id"]

    conn = dm.connect_db()
    conn.execute(
        "UPDATE transactions SET due_date = ? WHERE transaction_id = ?",
        ((today - timedelta(days=3)).isoformat(), tx_id),
    )
    conn.commit()
    conn.close()

    with patch("modules.email_notifications.smtplib.SMTP", FakeSMTP):
        dm.return_book_to_db(tx_id)
        s1 = en.run_daily_notifications()
        assert s1["sent"] >= 1

        # Fine MUST remain unpaid after reminder email
        pending = dm.get_transactions_with_pending_fines()
        assert len(pending) == 1
        assert pending[0]["pending_amount"] == 15.0

        # Pay fine -> sends payment confirmation
        pay_res = dm.record_fine_payment(tx_id, 15.0, "UPI", "REF123")
        assert "successfully" in pay_res.lower()
        assert len(dm.get_transactions_with_pending_fines()) == 0

    confirm_logs = en.get_email_logs(notification_type="payment_confirmation")
    assert len(confirm_logs) == 1
    assert confirm_logs[0]["status"] == "Sent"


def test_reservation_available_cancelled_and_expired(test_env):
    today = en.ist_today()
    FakeSMTP, sent = _mock_smtp_success()

    dm.issue_book_to_db("BK102", "M101", (today + timedelta(days=5)).isoformat())
    tx_id = dm.get_all_transactions()[0]["transaction_id"]
    ok, _ = reserve_book("BK102", "M102")
    assert ok is True

    with patch("modules.email_notifications.smtplib.SMTP", FakeSMTP):
        # Return triggers Ready + reservation_available email
        dm.return_book_to_db(tx_id)
        avail_logs = en.get_email_logs(notification_type="reservation_available")
        assert len(avail_logs) == 1

        # Expire Ready reservation by advancing day +4 (expiry=3)
        with patch("modules.email_notifications.ist_today", return_value=today + timedelta(days=4)):
            en.run_daily_notifications()
        cancel_logs = en.get_email_logs(notification_type="reservation_cancelled")
        assert len(cancel_logs) == 1

        # Manual cancellation also sends email
        dm.issue_book_to_db("BK102", "M101", (today + timedelta(days=5)).isoformat())
        reserve_book("BK102", "M102")
        res_id = dm.get_all_reservations()[0]["reservation_id"]
        dm.cancel_reservation_in_db(res_id)
        assert len(en.get_email_logs(notification_type="reservation_cancelled")) == 2


def test_failed_smtp_logged_gracefully(test_env):
    today = en.ist_today()

    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            raise smtplib.SMTPConnectError(421, b"Service unavailable")

    dm.issue_book_to_db("BK101", "M101", (today + timedelta(days=2)).isoformat())
    tx_id = dm.get_all_transactions()[0]["transaction_id"]

    with patch("modules.email_notifications.smtplib.SMTP", BrokenSMTP):
        summary = en.run_daily_notifications()
        assert summary["sent"] == 0
        assert summary["failed"] == 1

        # Return must still succeed even if SMTP is down
        ret = dm.return_book_to_db(tx_id)
        assert "book returned successfully" in ret.lower()

    failed_logs = en.get_email_logs(status="Failed")
    assert len(failed_logs) >= 2
    assert "421" in (failed_logs[0]["error_message"] or "")


def test_admin_email_dashboard_and_scheduler(test_env):
    FakeSMTP, sent = _mock_smtp_success()
    client = flask_app.app.test_client()

    # Unauthorized roles blocked
    _login_client(client, "staff1", "StaffPass123")
    blocked_staff = client.get("/email-notifications", follow_redirects=True)
    assert b"not authorized" in blocked_staff.data

    client.get("/logout")
    _login_client(client, "M101", "MemberPass123")
    blocked_member = client.get("/email-notifications", follow_redirects=True)
    assert b"not authorized" in blocked_member.data

    # Admin authorized + never leaks SMTP password
    client.get("/logout")
    _login_client(client, "admin", "AdminPass123")
    dash = client.get("/email-notifications")
    assert dash.status_code == 200
    html = dash.get_data(as_text=True)
    assert "super-secret-app-pw" not in html
    csrf = _extract_csrf(html)

    with patch("modules.email_notifications.smtplib.SMTP", FakeSMTP):
        test_resp = client.post(
            "/email-notifications",
            data={
                "csrf_token": csrf,
                "action": "send_test",
                "test_email": "verify@example.com",
            },
            follow_redirects=True,
        )
        assert b"Test email sent successfully" in test_resp.data

        upd_resp = client.post(
            "/email-notifications",
            data={
                "csrf_token": csrf,
                "action": "update_settings",
                "email_notifications_enabled": "true",
                "due_reminder_days_before": "3",
                "send_due_today_reminder": "true",
                "overdue_reminder_frequency_days": "2",
                "fine_reminder_frequency_days": "5",
                "reservation_expiry_days": "4",
                "daily_reminder_hour": "10",
                "daily_reminder_minute": "30",
            },
            follow_redirects=True,
        )
        assert b"Email notification settings saved successfully" in upd_resp.data

    # Scheduler test in Asia/Kolkata
    with patch.dict(os.environ, {"DISABLE_SCHEDULER": "false"}):
        sched = ns.start_notification_scheduler()
        assert sched is not None and sched.running
        assert ns.reschedule_notification_job() is True
        st = ns.get_scheduler_status()
        assert st["running"] is True
        assert st["timezone"] == "Asia/Kolkata"
        assert st["hour"] == "10"
        ns.stop_notification_scheduler()
