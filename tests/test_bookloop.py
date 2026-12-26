from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO
import os
import re
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pytest
from werkzeug.datastructures import FileStorage

ROOT_DIR = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT_DIR / "Code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

os.environ["DISABLE_SCHEDULER"] = "true"

import app as flask_app  # noqa: E402
from modules.authentication_management import (  # noqa: E402
    register_member_user,
    setup_first_admin,
)
import modules.book_covers as bc  # noqa: E402
import modules.bookloop_management as blm  # noqa: E402
import modules.bookloop_matching as blmatch  # noqa: E402
import modules.bookloop_notifications as blnotif  # noqa: E402
import modules.database_management as dm  # noqa: E402


def _make_png_bytes(width=120, height=180):
    buf = BytesIO()
    Image.effect_noise((width, height), 45).convert("RGB").save(buf, format="PNG")
    return buf.getvalue()


def _extract_csrf(html_text):
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html_text)
    assert match is not None
    return match.group(1)


def _login_client(client, username, password):
    page = client.get("/login")
    csrf = _extract_csrf(page.data.decode("utf-8"))
    resp = client.post(
        "/login",
        data={"csrf_token": csrf, "username": username, "password": password},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    return resp


@pytest.fixture()
def bl_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_bookloop.db"
    static_dir = tmp_path / "static"
    upload_dir = static_dir / "uploads" / "book_covers"
    upload_dir.mkdir(parents=True, exist_ok=True)
    default_svg = static_dir / "images" / "default_book_cover.svg"
    default_svg.parent.mkdir(parents=True, exist_ok=True)
    default_svg.write_text("<svg></svg>", encoding="utf-8")

    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    monkeypatch.setattr(bc, "STATIC_ABS_DIR", static_dir)
    monkeypatch.setattr(bc, "UPLOAD_ABS_DIR", upload_dir)
    monkeypatch.setattr(bc, "CACHE_FILE", upload_dir / ".cover_cache.json")

    monkeypatch.setenv("LIBRARY_EMAIL", "library.test@gmail.com")
    monkeypatch.setenv("LIBRARY_EMAIL_PASSWORD", "test-app-password-1234")
    monkeypatch.setenv("SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setenv("SMTP_PORT", "587")

    assert dm.initialize_database() is True
    assert setup_first_admin("admin1", "AdminPass123!")[0] is True

    reg_iso = date.today().isoformat()
    for mid, name, email in (
        ("M101", "Aarav Sharma", "aarav.private@example.com"),
        ("M102", "Vikram Patel", "vikram.private@example.com"),
        ("M103", "Priya Nair", "priya.private@example.com"),
    ):
        assert dm.add_member_to_db(
            {
                "member_id": mid,
                "name": name,
                "email": email,
                "category": "Student",
                "registration_date": reg_iso,
                "validity": 365,
            }
        ) is True

    assert register_member_user("M101", "MemberPass123!")[0] is True
    assert register_member_user("M102", "MemberPass123!")[0] is True
    assert register_member_user("M103", "MemberPass123!")[0] is True

    flask_app.app.config["TESTING"] = True
    return {"db_path": db_file, "upload_dir": upload_dir}


def test_create_edit_pause_withdraw_sale_and_exchange_listings(bl_env):
    # Negative price rejected
    ok_neg, msg_neg = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Clean Code",
            "author": "Robert Martin",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "-50",
        },
    )
    assert ok_neg is False
    assert "non-negative" in msg_neg.lower()

    # Create valid Sale listing with PNG upload
    png_file = FileStorage(
        stream=BytesIO(_make_png_bytes()),
        filename="clean_code.png",
        content_type="image/png",
    )
    ok_sale, sale_res = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Clean Code",
            "author": "Robert Martin",
            "isbn": "9780132350884",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "350",
            "description": "Minimal highlights.",
        },
        cover_file=png_file,
    )
    assert ok_sale is True
    sale_id = sale_res["listing_id"]
    detail = blm.get_listing_detail(sale_id)
    assert detail["status"] == "Active"
    assert detail["price"] == 350.0
    assert detail["cover_image"].startswith("uploads/book_covers/BL_")

    # Edit by wrong owner rejected
    ok_other_edit, _ = blm.update_bookloop_listing(
        sale_id,
        "M102",
        {
            "title": "Hacked Title",
            "author": "Someone",
            "category": "Other",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "1",
        },
    )
    assert ok_other_edit is False

    # Edit by owner succeeds
    ok_edit, _ = blm.update_bookloop_listing(
        sale_id,
        "M101",
        {
            "title": "Clean Code (Updated)",
            "author": "Robert Martin",
            "category": "Computer Science & Programming",
            "condition": "Like New",
            "listing_type": "Both",
            "price": "325",
        },
    )
    assert ok_edit is True
    assert blm.get_listing_detail(sale_id)["condition"] == "Like New"

    # Pause -> Resume -> Withdraw
    assert blm.change_listing_status(sale_id, "M101", "Paused")[0] is True
    assert blm.get_listing_detail(sale_id)["status"] == "Paused"
    assert blm.change_listing_status(sale_id, "M101", "Active")[0] is True
    assert blm.change_listing_status(sale_id, "M101", "Withdrawn")[0] is True
    assert blm.get_listing_detail(sale_id)["status"] == "Withdrawn"


def test_purchase_request_dual_confirmation_and_immutability(bl_env):
    ok, sale_res = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Pragmatic Programmer",
            "author": "Andrew Hunt",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "400",
        },
    )
    assert ok is True
    listing_id = sale_res["listing_id"]

    # Self-purchase forbidden
    ok_self, msg_self = blm.create_bookloop_request(listing_id, "M101", "Purchase")
    assert ok_self is False
    assert "own listing" in msg_self.lower()

    # Valid purchase request by M102
    ok_req, req_res = blm.create_bookloop_request(
        listing_id, "M102", "Purchase", message="Meet near library counter."
    )
    assert ok_req is True
    req_id = req_res["request_id"]

    # Duplicate purchase request by M102 rejected
    ok_dup, _ = blm.create_bookloop_request(listing_id, "M102", "Purchase")
    assert ok_dup is False

    # Seller accepts -> creates Accepted transaction & reserves listing
    ok_acc, acc_res = blm.respond_to_bookloop_request(req_id, "M101", "Accept")
    assert ok_acc is True
    tx_id = acc_res["transaction_id"]
    assert blm.get_listing_detail(listing_id)["status"] == "Reserved"

    # Single confirmation by Buyer does NOT mark Completed
    ok_c1, c1 = blm.confirm_bookloop_handover(tx_id, "M102", "Paid cash and took book.")
    assert ok_c1 is True
    assert c1["status"] == "Awaiting Seller Confirmation"

    # Buyer cannot confirm twice
    ok_twice, _ = blm.confirm_bookloop_handover(tx_id, "M102")
    assert ok_twice is False

    # Second confirmation by Seller completes transaction & listing
    ok_c2, c2 = blm.confirm_bookloop_handover(tx_id, "M101", "Handed over copy.")
    assert ok_c2 is True
    assert c2["status"] == "Completed"
    assert blm.get_listing_detail(listing_id)["status"] == "Completed"

    # Completed transaction cannot be reopened or cancelled
    ok_cancel_after, _ = blm.cancel_bookloop_transaction(tx_id, "M101")
    assert ok_cancel_after is False

    # Post-completion review works and updates trust profile
    assert blm.submit_transaction_review(tx_id, "M102", 5, "Smooth offline handover.")[0] is True
    trust = blm.get_member_trust_profile("M101")
    assert trust["completed_transactions"] == 1
    assert trust["completed_purchases"] == 1
    assert trust["avg_rating"] == 5.0


def test_exchange_proposal_reject_withdraw_and_dual_confirmation(bl_env):
    _, l_a = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Atomic Habits",
            "author": "James Clear",
            "category": "Self-Help & Productivity",
            "condition": "Very Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    _, l_b = blm.create_bookloop_listing(
        "M102",
        {
            "title": "Deep Work",
            "author": "Cal Newport",
            "category": "Self-Help & Productivity",
            "condition": "Like New",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    _, l_c = blm.create_bookloop_listing(
        "M103",
        {
            "title": "Design Patterns",
            "author": "GoF",
            "category": "Computer Science & Programming",
            "condition": "Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )

    # M103 proposes and then withdraws pending proposal
    ok_p3, p3 = blm.create_bookloop_request(
        l_a["listing_id"], "M103", "Exchange", offered_listing_id=l_c["listing_id"]
    )
    assert ok_p3 is True
    assert blm.respond_to_bookloop_request(p3["request_id"], "M103", "Withdraw")[0] is True

    # M102 proposes swap; seller M101 confirms first -> Awaiting Buyer Confirmation -> M102 completes
    ok_p2, p2 = blm.create_bookloop_request(
        l_a["listing_id"], "M102", "Exchange", offered_listing_id=l_b["listing_id"]
    )
    assert ok_p2 is True
    ok_acc, acc = blm.respond_to_bookloop_request(p2["request_id"], "M101", "Accept")
    assert ok_acc is True
    tx_id = acc["transaction_id"]

    # Both listings should now be Reserved
    assert blm.get_listing_detail(l_a["listing_id"])["status"] == "Reserved"
    assert blm.get_listing_detail(l_b["listing_id"])["status"] == "Reserved"

    ok_s, s_res = blm.confirm_bookloop_handover(tx_id, "M101")
    assert ok_s is True and s_res["status"] == "Awaiting Buyer Confirmation"
    ok_b, b_res = blm.confirm_bookloop_handover(tx_id, "M102")
    assert ok_b is True and b_res["status"] == "Completed"

    assert blm.get_listing_detail(l_a["listing_id"])["status"] == "Completed"
    assert blm.get_listing_detail(l_b["listing_id"])["status"] == "Completed"

    impact = blm.get_bookloop_impact_metrics()["measured"]
    assert impact["exchange_transactions"] == 1
    assert impact["books_exchanged"] == 2
    assert impact["total_completed_transactions"] == 1
    assert impact["total_books_listed"] == 3


def test_concurrent_request_acceptance_prevents_double_booking(bl_env):
    _, target = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Introduction to Algorithms",
            "author": "CLRS",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "650",
        },
    )
    _, r_m2 = blm.create_bookloop_request(target["listing_id"], "M102", "Purchase")
    _, r_m3 = blm.create_bookloop_request(target["listing_id"], "M103", "Purchase")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(blm.respond_to_bookloop_request, r_m2["request_id"], "M101", "Accept")
        f2 = pool.submit(blm.respond_to_bookloop_request, r_m3["request_id"], "M101", "Accept")
        res1 = f1.result()
        res2 = f2.result()

    outcomes = [res1[0], res2[0]]
    assert outcomes.count(True) == 1
    assert outcomes.count(False) == 1

    conn = dm.connect_db()
    active_tx = conn.execute(
        "SELECT COUNT(*) FROM bookloop_transactions WHERE listing_id = ?",
        (target["listing_id"],),
    ).fetchone()[0]
    conn.close()
    assert active_tx == 1


def test_smart_two_way_exchange_matching_and_empty_safety(bl_env):
    # Empty state yields zero fabricated matches
    assert blmatch.get_smart_exchange_matches("M101") == []

    # Aarav offers Atomic Habits and wants Deep Work
    blm.create_bookloop_listing(
        "M101",
        {
            "title": "Atomic Habits",
            "author": "James Clear",
            "isbn": "9780735211292",
            "category": "Self-Help & Productivity",
            "condition": "Very Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    blm.add_wishlist_item(
        "M101",
        {
            "wanted_title": "Deep Work",
            "wanted_author": "Cal Newport",
            "wanted_category": "Self-Help & Productivity",
            "preferred_condition": "Good",
        },
    )

    # Vikram offers Deep Work and wants Atomic Habits
    blm.create_bookloop_listing(
        "M102",
        {
            "title": "Deep Work",
            "author": "Cal Newport",
            "category": "Self-Help & Productivity",
            "condition": "Like New",
            "listing_type": "Both",
            "price": "250",
        },
    )
    blm.add_wishlist_item(
        "M102",
        {
            "wanted_title": "Atomic Habits",
            "wanted_isbn": "9780735211292",
            "preferred_condition": "Good",
        },
    )

    matches_aarav = blmatch.get_smart_exchange_matches("M101")
    assert len(matches_aarav) == 1
    assert matches_aarav[0]["partner_member_id"] == "M102"
    assert matches_aarav[0]["matched_listing"]["title"] == "Deep Work"
    assert matches_aarav[0]["match_tier"] == "Strong Two-Way Wishlist Match"
    assert "Atomic Habits" in matches_aarav[0]["explanation"]


def test_image_validation_and_email_failure_resilience(bl_env):
    # Disguised non-image rejected
    fake_jpg = FileStorage(
        stream=BytesIO(b"not a real jpeg file bytes"),
        filename="malicious.jpg",
        content_type="image/jpeg",
    )
    ok_fake, err_fake = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Valid Title",
            "author": "Valid Author",
            "category": "Other",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "100",
        },
        cover_file=fake_jpg,
    )
    assert ok_fake is False
    assert "valid" in err_fake.lower()

    # Over-5MB image rejected
    big_png = FileStorage(
        stream=BytesIO(b"0" * (5 * 1024 * 1024 + 50)),
        filename="huge.png",
        content_type="image/png",
    )
    ok_big, err_big = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Big Image Book",
            "author": "Author",
            "category": "Other",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "100",
        },
        cover_file=big_png,
    )
    assert ok_big is False
    assert "5 mb" in err_big.lower()

    # SMTP failure during notification must NOT crash or undo request creation
    _, l_res = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Resilient Book",
            "author": "Author",
            "category": "Other",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "120",
        },
    )
    ok_req, req_res = blm.create_bookloop_request(l_res["listing_id"], "M102", "Purchase")
    assert ok_req is True

    with patch("smtplib.SMTP", side_effect=OSError("SMTP unreachable")):
        ok_mail, err_mail = blnotif.notify_new_request(req_res)
        assert ok_mail is False
        assert "SMTP unreachable" in err_mail

    # Email attempt logged cleanly in email_logs and request still exists
    conn = dm.connect_db()
    log_row = conn.execute(
        "SELECT status, error_message FROM email_logs ORDER BY log_id DESC LIMIT 1"
    ).fetchone()
    req_exists = conn.execute(
        "SELECT status FROM bookloop_requests WHERE request_id = ?",
        (req_res["request_id"],),
    ).fetchone()
    conn.close()
    assert log_row["status"] == "Failed"
    assert req_exists["status"] == "Pending"

    # Successful SMTP send deduplicates on repeat trigger
    with patch("smtplib.SMTP") as mock_smtp:
        mock_server = mock_smtp.return_value.__enter__.return_value
        ok1, _ = blnotif.notify_new_request(req_res)
        ok2, msg2 = blnotif.notify_new_request(req_res)
        assert ok1 is True
        assert ok2 is False and msg2 == "Skipped duplicate"
        assert mock_server.send_message.call_count == 1


def test_http_security_privacy_and_admin_moderation(bl_env):
    _, l_res = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Security Testing Book",
            "author": "Sec Author",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "220",
        },
    )
    listing_id = l_res["listing_id"]

    # Member 2 logs in, views marketplace/detail/trust -> NEVER sees Aarav's private email
    c2 = flask_app.app.test_client()
    _login_client(c2, "M102", "MemberPass123!")

    mkt_resp = c2.get("/bookloop")
    assert b"Security Testing Book" in mkt_resp.data
    assert b"aarav.private@example.com" not in mkt_resp.data

    det_resp = c2.get(f"/bookloop/listing/{listing_id}")
    assert det_resp.status_code == 200
    assert b"aarav.private@example.com" not in det_resp.data

    trust_resp = c2.get("/bookloop/trust/M101")
    assert trust_resp.status_code == 200
    assert b"aarav.private@example.com" not in trust_resp.data

    # Unauthorized edit attempt by M102 returns 403 Forbidden
    edit_page_resp = c2.get(f"/bookloop/listing/{listing_id}/edit")
    assert edit_page_resp.status_code == 403

    # Non-admin member cannot open Admin BookLoop Moderation
    admin_attempt = c2.get("/admin/bookloop")
    assert admin_attempt.status_code == 403

    # CSRF missing rejected with 400
    no_csrf = c2.post(f"/bookloop/listing/{listing_id}/report", data={"reason": "Other"})
    assert no_csrf.status_code == 400

    # Private report submitted cleanly by M102
    csrf_c2 = _extract_csrf(det_resp.data.decode("utf-8"))
    rep_resp = c2.post(
        f"/bookloop/listing/{listing_id}/report",
        data={
            "csrf_token": csrf_c2,
            "reason": "Misleading condition or description",
            "details": "Cover is torn.",
        },
        follow_redirects=True,
    )
    assert b"submitted privately" in rep_resp.data

    # Admin logs in, reviews report, upholds + suspends listing, checks audit log
    c_admin = flask_app.app.test_client()
    _login_client(c_admin, "admin1", "AdminPass123!")

    # Admin cannot create member listings (403)
    admin_sell = c_admin.get("/bookloop/sell")
    assert admin_sell.status_code == 403

    admin_page = c_admin.get("/admin/bookloop")
    assert admin_page.status_code == 200
    assert b"Security Testing Book" in admin_page.data
    assert b"Cover is torn." in admin_page.data

    conn = dm.connect_db()
    report_id = conn.execute("SELECT report_id FROM bookloop_reports LIMIT 1").fetchone()[0]
    conn.close()

    csrf_admin = _extract_csrf(admin_page.data.decode("utf-8"))
    mod_resp = c_admin.post(
        f"/admin/bookloop/report/{report_id}/resolve",
        data={
            "csrf_token": csrf_admin,
            "resolution_status": "Upheld",
            "notes": "Verified misleading condition.",
            "suspend_listing": "1",
        },
        follow_redirects=True,
    )
    assert mod_resp.status_code == 200
    assert blm.get_listing_detail(listing_id)["status"] == "Suspended"

    overview = blm.get_admin_bookloop_overview()
    assert len(overview["moderation_logs"]) >= 2



def test_inactive_listings_filters_and_smart_matching_edge_cases(bl_env):
    # Paused and Withdrawn listings cannot accept requests
    _, l_paused = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Paused Book",
            "author": "Author P",
            "category": "History & Biography",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "150",
        },
    )
    blm.change_listing_status(l_paused["listing_id"], "M101", "Paused")
    assert blm.create_bookloop_request(l_paused["listing_id"], "M102", "Purchase")[0] is False

    # Same-title swap without wishlist must NOT produce a trivial match
    blm.create_bookloop_listing(
        "M101",
        {
            "title": "Same Title Edition",
            "author": "Common Author",
            "category": "Arts & Design",
            "condition": "Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    blm.create_bookloop_listing(
        "M102",
        {
            "title": "Same Title Edition!",
            "author": "Common Author",
            "category": "Arts & Design",
            "condition": "Like New",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    assert blmatch.get_smart_exchange_matches("M101") == []

    # Missing wishlist on other side in non-matching categories yields zero matches
    _, l_m3 = blm.create_bookloop_listing(
        "M103",
        {
            "title": "Linear Algebra Done Right",
            "author": "Sheldon Axler",
            "isbn": "978-3-319-11079-0",
            "category": "Mathematics & Engineering",
            "condition": "Very Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    blm.add_wishlist_item(
        "M101",
        {
            "wanted_title": "Linear Algebra Done Right",
            "wanted_isbn": "9783319110790",
        },
    )
    assert blmatch.get_smart_exchange_matches("M101") == []

    # Adding M103 wishlist wanting M101's normalized title+author creates match; pausing M103 removes it
    _, l_m1_norm = blm.create_bookloop_listing(
        "M101",
        {
            "title": "Design Patterns: Elements",
            "author": "Erich Gamma",
            "category": "Computer Science & Programming",
            "condition": "Very Good",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    blm.add_wishlist_item(
        "M103",
        {
            "wanted_title": "design patterns elements",
            "wanted_author": "erich gamma",
        },
    )
    matches = blmatch.get_smart_exchange_matches("M101")
    assert any(m["partner_member_id"] == "M103" for m in matches)

    blm.change_listing_status(l_m3["listing_id"], "M103", "Paused")
    matches_after_pause = blmatch.get_smart_exchange_matches("M101")
    assert not any(m["partner_member_id"] == "M103" for m in matches_after_pause)


def test_full_e2e_notifications_admin_views_and_completed_protection(bl_env):
    c_admin = flask_app.app.test_client()
    _login_client(c_admin, "admin1", "AdminPass123!")

    c_m1 = flask_app.app.test_client()
    _login_client(c_m1, "M101", "MemberPass123!")

    c_m2 = flask_app.app.test_client()
    _login_client(c_m2, "M102", "MemberPass123!")

    c_m3 = flask_app.app.test_client()
    _login_client(c_m3, "M103", "MemberPass123!")

    with patch("smtplib.SMTP") as mock_smtp:
        mock_smtp.return_value.__enter__.return_value = mock_smtp

        # M101 creates sale book through HTTP form
        sell_page = c_m1.get("/bookloop/sell")
        assert sell_page.status_code == 200
        resp = c_m1.post(
            "/bookloop/sell",
            data={
                "csrf_token": _extract_csrf(sell_page.data.decode("utf-8")),
                "title": "Clean Architecture",
                "author": "Robert Martin",
                "category": "Computer Science & Programming",
                "condition": "Very Good",
                "listing_type": "Sale",
                "price": "380",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert b"Clean Architecture" in resp.data

        listing_id = blm.get_marketplace_listings(search="Clean Architecture")[0]["listing_id"]

        # Admin can view Marketplace and read-only Listing Details without 403, but cannot POST request
        assert c_admin.get("/bookloop").status_code == 200
        assert c_admin.get(f"/bookloop/listing/{listing_id}").status_code == 200
        assert c_admin.post(
            f"/bookloop/listing/{listing_id}",
            data={
                "csrf_token": _extract_csrf(c_admin.get("/admin/bookloop").data.decode("utf-8")),
                "request_type": "Purchase",
            },
        ).status_code == 403

        # M102 and M103 send purchase requests
        det2 = c_m2.get(f"/bookloop/listing/{listing_id}")
        c_m2.post(
            f"/bookloop/listing/{listing_id}",
            data={"csrf_token": _extract_csrf(det2.data.decode("utf-8")), "request_type": "Purchase"},
            follow_redirects=True,
        )
        det3 = c_m3.get(f"/bookloop/listing/{listing_id}")
        c_m3.post(
            f"/bookloop/listing/{listing_id}",
            data={"csrf_token": _extract_csrf(det3.data.decode("utf-8")), "request_type": "Purchase"},
            follow_redirects=True,
        )

        # M101 accepts M102's request (auto-rejecting M103)
        reqs_page = c_m1.get("/bookloop/requests?tab=purchase")
        assert reqs_page.status_code == 200
        m2_req_id = next(
            r["request_id"]
            for r in blm.get_member_requests_overview("M101")["incoming"]
            if r["requester_member_id"] == "M102"
        )
        c_m1.post(
            f"/bookloop/request/{m2_req_id}/respond",
            data={
                "csrf_token": _extract_csrf(reqs_page.data.decode("utf-8")),
                "decision": "Accept",
                "tab": "purchase",
            },
            follow_redirects=True,
        )

        tx_id = blm.get_member_transactions("M101")[0]["transaction_id"]
        # M102 confirms first -> Confirmation required email to M101 -> M101 completes -> Receipt emails
        tx2_page = c_m2.get("/bookloop/transactions")
        c_m2.post(
            f"/bookloop/transactions/{tx_id}/confirm",
            data={"csrf_token": _extract_csrf(tx2_page.data.decode("utf-8"))},
            follow_redirects=True,
        )
        tx1_page = c_m1.get("/bookloop/transactions")
        c_m1.post(
            f"/bookloop/transactions/{tx_id}/confirm",
            data={"csrf_token": _extract_csrf(tx1_page.data.decode("utf-8"))},
            follow_redirects=True,
        )

    # Admin cannot reopen Completed listing
    ok_reopen, _ = blm.admin_moderate_listing(listing_id, "admin1", "Restore", "Attempt")
    assert ok_reopen is False

    # Check email_logs recorded notification types cleanly and never leaked SMTP password
    conn = dm.connect_db()
    rows = conn.execute("SELECT notification_type, status, error_message, subject FROM email_logs").fetchall()
    conn.close()
    logged_types = {r["notification_type"] for r in rows}
    assert "bookloop_purchase_request" in logged_types
    assert "bookloop_request_accepted" in logged_types
    assert "bookloop_request_rejected" in logged_types
    assert "bookloop_confirmation_required" in logged_types
    assert "bookloop_transaction_completed" in logged_types
    for r in rows:
        assert "test-app-password-1234" not in (r["error_message"] or "")
        assert "test-app-password-1234" not in (r["subject"] or "")

    # Impact dashboard & all Member routes load 200
    for route in (
        "/bookloop",
        "/bookloop/sell",
        "/bookloop/exchange",
        "/bookloop/exchange?browse=1",
        "/bookloop/my-listings",
        "/bookloop/requests?tab=purchase",
        "/bookloop/requests?tab=exchange",
        "/bookloop/transactions",
        "/bookloop/matches",
        "/bookloop/impact",
        "/bookloop/trust/M101",
    ):
        assert c_m1.get(route).status_code == 200



def test_enhanced_marketplace_sorting_pagination_exchange_studio_and_tx_detail(bl_env):
    c1 = flask_app.app.test_client()
    _login_client(c1, "M101", "MemberPass123!")

    c2 = flask_app.app.test_client()
    _login_client(c2, "M102", "MemberPass123!")

    c3 = flask_app.app.test_client()
    _login_client(c3, "M103", "MemberPass123!")

    # Create 9 listings to verify sorting & pagination (8 per page -> page 2 has remaining)
    prices = [500, 120, 310, 450, 220, 180, 390, 260, 140]
    created_ids = []
    for idx, p in enumerate(prices, start=1):
        ok, res = blm.create_bookloop_listing(
            "M102" if idx % 2 else "M101",
            {
                "title": f"Sort Book {idx}",
                "author": "Author S",
                "category": "Computer Science & Programming",
                "condition": "New" if idx == 1 else "Good",
                "listing_type": "Sale" if idx > 1 else "Both",
                "price": str(p),
            },
        )
        assert ok is True
        created_ids.append(res["listing_id"])

    # Price ascending sort puts Rs. 120 first and Rs. 500 on page 2
    asc_html = c1.get("/bookloop?sort=price_asc").data.decode("utf-8")
    assert "Load More Books" in asc_html
    p2_html = c1.get("/bookloop?sort=price_asc&page=2").data.decode("utf-8")
    assert "Showing <strong>9</strong> of <strong>9</strong>" in p2_html
    grid_html = p2_html.split('<div class="bl-grid">')[1]
    assert grid_html.index("Sort Book 2") < grid_html.index("Sort Book 1")

    # Mark-as-sold action on My Listings closes listing as Completed
    own_sale_id = created_ids[1]  # M101 owns even indices
    my_page = c1.get("/bookloop/my-listings")
    assert b"Seller Dashboard" in my_page.data
    c1.post(
        f"/bookloop/listing/{own_sale_id}/status",
        data={"csrf_token": _extract_csrf(my_page.data.decode("utf-8")), "action": "Completed"},
        follow_redirects=True,
    )
    assert blm.get_listing_detail(own_sale_id)["status"] == "Completed"

    # Exchange Studio loads cleanly and shows side-by-side swap controls
    blm.create_bookloop_listing(
        "M101",
        {
            "title": "Member 1 Exchange Book",
            "author": "Author Ex1",
            "category": "Science & Technology",
            "condition": "Like New",
            "listing_type": "Exchange",
            "price": "0",
        },
    )
    ex_html = c1.get("/bookloop/exchange").data.decode("utf-8")
    assert "Exchange a Book Studio" in ex_html
    assert "Propose a Side-by-Side Exchange" in ex_html

    # Request status filters & Transaction Detail route with privacy guard
    sale_for_tx = created_ids[0]  # M102 owns idx=1
    _, req = blm.create_bookloop_request(sale_for_tx, "M101", "Purchase", message="Cash")
    _, acc = blm.respond_to_bookloop_request(req["request_id"], "M102", "Accept")
    tx_id = acc["transaction_id"]

    assert b"Accepted" in c1.get("/bookloop/requests?tab=purchase&status=Accepted").data
    tx_det = c1.get(f"/bookloop/transactions/{tx_id}")
    assert tx_det.status_code == 200
    assert tx_id.encode("utf-8") in tx_det.data

    # M103 (non-participant) cannot view M101/M102 transaction detail
    unauth_tx = c3.get(f"/bookloop/transactions/{tx_id}", follow_redirects=False)
    assert unauth_tx.status_code == 302

    # Impact page includes both Measured and Estimated sections clearly labeled
    impact_html = c1.get("/bookloop/impact").data.decode("utf-8")
    assert "Directly Measured Database Records" in impact_html
    assert "Calculated Estimates (Illustrative Only)" in impact_html



def test_seller_hub_draft_related_books_and_smart_matches_recommendations(bl_env):
    c1 = flask_app.app.test_client()
    _login_client(c1, "M101", "MemberPass123!")

    # 1. Save Draft via Seller Hub saves Paused listing in SQLite
    sell_html = c1.get("/bookloop/sell").data.decode("utf-8")
    assert "Save Draft" in sell_html
    resp = c1.post(
        "/bookloop/sell",
        data={
            "csrf_token": _extract_csrf(sell_html),
            "submit_action": "draft",
            "title": "Draft Design Book",
            "author": "Draft Author",
            "category": "Arts & Design",
            "condition": "Very Good",
            "listing_type": "Sale",
            "price": "240",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert b"Draft saved to My Listings" in resp.data
    drafts = blm.get_marketplace_listings(only_owner_id="M101", include_statuses=("Paused",))
    assert any(d["title"] == "Draft Design Book" for d in drafts)

    # 2. Related Books appear on Book Details right column
    _, a1 = blm.create_bookloop_listing(
        "M102",
        {
            "title": "Art Book One",
            "author": "Shared Author",
            "category": "Arts & Design",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "190",
        },
    )
    _, a2 = blm.create_bookloop_listing(
        "M103",
        {
            "title": "Art Book Two",
            "author": "Other Author",
            "category": "Arts & Design",
            "condition": "Like New",
            "listing_type": "Both",
            "price": "280",
        },
    )
    det_html = c1.get(f"/bookloop/listing/{a1['listing_id']}").data.decode("utf-8")
    assert "Related Books" in det_html
    assert "Art Book Two" in det_html

    # 3. Smart Matches shows Recommended Books, Available for Purchase, and Two-Way Exchange sections
    matches_html = c1.get("/bookloop/matches").data.decode("utf-8")
    assert "Potential Two-Way Exchange Matches" in matches_html
    assert "Recommended Books" in matches_html
    assert "Books Available for Purchase" in matches_html



def test_bookloop_design_system_foundation_and_css_assets(bl_env):
    c1 = flask_app.app.test_client()
    _login_client(c1, "M101", "MemberPass123!")

    # Design system CSS & JS static assets serve 200 and define all editorial tokens
    css_resp = c1.get("/static/css/bookloop_design_system.css")
    assert css_resp.status_code == 200
    css_text = css_resp.data.decode("utf-8")
    for token in (
        "--color-background: #F8F7F2",
        "--color-surface: #FFFFFF",
        "--color-primary: #173F35",
        "--color-primary-hover: #225447",
        "--color-secondary: #DDE9DF",
        "--color-accent: #E89B55",
        "--color-text: #252A27",
        "--color-muted: #737C74",
        "--color-border: #E6E5DD",
        "--color-success: #287A51",
        "--color-warning: #B87928",
        "--color-danger: #B94B43",
        "Playfair Display",
        "Manrope",
    ):
        assert token in css_text

    js_resp = c1.get("/static/js/bookloop_ui.js")
    assert js_resp.status_code == 200

    # Showcase route renders every component and bookloop_base shell keeps aria-current & skip link
    ds_resp = c1.get("/bookloop/design-system")
    assert ds_resp.status_code == 200
    ds_html = ds_resp.data.decode("utf-8")
    assert "Skip to main content" in ds_html
    assert "blConfirmBackdrop" in ds_html
    assert "Playfair Display" in ds_html

    mkt_html = c1.get("/bookloop").data.decode("utf-8")
    assert 'aria-current="page"' in mkt_html
