import os
import re
import sqlite3
import sys
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT_DIR / "Code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

os.environ["DISABLE_SCHEDULER"] = "true"

import app as flask_app  # noqa: E402
import modules.book_covers as bc  # noqa: E402
import modules.database_management as dm  # noqa: E402
import modules.ebook_management as em  # noqa: E402
from modules.authentication_management import (  # noqa: E402
    register_member_user,
    register_user,
    setup_first_admin,
)


def _make_pdf_bytes(marker=b"Sample E-Book Content"):
    return (
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Count 1 /Kids [3 0 R] >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] >>\nendobj\n% "
        + marker
        + b"\n%%EOF\n"
    )


def _make_png_bytes(width=120, height=160, color=(20, 80, 120)):
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _extract_csrf(html_text):
    match = re.search(
        r'(?:name="csrf_token"\s+value|data-csrf-token)="([^"]+)"',
        html_text,
    )
    assert match, "CSRF token not found in HTML response"
    return match.group(1)


def _login_as(client, username, password):
    client.get("/logout", follow_redirects=False)
    login_page = client.get("/login")
    token = _extract_csrf(login_page.get_data(as_text=True))
    return client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=False,
    )


@pytest.fixture()
def ebook_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_ebooks.db"
    ebook_dir = tmp_path / "DigitalBooks"
    static_dir = tmp_path / "static"
    cover_dir = static_dir / "uploads" / "book_covers"
    cover_dir.mkdir(parents=True, exist_ok=True)
    default_svg = static_dir / "images" / "default_book_cover.svg"
    default_svg.parent.mkdir(parents=True, exist_ok=True)
    default_svg.write_text("<svg></svg>", encoding="utf-8")

    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    monkeypatch.setattr(em, "DB_PATH", str(db_file))
    monkeypatch.setattr(em, "EBOOK_STORAGE", str(ebook_dir))
    monkeypatch.setattr(bc, "STATIC_ABS_DIR", static_dir)
    monkeypatch.setattr(bc, "UPLOAD_ABS_DIR", cover_dir)
    monkeypatch.setattr(bc, "CACHE_FILE", cover_dir / ".cover_cache.json")

    assert dm.initialize_database() is True
    ok, msg = em.initialize_ebook_database()
    assert ok, msg

    assert setup_first_admin("ebook_admin", "AdminPass123")[0]
    assert register_user("ebook_lib", "Librarian123", "Librarian")[0]

    today = date.today()
    for mid, name, email in (
        ("M301", "Alice Reader", "alice@example.com"),
        ("M302", "Bob Reader", "bob@example.com"),
    ):
        assert dm.add_member_to_db(
            {
                "member_id": mid,
                "name": name,
                "email": email,
                "category": "Student",
                "registration_date": today.isoformat(),
                "validity": "180",
                "expiry_date": (today + timedelta(days=180)).isoformat(),
                "status": "Active",
            }
        )
        assert register_member_user(mid, "MemberPass123")[0]

    flask_app.app.config["TESTING"] = True
    return {
        "tmp_path": tmp_path,
        "db_file": db_file,
        "ebook_dir": ebook_dir,
        "cover_dir": cover_dir,
    }


def _upload_and_review(
    client,
    title,
    author="Author Name",
    category="Technology",
    genre="Python",
    description="Reference book",
    isbn="",
    publication_year="2024",
    decision="Approved",
    download_allowed="1",
    cover_bytes=None,
    cover_filename="cover.png",
):
    _login_as(client, "ebook_lib", "Librarian123")
    page = client.get("/ebooks/upload")
    token = _extract_csrf(page.get_data(as_text=True))

    payload = {
        "csrf_token": token,
        "title": title,
        "author": author,
        "category": category,
        "genre": genre,
        "description": description,
        "isbn": isbn,
        "publication_year": publication_year,
        "language": "English",
        "ebook_file": (BytesIO(_make_pdf_bytes(title.encode())), f"{title}.pdf"),
    }
    if cover_bytes is not None:
        payload["cover_image"] = (BytesIO(cover_bytes), cover_filename)

    resp = client.post(
        "/ebooks/upload",
        data=payload,
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert resp.status_code == 302

    submissions = em.get_ebook_submissions()
    hit = next(s for s in submissions if s["title"] == title)
    ebook_id = hit["ebook_id"]

    if decision in ("Approved", "Rejected"):
        _login_as(client, "ebook_admin", "AdminPass123")
        mpage = client.get("/ebooks/manage")
        mtoken = _extract_csrf(mpage.get_data(as_text=True))
        rpayload = {
            "csrf_token": mtoken,
            "ebook_id": ebook_id,
            "decision": decision,
            "rejection_reason": "Incomplete metadata" if decision == "Rejected" else "",
        }
        if download_allowed == "1":
            rpayload["download_allowed"] = "1"
        rresp = client.post("/ebooks/manage", data=rpayload, follow_redirects=False)
        assert rresp.status_code == 302

    client.get("/logout")
    return ebook_id


def test_migration_preserves_legacy_records_and_is_idempotent(tmp_path, monkeypatch):
    db_file = tmp_path / "legacy.db"
    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    monkeypatch.setattr(em, "DB_PATH", str(db_file))
    assert dm.initialize_database() is True

    # Create pre-Phase-2 digital_books table without the 5 new columns
    conn = sqlite3.connect(db_file)
    conn.execute("""
        CREATE TABLE digital_books (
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
            approval_status TEXT NOT NULL DEFAULT 'Pending',
            reviewed_by TEXT,
            reviewed_at TEXT,
            rejection_reason TEXT,
            download_allowed INTEGER NOT NULL DEFAULT 0,
            is_featured INTEGER NOT NULL DEFAULT 0
        )
    """)
    conn.execute("""
        INSERT INTO digital_books (
            ebook_id, title, author, category, original_filename,
            stored_filename, file_size, sha256, uploaded_by, uploaded_role,
            uploaded_at, approval_status, download_allowed
        ) VALUES (
            'EB_LEGACY_01', 'Legacy Volume', 'Ada Lovelace', 'Academic',
            'legacy.pdf', 'EB_LEGACY_01.pdf', 1200, 'abc123',
            'admin', 'Admin', '2026-01-01T10:00:00', 'Approved', 1
        )
    """)
    conn.commit()
    conn.close()

    # Run migration twice
    assert em.initialize_ebook_database()[0] is True
    assert em.initialize_ebook_database()[0] is True

    conn = sqlite3.connect(db_file)
    conn.row_factory = sqlite3.Row
    cols = [r[1] for r in conn.execute("PRAGMA table_info(digital_books)").fetchall()]
    for expected in ("cover_image", "cover_source", "is_published", "page_count", "updated_at"):
        assert expected in cols
    assert len(cols) == len(set(cols))

    shelf_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ebook_bookshelf'"
    ).fetchone()
    assert shelf_exists is not None

    legacy = conn.execute(
        "SELECT * FROM digital_books WHERE ebook_id = 'EB_LEGACY_01'"
    ).fetchone()
    assert legacy["title"] == "Legacy Volume"
    assert legacy["is_published"] == 1
    conn.close()

    books = em.get_approved_ebooks()
    assert any(b["ebook_id"] == "EB_LEGACY_01" for b in books)


def test_upload_validation_pdf_cover_and_genre_consistency(ebook_env, monkeypatch):
    client = flask_app.app.test_client()
    _login_as(client, "ebook_lib", "Librarian123")
    page = client.get("/ebooks/upload")
    html = page.get_data(as_text=True)
    assert 'id="genre"' in html and 'maxlength="80"' in html
    token = _extract_csrf(html)

    # 1. Invalid PDF signature rejected
    bad_pdf = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Fake PDF",
            "author": "Tester",
            "category": "Technology",
            "ebook_file": (BytesIO(b"NOT_A_PDF_HEADER"), "../../evil.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "not a valid PDF" in bad_pdf.get_data(as_text=True)

    # 2. Oversized PDF rejected (using tightened MAX_PDF_SIZE for fast test)
    monkeypatch.setattr(em, "MAX_PDF_SIZE", 128)
    big_pdf = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Oversized PDF",
            "author": "Tester",
            "category": "Technology",
            "ebook_file": (BytesIO(_make_pdf_bytes(b"X" * 300)), "big.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "cannot exceed" in big_pdf.get_data(as_text=True)
    monkeypatch.setattr(em, "MAX_PDF_SIZE", 25 * 1024 * 1024)

    # 3. Genre > 80 chars rejected cleanly (aligned with HTML maxlength=80)
    long_genre = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Long Genre",
            "author": "Tester",
            "category": "Technology",
            "genre": "G" * 81,
            "ebook_file": (BytesIO(_make_pdf_bytes()), "valid.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "80 characters" in long_genre.get_data(as_text=True)

    # 4. Invalid cover image rejected without storing PDF or DB row
    bad_cover = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Bad Cover Book",
            "author": "Tester",
            "category": "Technology",
            "cover_image": (BytesIO(b"not-an-image"), "corrupt.png"),
            "ebook_file": (BytesIO(_make_pdf_bytes()), "valid.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "not a valid" in bad_cover.get_data(as_text=True)
    assert len(em.get_ebook_submissions()) == 0

    # 5. Oversized cover rejected cleanly
    monkeypatch.setattr(bc, "MAX_COVER_BYTES", 50)
    big_cover = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Huge Cover Book",
            "author": "Tester",
            "category": "Technology",
            "cover_image": (BytesIO(_make_png_bytes()), "cover.png"),
            "ebook_file": (BytesIO(_make_pdf_bytes()), "valid.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "5 MB" in big_cover.get_data(as_text=True) or "most 5 MB" in big_cover.get_data(as_text=True)
    assert len(em.get_ebook_submissions()) == 0
    monkeypatch.setattr(bc, "MAX_COVER_BYTES", 5 * 1024 * 1024)

    # 6. Valid PDF + valid PNG cover succeeds with safe UUID filename
    ok_resp = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": "Clean Architecture PDF",
            "author": "Robert Martin",
            "category": "Technology",
            "genre": "Software Design",
            "cover_image": (BytesIO(_make_png_bytes()), "../../weird name.png"),
            "ebook_file": (BytesIO(_make_pdf_bytes()), "../../secret_path.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert ok_resp.status_code == 302
    subs = em.get_ebook_submissions()
    assert len(subs) == 1
    assert subs[0]["approval_status"] == "Pending"
    assert subs[0]["cover_image"].startswith("uploads/book_covers/")
    stored_row = sqlite3.connect(ebook_env["db_file"]).execute(
        "SELECT stored_filename, cover_image FROM digital_books WHERE ebook_id = ?",
        (subs[0]["ebook_id"],),
    ).fetchone()
    assert stored_row[0].startswith("EB") and "/" not in stored_row[0]
    assert os.path.isfile(os.path.join(ebook_env["ebook_dir"], stored_row[0]))


def test_catalogue_visibility_search_filters_sorting_and_sqli_safety(ebook_env):
    client = flask_app.app.test_client()

    id_alpha = _upload_and_review(
        client,
        title="Algorithms Unlocked",
        author="Thomas Cormen",
        category="Academic",
        genre="Algorithms",
        description="Graph theory and shortest paths",
        isbn="9780262518802",
        decision="Approved",
        download_allowed="1",
        cover_bytes=_make_png_bytes(),
    )
    id_zeta = _upload_and_review(
        client,
        title="Zeta Data Handbook",
        author="Grace Hopper",
        category="Technology",
        genre="Systems",
        description="Distributed storage engines",
        isbn="9781111111111",
        decision="Approved",
        download_allowed="0",
    )
    id_pending = _upload_and_review(
        client, title="Pending Secret Draft", decision=None
    )
    id_rejected = _upload_and_review(
        client, title="Rejected Draft", decision="Rejected"
    )
    id_unpub = _upload_and_review(
        client, title="Unpublished Edition", decision="Approved"
    )

    # Mark id_zeta featured, unpublish id_unpub, and record real reading history on id_zeta
    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_featured = 1 WHERE ebook_id = ?", (id_zeta,))
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (id_unpub,))
    conn.execute(
        """
        INSERT INTO ebook_reading_history (
            ebook_id, user_id, user_role, first_opened_at, last_opened_at,
            reading_sessions, current_page, completion_percentage
        ) VALUES (?, 'M301', 'Member', '2026-12-01T10:00:00', '2026-12-02T10:00:00', 5, 14, 50.0)
        """,
        (id_zeta,),
    )
    conn.commit()
    conn.close()

    _login_as(client, "M301", "MemberPass123")
    cat_html = client.get("/ebooks").get_data(as_text=True)
    assert "Algorithms Unlocked" in cat_html
    assert "Zeta Data Handbook" in cat_html
    assert "Pending Secret Draft" not in cat_html
    assert "Rejected Draft" not in cat_html
    assert "Unpublished Edition" not in cat_html
    # Real progress chip only appears for id_zeta
    assert "Resume at Page 14" in cat_html

    # Search by description & ISBN
    assert "Algorithms Unlocked" in client.get("/ebooks?search=shortest+paths").get_data(as_text=True)
    assert "Algorithms Unlocked" in client.get("/ebooks?search=9780262518802").get_data(as_text=True)

    # SQL injection attempt must return zero matches rather than bypassing filter
    sqli_html = client.get("/ebooks?search=' OR '1'='1").get_data(as_text=True)
    assert "Algorithms Unlocked" not in sqli_html
    assert "No E-Books Found" in sqli_html

    # Filters: category, download=allowed / restricted, featured=1
    dl_yes = client.get("/ebooks?download=allowed").get_data(as_text=True)
    assert "Algorithms Unlocked" in dl_yes and "Zeta Data Handbook" not in dl_yes

    dl_no = client.get("/ebooks?download=restricted").get_data(as_text=True)
    assert "Zeta Data Handbook" in dl_no and "Algorithms Unlocked" not in dl_no

    feat_html = client.get("/ebooks?featured=1").get_data(as_text=True)
    assert "Zeta Data Handbook" in feat_html and "Algorithms Unlocked" not in feat_html

    # Sorting: title A-Z vs featured/most_read
    title_sorted = client.get("/ebooks?sort=title").get_data(as_text=True)
    assert title_sorted.index("Algorithms Unlocked") < title_sorted.index("Zeta Data Handbook")

    most_read = client.get("/ebooks?sort=most_read").get_data(as_text=True)
    assert most_read.index("Zeta Data Handbook") < most_read.index("Algorithms Unlocked")


def test_ebook_detail_visibility_security_and_download_controls(ebook_env):
    client = flask_app.app.test_client()

    id_dl = _upload_and_review(
        client, title="Open Access Guide", decision="Approved", download_allowed="1"
    )
    id_nodl = _upload_and_review(
        client, title="Read Only Handbook", decision="Approved", download_allowed="0"
    )
    id_pending = _upload_and_review(client, title="Hidden Pending", decision=None)
    id_rejected = _upload_and_review(client, title="Hidden Rejected", decision="Rejected")
    id_unpub = _upload_and_review(client, title="Hidden Unpub", decision="Approved")

    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (id_unpub,))
    conn.commit()
    conn.close()

    # Unauthenticated redirected to login
    assert client.get(f"/ebooks/{id_dl}").status_code == 302

    _login_as(client, "M301", "MemberPass123")

    # Downloadable book shows Download PDF and hides internal paths
    ok_html = client.get(f"/ebooks/{id_dl}").get_data(as_text=True)
    assert "Open Access Guide" in ok_html
    assert f"/ebooks/download/{id_dl}" in ok_html
    assert "DigitalBooks" not in ok_html
    assert f"{id_dl}.pdf" not in ok_html

    # Restricted book hides download button
    nodl_html = client.get(f"/ebooks/{id_nodl}").get_data(as_text=True)
    assert "Read Only Handbook" in nodl_html
    assert f"/ebooks/download/{id_nodl}" not in nodl_html
    assert "Downloads are disabled" in nodl_html

    # Pending, rejected, unpublished, and malformed IDs return 404
    for blocked in (id_pending, id_rejected, id_unpub, "NO_SUCH_BOOK", "../secret"):
        assert client.get(f"/ebooks/{blocked}").status_code == 404


def test_bookshelf_save_remove_privacy_and_csrf(ebook_env):
    client = flask_app.app.test_client()
    id_pub = _upload_and_review(client, title="Shelf Ready Book", decision="Approved")
    id_pending = _upload_and_review(client, title="Shelf Pending Book", decision=None)

    # Unauthenticated POST without CSRF fails 400 (CSRF runs before login)
    assert client.post(f"/ebooks/{id_pub}/shelf").status_code == 400

    # Login as Alice (M301)
    _login_as(client, "M301", "MemberPass123")
    detail_html = client.get(f"/ebooks/{id_pub}").get_data(as_text=True)
    csrf_a = _extract_csrf(detail_html)

    # CSRF missing rejected even while logged in
    assert client.post(f"/ebooks/{id_pub}/shelf", data={"user_id": "M302"}).status_code == 400

    # Save to Alice's shelf (including spoofed user_id in form - must be ignored)
    save_resp = client.post(
        f"/ebooks/{id_pub}/shelf",
        data={"csrf_token": csrf_a, "user_id": "M302", "next_view": "detail"},
        follow_redirects=True,
    )
    assert save_resp.status_code == 200
    assert "Remove from Bookshelf" in save_resp.get_data(as_text=True)

    # Verify DB scoped strictly to M301 and zero rows for M302
    conn = sqlite3.connect(ebook_env["db_file"])
    rows = conn.execute("SELECT user_id, ebook_id FROM ebook_bookshelf").fetchall()
    assert rows == [("M301", id_pub)]

    # Direct duplicate insert guard at DB level
    ok_dup, _, saved_flag = em.toggle_ebook_bookshelf(id_pub, "M301", "Member")
    assert ok_dup is True and saved_flag is False  # removed cleanly
    ok_readd, _, saved_again = em.toggle_ebook_bookshelf(id_pub, "M301", "Member")
    assert ok_readd is True and saved_again is True

    # Cannot save pending/non-published book
    bad_shelf = client.post(
        f"/ebooks/{id_pending}/shelf",
        data={"csrf_token": csrf_a},
        follow_redirects=True,
    )
    assert "unavailable or not published" in bad_shelf.get_data(as_text=True)

    # Login as Bob (M302): must NOT see Alice's Saved state, and toggling affects only Bob
    client.get("/logout")
    _login_as(client, "M302", "MemberPass123")
    bob_detail = client.get(f"/ebooks/{id_pub}").get_data(as_text=True)
    assert "Save to Bookshelf" in bob_detail
    assert "Remove from Bookshelf" not in bob_detail

    csrf_b = _extract_csrf(bob_detail)
    client.post(f"/ebooks/{id_pub}/shelf", data={"csrf_token": csrf_b})
    all_rows = conn.execute(
        "SELECT user_id FROM ebook_bookshelf WHERE ebook_id = ? ORDER BY user_id",
        (id_pub,),
    ).fetchall()
    assert [r[0] for r in all_rows] == ["M301", "M302"]
    conn.close()


def test_downloads_permission_and_activity_logging(ebook_env):
    client = flask_app.app.test_client()
    id_dl = _upload_and_review(
        client, title="Downloadable Book", decision="Approved", download_allowed="1"
    )
    id_nodl = _upload_and_review(
        client, title="Restricted Book", decision="Approved", download_allowed="0"
    )
    id_unpub = _upload_and_review(
        client, title="Unpublished Book", decision="Approved", download_allowed="1"
    )

    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (id_unpub,))
    conn.commit()

    # Unauthenticated download blocked and not logged
    assert client.get(f"/ebooks/download/{id_dl}").status_code == 302
    assert conn.execute("SELECT COUNT(*) FROM ebook_downloads").fetchone()[0] == 0

    _login_as(client, "M301", "MemberPass123")

    # Disabled download blocked and not logged
    blocked = client.get(f"/ebooks/download/{id_nodl}")
    assert blocked.status_code == 302
    assert conn.execute("SELECT COUNT(*) FROM ebook_downloads").fetchone()[0] == 0

    # Unpublished download blocked and not logged
    blocked_unpub = client.get(f"/ebooks/download/{id_unpub}")
    assert blocked_unpub.status_code == 302
    assert conn.execute("SELECT COUNT(*) FROM ebook_downloads").fetchone()[0] == 0

    # Authorized download succeeds and records canonical user download log
    ok_dl = client.get(f"/ebooks/download/{id_dl}")
    assert ok_dl.status_code == 200
    assert ok_dl.mimetype == "application/pdf"
    assert "attachment" in ok_dl.headers.get("Content-Disposition", "").lower()

    logs = conn.execute(
        "SELECT ebook_id, user_id, user_role FROM ebook_downloads"
    ).fetchall()
    assert logs == [(id_dl, "M301", "Member")]
    conn.close()


# ==========================================
# PHASE 3: PYMUPDF READER, SEARCH, PROGRESS & BOOKMARKS
# ==========================================

def _make_multipage_pdf_bytes(page_texts):
    import pymupdf
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page(width=400, height=560)
        page.insert_text((48, 72), text, fontsize=14)
    data = doc.tobytes()
    doc.close()
    return data


def _make_scanned_image_pdf_bytes():
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=400)
    page.insert_image(pymupdf.Rect(20, 20, 280, 380), stream=_make_png_bytes(160, 220))
    data = doc.tobytes()
    doc.close()
    return data


def _upload_custom_pdf_and_approve(client, title, pdf_bytes, download_allowed="0"):
    _login_as(client, "ebook_lib", "Librarian123")
    up_html = client.get("/ebooks/upload").get_data(as_text=True)
    token = _extract_csrf(up_html)
    resp = client.post(
        "/ebooks/upload",
        data={
            "csrf_token": token,
            "title": title,
            "author": "PyMuPDF Author",
            "category": "Technology",
            "ebook_file": (BytesIO(pdf_bytes), f"{title}.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    hit = next(s for s in em.get_ebook_submissions() if s["title"] == title)
    eid = hit["ebook_id"]

    _login_as(client, "ebook_admin", "AdminPass123")
    mpage = client.get("/ebooks/manage").get_data(as_text=True)
    mtoken = _extract_csrf(mpage)
    ap = {
        "csrf_token": mtoken,
        "ebook_id": eid,
        "decision": "Approved",
    }
    if download_allowed == "1":
        ap["download_allowed"] = "1"
    assert client.post("/ebooks/manage", data=ap, follow_redirects=False).status_code == 302
    client.get("/logout")
    return eid


def test_pymupdf_page_rendering_bounds_and_download_protection(ebook_env):
    client = flask_app.app.test_client()
    pdf_bytes = _make_multipage_pdf_bytes([
        "Chapter One: Foundations of Python",
        "Chapter Two: SQLite Transactions",
        "Chapter Three: Library Architecture",
        "Chapter Four: Final Summary",
    ])
    eid_restricted = _upload_custom_pdf_and_approve(
        client, "Restricted Python Reader", pdf_bytes, download_allowed="0"
    )
    eid_pending = _upload_and_review(client, title="Unreviewed Reader Draft", decision=None)
    eid_unpub = _upload_custom_pdf_and_approve(
        client, "Unpublished Reader Vol", pdf_bytes, download_allowed="1"
    )
    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (eid_unpub,))
    # Also confirm ebook_bookmarks table created
    assert conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ebook_bookmarks'"
    ).fetchone() is not None
    conn.commit()
    conn.close()

    # Unauthenticated blocked
    assert client.get(f"/ebooks/read/{eid_restricted}").status_code == 302
    assert client.get(f"/ebooks/reader/{eid_restricted}/page/1").status_code == 302

    _login_as(client, "M301", "MemberPass123")

    # /ebooks/read/<id> renders custom HTML reader and does NOT transmit raw PDF
    reader_resp = client.get(f"/ebooks/read/{eid_restricted}")
    assert reader_resp.status_code == 200
    assert reader_resp.mimetype == "text/html"
    reader_html = reader_resp.get_data(as_text=True)
    assert "Restricted Python Reader" in reader_html
    assert 'data-total-pages="4"' in reader_html
    assert f"/ebooks/download/{eid_restricted}" not in reader_html
    assert f"{eid_restricted}.pdf" not in reader_html
    assert b"%PDF-" not in reader_resp.data

    # Download blocked on restricted book
    assert client.get(f"/ebooks/download/{eid_restricted}").status_code == 302

    # Valid pages 1 (first) & 4 (last) render PNGs with security headers
    for p in (1, 4):
        img_resp = client.get(f"/ebooks/reader/{eid_restricted}/page/{p}")
        assert img_resp.status_code == 200
        assert img_resp.mimetype == "image/png"
        assert img_resp.data[:8] == b"\x89PNG\r\n\x1a\n"
        assert b"%PDF-" not in img_resp.data
        assert img_resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert "no-store" in img_resp.headers.get("Cache-Control", "")

    # Out-of-range, zero, negative, and invalid pages return 404
    for bad_p in ("0", "-1", "5", "999", "abc"):
        assert client.get(f"/ebooks/reader/{eid_restricted}/page/{bad_p}").status_code == 404

    # Pending, unpublished, and nonexistent IDs return 404
    for blocked in (eid_pending, eid_unpub, "NO_BOOK"):
        assert client.get(f"/ebooks/read/{blocked}").status_code == 404
        assert client.get(f"/ebooks/reader/{blocked}/page/1").status_code == 404

    # Corrupt/missing backing PDF handled cleanly without crash
    broken_path = os.path.join(ebook_env["ebook_dir"], f"{eid_restricted}.pdf")
    with open(broken_path, "wb") as fh:
        fh.write(b"corrupted-not-a-pdf")
    em._PAGE_RENDER_CACHE.clear()
    assert client.get(f"/ebooks/reader/{eid_restricted}/page/1").status_code == 404
    os.remove(broken_path)
    assert client.get(f"/ebooks/reader/{eid_restricted}/page/1").status_code == 404


def test_pymupdf_document_search_and_scanned_pdf(ebook_env):
    client = flask_app.app.test_client()
    pdf_bytes = _make_multipage_pdf_bytes([
        "Page 1 mentions database indexing.",
        "Page 2 has unrelated astronomy notes.",
        "Page 3 explains database transactions and locks.",
    ])
    eid_text = _upload_custom_pdf_and_approve(
        client, "Searchable DB Guide", pdf_bytes, download_allowed="0"
    )
    eid_scan = _upload_custom_pdf_and_approve(
        client, "Scanned Image PDF", _make_scanned_image_pdf_bytes(), download_allowed="0"
    )

    _login_as(client, "M301", "MemberPass123")

    # Multi-page match even when download_allowed = 0
    ok_res = client.get(f"/ebooks/reader/{eid_text}/search?q=database")
    assert ok_res.status_code == 200
    body = ok_res.get_json()
    assert body["ok"] is True
    assert body["has_extractable_text"] is True
    assert body["matched_pages"] == 2
    assert [m["page"] for m in body["matches"]] == [1, 3]
    assert body["total_occurrences"] == 2

    # No-result query
    none_res = client.get(f"/ebooks/reader/{eid_text}/search?q=quantum")
    assert none_res.status_code == 200
    assert none_res.get_json()["total_occurrences"] == 0

    # Empty & oversized queries rejected
    assert client.get(f"/ebooks/reader/{eid_text}/search?q=   ").status_code == 400
    assert client.get(f"/ebooks/reader/{eid_text}/search?q={'x' * 121}").status_code == 400

    # Invalid ebook ID rejected
    assert client.get("/ebooks/reader/BAD_ID/search?q=database").status_code == 404

    # Scanned image-only PDF returns honest no-extractable-text notice
    scan_res = client.get(f"/ebooks/reader/{eid_scan}/search?q=database")
    assert scan_res.status_code == 200
    scan_json = scan_res.get_json()
    assert scan_json["has_extractable_text"] is False
    assert scan_json["total_occurrences"] == 0
    assert "scanned" in scan_json["notice"].lower()


def test_reading_progress_resume_privacy_and_csrf(ebook_env):
    client = flask_app.app.test_client()
    pdf_bytes = _make_multipage_pdf_bytes(["P1", "P2", "P3", "P4"])
    eid = _upload_custom_pdf_and_approve(client, "Progress Track Book", pdf_bytes, download_allowed="0")

    _login_as(client, "M301", "MemberPass123")
    r_html = client.get(f"/ebooks/read/{eid}").get_data(as_text=True)
    assert 'data-initial-page="1"' in r_html
    csrf_a = _extract_csrf(r_html)

    # Opening created initial reading record
    prog = em.get_ebook_reading_progress(eid, "M301")
    assert prog is not None and prog["current_page"] == 1 and prog["reading_sessions"] == 1

    # CSRF enforced
    assert client.post(f"/ebooks/read/{eid}/progress", data={"current_page": "2"}).status_code == 400

    # Update to page 2 -> 50%, also try spoofing user_id=M302 (must be ignored)
    p2 = client.post(
        f"/ebooks/read/{eid}/progress",
        data={"csrf_token": csrf_a, "current_page": "2", "user_id": "M302"},
    )
    assert p2.status_code == 200
    assert p2.get_json()["progress"]["completion_percentage"] == 50.0
    assert em.get_ebook_reading_progress(eid, "M302") is None

    # Update to page 3 -> 75% (not 100%, completed_at still None)
    p3 = client.post(
        f"/ebooks/read/{eid}/progress",
        data={"csrf_token": csrf_a, "current_page": "3"},
    )
    assert p3.status_code == 200
    assert p3.get_json()["progress"]["completion_percentage"] == 75.0
    assert p3.get_json()["progress"]["completed_at"] is None

    # Out-of-range / invalid page rejected
    for bad in ("0", "-2", "5", "abc"):
        assert client.post(
            f"/ebooks/read/{eid}/progress",
            data={"csrf_token": csrf_a, "current_page": bad},
        ).status_code == 400

    # Reopening restores last-read page 3 and increments reading_sessions
    reopen_html = client.get(f"/ebooks/read/{eid}").get_data(as_text=True)
    assert 'data-initial-page="3"' in reopen_html
    assert em.get_ebook_reading_progress(eid, "M301")["reading_sessions"] == 2

    # Final page (4/4) reaches 100% and sets completed_at
    p4 = client.post(
        f"/ebooks/read/{eid}/progress",
        data={"csrf_token": csrf_a, "current_page": "4"},
    )
    assert p4.status_code == 200
    assert p4.get_json()["progress"]["completion_percentage"] == 100.0
    assert p4.get_json()["progress"]["completed_at"] is not None

    # Bob (M302) starts fresh at page 1 without seeing Alice's progress
    _login_as(client, "M302", "MemberPass123")
    bob_html = client.get(f"/ebooks/read/{eid}").get_data(as_text=True)
    assert 'data-initial-page="1"' in bob_html
    assert em.get_ebook_reading_progress(eid, "M301")["current_page"] == 4


def test_bookmarks_crud_duplicates_privacy_and_csrf(ebook_env):
    client = flask_app.app.test_client()
    pdf_bytes = _make_multipage_pdf_bytes(["One", "Two", "Three"])
    eid = _upload_custom_pdf_and_approve(client, "Bookmark Manual", pdf_bytes, download_allowed="0")

    _login_as(client, "M301", "MemberPass123")
    csrf_a = _extract_csrf(client.get(f"/ebooks/read/{eid}").get_data(as_text=True))

    # CSRF enforced
    assert client.post(
        f"/ebooks/reader/{eid}/bookmarks",
        data={"page_number": "2"},
    ).status_code == 400

    # Add bookmark
    add_r = client.post(
        f"/ebooks/reader/{eid}/bookmarks",
        data={
            "csrf_token": csrf_a,
            "page_number": "2",
            "label": "Important theorem",
            "note": "Review before exam",
        },
    )
    assert add_r.status_code == 201
    bm_id = add_r.get_json()["bookmark"]["bookmark_id"]

    # Duplicate bookmark on same page rejected (409)
    dup_r = client.post(
        f"/ebooks/reader/{eid}/bookmarks",
        data={"csrf_token": csrf_a, "page_number": "2", "label": "Duplicate"},
    )
    assert dup_r.status_code == 409

    # Out-of-range page rejected (400)
    assert client.post(
        f"/ebooks/reader/{eid}/bookmarks",
        data={"csrf_token": csrf_a, "page_number": "9"},
    ).status_code == 400

    # List returns Alice's bookmark
    list_r = client.get(f"/ebooks/reader/{eid}/bookmarks")
    assert list_r.status_code == 200
    assert len(list_r.get_json()["bookmarks"]) == 1

    # Bob cannot see or delete Alice's bookmark
    _login_as(client, "M302", "MemberPass123")
    csrf_b = _extract_csrf(client.get(f"/ebooks/read/{eid}").get_data(as_text=True))
    bob_list = client.get(f"/ebooks/reader/{eid}/bookmarks").get_json()["bookmarks"]
    assert bob_list == []

    # Delete without CSRF -> 400; delete Alice's bookmark as Bob -> 404
    assert client.post(f"/ebooks/reader/{eid}/bookmarks/{bm_id}/delete").status_code == 400
    assert client.post(
        f"/ebooks/reader/{eid}/bookmarks/{bm_id}/delete",
        data={"csrf_token": csrf_b},
    ).status_code == 404

    # Alice can delete her own bookmark
    _login_as(client, "M301", "MemberPass123")
    csrf_a2 = _extract_csrf(client.get(f"/ebooks/read/{eid}").get_data(as_text=True))
    del_r = client.post(
        f"/ebooks/reader/{eid}/bookmarks/{bm_id}/delete",
        data={"csrf_token": csrf_a2},
    )
    assert del_r.status_code == 200
    assert client.get(f"/ebooks/reader/{eid}/bookmarks").get_json()["bookmarks"] == []


# ==========================================
# PHASE 4: PERSONAL BOOKSHELF & READING DASHBOARD
# ==========================================

def test_bookshelf_dashboard_saved_remove_and_empty_state(ebook_env):
    client = flask_app.app.test_client()

    # Unauthenticated blocked
    unauth = client.get("/ebooks/bookshelf")
    assert unauth.status_code == 302 and "/login" in unauth.headers.get("Location", "")

    eid_saved = _upload_custom_pdf_and_approve(
        client,
        "Saved Python Book",
        _make_multipage_pdf_bytes(["P1", "P2", "P3"]),
        download_allowed="0",
    )

    _login_as(client, "M301", "MemberPass123")

    # Empty state renders safely with zero fabricated numbers
    empty_html = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "My Bookshelf" in empty_html
    assert "None yet" in empty_html
    assert "Your saved bookshelf is empty" in empty_html

    # Check member portal & navigation link presence
    portal_html = client.get("/member-portal").get_data(as_text=True)
    assert 'href="/ebooks/bookshelf"' in portal_html

    # Save book, open reader, save progress + bookmark
    detail_html = client.get(f"/ebooks/{eid_saved}").get_data(as_text=True)
    csrf = _extract_csrf(detail_html)
    assert client.post(
        f"/ebooks/{eid_saved}/shelf",
        data={"csrf_token": csrf, "next_view": "bookshelf"},
        follow_redirects=True,
    ).status_code == 200

    reader_html = client.get(f"/ebooks/read/{eid_saved}").get_data(as_text=True)
    r_csrf = _extract_csrf(reader_html)
    assert client.post(
        f"/ebooks/read/{eid_saved}/progress",
        data={"csrf_token": r_csrf, "current_page": "2"},
    ).status_code == 200
    assert client.post(
        f"/ebooks/reader/{eid_saved}/bookmarks",
        data={"csrf_token": r_csrf, "page_number": "2", "label": "Key Tip"},
    ).status_code == 201

    shelf_html = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "Saved Python Book" in shelf_html
    assert "Remove from Bookshelf" in shelf_html

    # Removing from bookshelf keeps reading history and bookmarks intact
    rem_resp = client.post(
        f"/ebooks/{eid_saved}/shelf",
        data={"csrf_token": r_csrf, "next_view": "bookshelf"},
        follow_redirects=True,
    )
    assert rem_resp.status_code == 200
    rem_html = rem_resp.get_data(as_text=True)
    assert "Your saved bookshelf is empty" in rem_html
    assert em.get_ebook_reading_progress(eid_saved, "M301")["current_page"] == 2
    assert len(em.get_ebook_bookmarks(eid_saved, "M301")) == 1

    # Also verify stale unpublished saved entry can still be removed cleanly
    assert em.toggle_ebook_bookshelf(eid_saved, "M301", "Member")[0] is True
    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (eid_saved,))
    conn.commit()
    conn.close()
    ok_rem, _, saved_flag = em.toggle_ebook_bookshelf(eid_saved, "M301", "Member")
    assert ok_rem is True and saved_flag is False


def test_bookshelf_continue_reading_completed_and_sorting(ebook_env):
    client = flask_app.app.test_client()
    eid_older = _upload_custom_pdf_and_approve(
        client, "Older In Progress", _make_multipage_pdf_bytes(["A", "B", "C", "D"])
    )
    eid_newer = _upload_custom_pdf_and_approve(
        client, "Newer In Progress", _make_multipage_pdf_bytes(["1", "2", "3", "4"])
    )
    eid_done = _upload_custom_pdf_and_approve(
        client, "Completed Volume", _make_multipage_pdf_bytes(["X", "Y"])
    )

    _login_as(client, "M301", "MemberPass123")
    csrf = _extract_csrf(client.get(f"/ebooks/read/{eid_older}").get_data(as_text=True))
    client.post(f"/ebooks/read/{eid_older}/progress", data={"csrf_token": csrf, "current_page": "2"})

    client.get(f"/ebooks/read/{eid_newer}")
    client.post(f"/ebooks/read/{eid_newer}/progress", data={"csrf_token": csrf, "current_page": "3"})

    client.get(f"/ebooks/read/{eid_done}")
    client.post(f"/ebooks/read/{eid_done}/progress", data={"csrf_token": csrf, "current_page": "2"})

    # Ensure distinct last_opened_at order for deterministic sort check
    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute(
        "UPDATE ebook_reading_history SET last_opened_at = '2026-12-20T10:00:00' WHERE ebook_id = ? AND user_id = 'M301'",
        (eid_older,),
    )
    conn.execute(
        "UPDATE ebook_reading_history SET last_opened_at = '2026-12-22T10:00:00' WHERE ebook_id = ? AND user_id = 'M301'",
        (eid_newer,),
    )
    conn.commit()
    conn.close()

    in_prog = em.get_user_ebooks_in_progress("M301")
    assert [b["title"] for b in in_prog] == ["Newer In Progress", "Older In Progress"]
    assert all(b["ebook_id"] != eid_done for b in in_prog)

    completed = em.get_user_completed_ebooks("M301")
    assert [b["title"] for b in completed] == ["Completed Volume"]
    assert completed[0]["completed_at"] is not None

    shelf_html = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "Newer In Progress" in shelf_html
    assert "Completed Volume" in shelf_html
    assert "100% Completed" in shelf_html

    # Reopening completed book still works
    assert client.get(f"/ebooks/read/{eid_done}").status_code == 200


def test_bookshelf_reading_history_unavailable_and_statistics(ebook_env):
    client = flask_app.app.test_client()
    eid_open = _upload_custom_pdf_and_approve(
        client, "Available History Book", _make_multipage_pdf_bytes(["P1", "P2"])
    )
    eid_secret = _upload_custom_pdf_and_approve(
        client, "Confidential Secret Title", _make_multipage_pdf_bytes(["S1", "S2", "S3"])
    )

    _login_as(client, "M301", "MemberPass123")
    csrf = _extract_csrf(client.get(f"/ebooks/read/{eid_open}").get_data(as_text=True))
    client.post(f"/ebooks/read/{eid_open}/progress", data={"csrf_token": csrf, "current_page": "2"})
    client.post(f"/ebooks/{eid_open}/shelf", data={"csrf_token": csrf})

    # Open twice to count reading_sessions
    client.get(f"/ebooks/read/{eid_secret}")
    client.get(f"/ebooks/read/{eid_secret}")
    client.post(f"/ebooks/read/{eid_secret}/progress", data={"csrf_token": csrf, "current_page": "2"})

    # Now unpublish eid_secret
    conn = sqlite3.connect(ebook_env["db_file"])
    conn.execute("UPDATE digital_books SET is_published = 0 WHERE ebook_id = ?", (eid_secret,))
    conn.commit()
    conn.close()

    history = em.get_user_ebook_reading_history("M301")
    assert len(history) == 2
    secret_entry = next(h for h in history if h["ebook_id"] == eid_secret)
    assert secret_entry["is_available"] is False
    assert secret_entry["reading_sessions"] == 2
    assert "Confidential Secret Title" not in secret_entry["title"]

    shelf_html = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "Confidential Secret Title" not in shelf_html
    assert "Unavailable Digital Edition" in shelf_html
    assert f'/ebooks/read/{eid_secret}"' not in shelf_html

    stats = em.get_user_ebook_statistics("M301")
    assert stats["saved_books"] == 1
    assert stats["started_books"] == 2
    assert stats["in_progress_books"] == 0  # eid_secret is unpublished so not active in Continue Reading
    assert stats["completed_books"] == 1
    assert stats["total_sessions"] == 3


def test_bookshelf_bookmarks_deeplink_and_cross_user_privacy(ebook_env):
    client = flask_app.app.test_client()
    eid_one = _upload_custom_pdf_and_approve(
        client, "Bookmark Book One", _make_multipage_pdf_bytes(["P1", "P2", "P3"])
    )
    eid_two = _upload_custom_pdf_and_approve(
        client, "Bookmark Book Two", _make_multipage_pdf_bytes(["A1", "A2", "A3", "A4"])
    )

    _login_as(client, "M301", "MemberPass123")
    csrf_a = _extract_csrf(client.get(f"/ebooks/read/{eid_one}").get_data(as_text=True))
    client.post(f"/ebooks/{eid_one}/shelf", data={"csrf_token": csrf_a})
    bm1_resp = client.post(
        f"/ebooks/reader/{eid_one}/bookmarks",
        data={"csrf_token": csrf_a, "page_number": "3", "label": "Alice Mark 1", "note": "Private Alice note"},
    )
    assert bm1_resp.status_code == 201
    bm1_id = bm1_resp.get_json()["bookmark"]["bookmark_id"]

    client.get(f"/ebooks/read/{eid_two}")
    bm2_resp = client.post(
        f"/ebooks/reader/{eid_two}/bookmarks",
        data={"csrf_token": csrf_a, "page_number": "2", "label": "Alice Mark 2"},
    )
    assert bm2_resp.status_code == 201

    shelf_a = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "Alice Mark 1" in shelf_a
    assert "Alice Mark 2" in shelf_a
    assert "Private Alice note" in shelf_a
    assert f"/ebooks/read/{eid_one}?page=3" in shelf_a

    # Deep-link opens reader directly at bookmarked page 3
    deep_html = client.get(f"/ebooks/read/{eid_one}?page=3").get_data(as_text=True)
    assert 'data-initial-page="3"' in deep_html

    # Bob (M302) sees empty bookshelf even when spoofing ?user_id=M301
    _login_as(client, "M302", "MemberPass123")
    bob_shelf = client.get("/ebooks/bookshelf?user_id=M301").get_data(as_text=True)
    assert "Alice Mark 1" not in bob_shelf
    assert "Private Alice note" not in bob_shelf
    assert "Bookmark Book One" not in bob_shelf

    # Bob cannot delete Alice's bookmark via form next_view=bookshelf
    csrf_b = _extract_csrf(client.get(f"/ebooks/{eid_one}").get_data(as_text=True))
    bob_del = client.post(
        f"/ebooks/reader/{eid_one}/bookmarks/{bm1_id}/delete",
        data={"csrf_token": csrf_b, "next_view": "bookshelf"},
        follow_redirects=True,
    )
    assert "Bookmark not found" in bob_del.get_data(as_text=True)
    assert len(em.get_ebook_bookmarks(eid_one, "M301")) == 1

    # Alice deletes bookmark cleanly from bookshelf form
    _login_as(client, "M301", "MemberPass123")
    csrf_a2 = _extract_csrf(client.get("/ebooks/bookshelf").get_data(as_text=True))
    alice_del = client.post(
        f"/ebooks/reader/{eid_one}/bookmarks/{bm1_id}/delete",
        data={"csrf_token": csrf_a2, "next_view": "bookshelf"},
        follow_redirects=True,
    )
    assert "Bookmark removed" in alice_del.get_data(as_text=True)
    assert len(em.get_ebook_bookmarks(eid_one, "M301")) == 0
    assert len(em.get_ebook_bookmarks(eid_two, "M301")) == 1


# ==========================================
# PHASE 5: ADMIN E-BOOK MANAGEMENT TESTS
# ==========================================


def test_phase5_admin_edit_preserves_pdf_download_rule_history_and_bookmarks(ebook_env):
    client = flask_app.app.test_client()

    # Upload 3-page PDF as Librarian and approve as Admin with download disabled.
    pdf_bytes = _make_multipage_pdf_bytes([
        "Chapter 1 Phase Five",
        "Chapter 2 Persistence",
        "Chapter 3 Verification",
    ])
    ebook_id = _upload_custom_pdf_and_approve(
        client, "Original Admin Title", pdf_bytes, download_allowed="0"
    )

    # Member M301 saves to shelf, records progress, and adds a bookmark.
    _login_as(client, "M301", "MemberPass123")
    detail_html = client.get(f"/ebooks/{ebook_id}").get_data(as_text=True)
    member_token = _extract_csrf(detail_html)
    assert client.post(
        f"/ebooks/{ebook_id}/shelf",
        data={"csrf_token": member_token},
        follow_redirects=True,
    ).status_code == 200

    reader_html = client.get(f"/ebooks/read/{ebook_id}").get_data(as_text=True)
    reader_token = _extract_csrf(reader_html)
    prog_resp = client.post(
        f"/ebooks/read/{ebook_id}/progress",
        data={"csrf_token": reader_token, "current_page": "2"},
    )
    assert prog_resp.status_code == 200
    bm_resp = client.post(
        f"/ebooks/reader/{ebook_id}/bookmarks",
        data={
            "csrf_token": reader_token,
            "page_number": "2",
            "label": "Important Section",
            "note": "Keep this bookmark",
        },
    )
    assert bm_resp.status_code == 201

    # Admin edits all metadata fields without changing PDF or approval state.
    _login_as(client, "ebook_admin", "AdminPass123")
    edit_page = client.get(f"/ebooks/edit/{ebook_id}")
    assert edit_page.status_code == 200
    edit_token = _extract_csrf(edit_page.get_data(as_text=True))

    save_resp = client.post(
        f"/ebooks/edit/{ebook_id}",
        data={
            "csrf_token": edit_token,
            "title": "Updated Definitive Title",
            "author": "Updated Author Name",
            "category": "Science",
            "genre": "Distributed Systems, Cloud",
            "description": "Revised and expanded digital edition.",
            "publisher": "Smart Press",
            "publication_year": "2025",
            "language": "French",
            "isbn": "9780987654321",
        },
        follow_redirects=True,
    )
    assert save_resp.status_code == 200
    save_html = save_resp.get_data(as_text=True)
    assert "Updated Definitive Title" in save_html
    assert "Updated Author Name" in save_html

    updated = em.get_ebook_for_admin_edit(ebook_id)
    assert updated["title"] == "Updated Definitive Title"
    assert updated["author"] == "Updated Author Name"
    assert updated["category"] == "Science"
    assert updated["publisher"] == "Smart Press"
    assert updated["publication_year"] == 2025
    assert updated["language"] == "French"
    assert updated["isbn"] == "9780987654321"
    assert updated["approval_status"] == "Approved"
    assert updated["download_allowed"] == 0
    assert updated["page_count"] == 3

    # Verify M301 reading history, bookmark, bookshelf, and download restriction survived.
    _login_as(client, "M301", "MemberPass123")
    dl_blocked = client.get(f"/ebooks/download/{ebook_id}", follow_redirects=False)
    assert dl_blocked.status_code in (302, 403)

    shelf_html = client.get("/ebooks/bookshelf").get_data(as_text=True)
    assert "Updated Definitive Title" in shelf_html
    assert "Important Section" in shelf_html

    history = em.get_user_ebook_reading_history("M301")
    assert any(h["ebook_id"] == ebook_id and h["current_page"] == 2 for h in history)
    bookmarks = em.get_user_ebook_bookmarks("M301")
    assert any(b["ebook_id"] == ebook_id and b["label"] == "Important Section" for b in bookmarks)


def test_phase5_non_admin_cannot_edit_publish_or_feature(ebook_env):
    client = flask_app.app.test_client()
    ebook_id = _upload_and_review(client, "Role Guard Book", decision="Approved")

    for username, password in (
        ("ebook_lib", "Librarian123"),
        ("M301", "MemberPass123"),
    ):
        _login_as(client, username, password)
        home_token = _extract_csrf(client.get("/ebooks").get_data(as_text=True))

        assert client.get(f"/ebooks/edit/{ebook_id}", follow_redirects=False).status_code == 302
        assert client.post(
            f"/ebooks/edit/{ebook_id}",
            data={
                "csrf_token": home_token,
                "title": "Hijacked Title",
                "author": "Nobody",
                "category": "Technology",
            },
            follow_redirects=False,
        ).status_code == 302
        assert client.post(
            "/ebooks/manage-publish",
            data={"csrf_token": home_token, "ebook_id": ebook_id, "is_published": "0"},
            follow_redirects=False,
        ).status_code == 302
        assert client.post(
            "/ebooks/manage-featured",
            data={"csrf_token": home_token, "ebook_id": ebook_id, "is_featured": "1"},
            follow_redirects=False,
        ).status_code == 302

    book = em.get_ebook_for_admin_edit(ebook_id)
    assert book["title"] == "Role Guard Book"
    assert book["is_published"] == 1
    assert book["is_featured"] == 0


def test_phase5_cover_replacement_invalid_rejection_and_removal(ebook_env):
    client = flask_app.app.test_client()
    ebook_id = _upload_and_review(
        client,
        "Cover Lifecycle Book",
        decision="Approved",
        cover_bytes=_make_png_bytes(color=(10, 40, 120)),
        cover_filename="first_cover.png",
    )

    first_record = em.get_ebook_for_admin_edit(ebook_id)
    first_rel = first_record["cover_image"]
    assert first_rel.startswith("uploads/book_covers/")
    first_path = ebook_env["tmp_path"] / "static" / first_rel
    assert first_path.is_file()

    # Admin replaces with a second valid cover; first local file is removed.
    _login_as(client, "ebook_admin", "AdminPass123")
    edit_token = _extract_csrf(client.get(f"/ebooks/edit/{ebook_id}").get_data(as_text=True))
    replace_resp = client.post(
        f"/ebooks/edit/{ebook_id}",
        data={
            "csrf_token": edit_token,
            "title": "Cover Lifecycle Book",
            "author": "Author Name",
            "category": "Technology",
            "cover_image": (BytesIO(_make_png_bytes(color=(180, 30, 30))), "second_cover.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert replace_resp.status_code == 200

    second_record = em.get_ebook_for_admin_edit(ebook_id)
    second_rel = second_record["cover_image"]
    assert second_rel.startswith("uploads/book_covers/")
    assert second_rel != first_rel
    second_path = ebook_env["tmp_path"] / "static" / second_rel
    assert second_path.is_file()
    assert not first_path.exists()

    # Invalid cover upload must be rejected while preserving second_cover.
    edit_token_2 = _extract_csrf(client.get(f"/ebooks/edit/{ebook_id}").get_data(as_text=True))
    invalid_resp = client.post(
        f"/ebooks/edit/{ebook_id}",
        data={
            "csrf_token": edit_token_2,
            "title": "Should Not Save Invalid Cover",
            "author": "Author Name",
            "category": "Technology",
            "cover_image": (BytesIO(b"definitely-not-an-image"), "spoofed.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert invalid_resp.status_code == 200
    assert "not a valid JPG, PNG, or WebP" in invalid_resp.get_data(as_text=True)

    still_second = em.get_ebook_for_admin_edit(ebook_id)
    assert still_second["title"] == "Cover Lifecycle Book"
    assert still_second["cover_image"] == second_rel
    assert second_path.is_file()

    # Removing custom cover clears cover_image and removes file from disk.
    edit_token_3 = _extract_csrf(client.get(f"/ebooks/edit/{ebook_id}").get_data(as_text=True))
    remove_resp = client.post(
        f"/ebooks/edit/{ebook_id}",
        data={
            "csrf_token": edit_token_3,
            "title": "Cover Lifecycle Book",
            "author": "Author Name",
            "category": "Technology",
            "remove_cover": "1",
        },
        follow_redirects=True,
    )
    assert remove_resp.status_code == 200
    removed = em.get_ebook_for_admin_edit(ebook_id)
    assert removed["cover_image"] == ""
    assert not second_path.exists()


def test_phase5_publish_unpublish_visibility_and_approval_gate(ebook_env):
    client = flask_app.app.test_client()
    approved_id = _upload_and_review(client, "Publish Toggle Book", decision="Approved", download_allowed="1")
    pending_id = _upload_and_review(client, "Still Pending Book", decision=None)
    rejected_id = _upload_and_review(client, "Rejected Draft Book", decision="Rejected")

    _login_as(client, "ebook_admin", "AdminPass123")
    manage_token = _extract_csrf(client.get("/ebooks/manage").get_data(as_text=True))

    # Pending and Rejected books cannot be published.
    for blocked_id in (pending_id, rejected_id):
        resp = client.post(
            "/ebooks/manage-publish",
            data={"csrf_token": manage_token, "ebook_id": blocked_id, "is_published": "1"},
            follow_redirects=True,
        )
        assert "Only approved E-Books can be published" in resp.get_data(as_text=True)

    # Unpublish the approved book.
    unpub_resp = client.post(
        "/ebooks/manage-publish",
        data={"csrf_token": manage_token, "ebook_id": approved_id, "is_published": "0"},
        follow_redirects=True,
    )
    assert unpub_resp.status_code == 200
    row = em.get_ebook_for_admin_edit(approved_id)
    assert row["approval_status"] == "Approved"
    assert row["is_published"] == 0
    assert row["download_allowed"] == 1

    # Ordinary member cannot see, open, render, or download unpublished book.
    _login_as(client, "M301", "MemberPass123")
    catalogue_html = client.get("/ebooks").get_data(as_text=True)
    assert "Publish Toggle Book" not in catalogue_html
    assert client.get(f"/ebooks/{approved_id}", follow_redirects=False).status_code == 404
    assert client.get(f"/ebooks/read/{approved_id}", follow_redirects=False).status_code == 404
    assert client.get(f"/ebooks/reader/{approved_id}/page/1", follow_redirects=False).status_code == 404
    assert client.get(f"/ebooks/download/{approved_id}", follow_redirects=False).status_code in (302, 404)

    # Admin re-publishes; member regains access.
    _login_as(client, "ebook_admin", "AdminPass123")
    manage_token_2 = _extract_csrf(client.get("/ebooks/manage").get_data(as_text=True))
    pub_resp = client.post(
        "/ebooks/manage-publish",
        data={"csrf_token": manage_token_2, "ebook_id": approved_id, "is_published": "1"},
        follow_redirects=True,
    )
    assert pub_resp.status_code == 200

    _login_as(client, "M301", "MemberPass123")
    assert "Publish Toggle Book" in client.get("/ebooks").get_data(as_text=True)
    assert client.get(f"/ebooks/{approved_id}").status_code == 200


def test_phase5_featured_toggle_visibility_and_manage_filters(ebook_env):
    client = flask_app.app.test_client()
    feat_id = _upload_and_review(
        client, "Featured Python Guide", author="Ada Coder", category="Technology", decision="Approved"
    )
    other_id = _upload_and_review(
        client, "World History Compendium", author="John Historian", category="Academic", decision="Approved"
    )
    pending_id = _upload_and_review(
        client, "Pending Novel", author="Pending Writer", category="Fiction", decision=None
    )

    _login_as(client, "ebook_admin", "AdminPass123")
    token = _extract_csrf(client.get("/ebooks/manage").get_data(as_text=True))

    # Admin cannot mark a Pending book as featured.
    pending_feat = client.post(
        "/ebooks/manage-featured",
        data={"csrf_token": token, "ebook_id": pending_id, "is_featured": "1"},
        follow_redirects=True,
    )
    assert "Only approved E-Books can be marked as featured" in pending_feat.get_data(as_text=True)

    # Mark Approved book as featured and verify member featured filter shows it.
    assert client.post(
        "/ebooks/manage-featured",
        data={"csrf_token": token, "ebook_id": feat_id, "is_featured": "1"},
        follow_redirects=True,
    ).status_code == 200

    _login_as(client, "M301", "MemberPass123")
    featured_catalogue = client.get("/ebooks?featured=1").get_data(as_text=True)
    assert "Featured Python Guide" in featured_catalogue
    assert "World History Compendium" not in featured_catalogue

    # Unpublishing featured book must hide it even on ?featured=1.
    _login_as(client, "ebook_admin", "AdminPass123")
    token2 = _extract_csrf(client.get("/ebooks/manage").get_data(as_text=True))
    assert client.post(
        "/ebooks/manage-publish",
        data={"csrf_token": token2, "ebook_id": feat_id, "is_published": "0"},
        follow_redirects=True,
    ).status_code == 200

    _login_as(client, "M301", "MemberPass123")
    hidden_featured = client.get("/ebooks?featured=1").get_data(as_text=True)
    assert "Featured Python Guide" not in hidden_featured

    # Admin management search and filters: search, approval, publish, category, featured.
    _login_as(client, "ebook_admin", "AdminPass123")

    search_html = client.get("/ebooks/manage?search=Ada+Coder").get_data(as_text=True)
    assert "Featured Python Guide" in search_html
    assert "World History Compendium" not in search_html

    pending_html = client.get("/ebooks/manage?approval_status=Pending").get_data(as_text=True)
    assert "Pending Novel" in pending_html
    assert "World History Compendium" not in pending_html

    unpub_html = client.get("/ebooks/manage?publish_status=unpublished").get_data(as_text=True)
    assert "Featured Python Guide" in unpub_html
    assert "World History Compendium" not in unpub_html

    cat_html = client.get("/ebooks/manage?category=Academic").get_data(as_text=True)
    assert "World History Compendium" in cat_html
    assert "Pending Novel" not in cat_html

    feat_html = client.get("/ebooks/manage?featured=featured").get_data(as_text=True)
    assert "Featured Python Guide" in feat_html
    assert "World History Compendium" not in feat_html


def test_phase5_csrf_protection_on_admin_management_posts(ebook_env):
    client = flask_app.app.test_client()
    ebook_id = _upload_and_review(client, "CSRF Protected Book", decision="Approved")

    _login_as(client, "ebook_admin", "AdminPass123")

    r1 = client.post(
        f"/ebooks/edit/{ebook_id}",
        data={
            "csrf_token": "invalid-csrf-token",
            "title": "Tampered Title",
            "author": "Tampered",
            "category": "Technology",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 400

    r2 = client.post(
        "/ebooks/manage-publish",
        data={"csrf_token": "invalid-csrf-token", "ebook_id": ebook_id, "is_published": "0"},
        follow_redirects=False,
    )
    assert r2.status_code == 400

    r3 = client.post(
        "/ebooks/manage-featured",
        data={"csrf_token": "invalid-csrf-token", "ebook_id": ebook_id, "is_featured": "1"},
        follow_redirects=False,
    )
    assert r3.status_code == 400

    unchanged = em.get_ebook_for_admin_edit(ebook_id)
    assert unchanged["title"] == "CSRF Protected Book"
    assert unchanged["is_published"] == 1
    assert unchanged["is_featured"] == 0


def test_phase8_original_study_guides_content_and_reader_integration(ebook_env, tmp_path):
    """Verify all 8 original study guides generate, pass dense content checks, and integrate with reader & access rules."""
    scripts_dir = str(CODE_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import generate_original_ebook_guides as gen  # noqa: E402

    stage_dir = tmp_path / "stage_guides"
    guides = gen.load_all_guides()
    assert len(guides) == 8

    generated = {}
    for guide in guides:
        pdf_path, toc_positions = gen.generate_single_guide(guide, str(stage_dir))
        valid, report = gen.validate_generated_pdf(pdf_path, guide["title"])
        assert valid, f"{guide['ebook_id']} failed content validation: {report['errors']}"
        assert report["page_count"] >= 7
        assert report["min_body_words"] >= 140
        assert not report["sparse_pages"]
        assert not report["clipped_pages"]
        assert report["metadata_author"] == "Smart Library Editorial Team"
        assert toc_positions.get("sec_1", 0) >= 3
        generated[guide["ebook_id"]] = (guide, pdf_path, report)

    client = flask_app.app.test_client()

    def _upload_real_guide(guide_obj, pdf_file_path, fname, decision="Approved", download_allowed="1"):
        _login_as(client, "ebook_lib", "Librarian123")
        up_page = client.get("/ebooks/upload")
        up_csrf = _extract_csrf(up_page.get_data(as_text=True))
        with open(pdf_file_path, "rb") as fh:
            resp = client.post(
                "/ebooks/upload",
                data={
                    "csrf_token": up_csrf,
                    "title": guide_obj["title"],
                    "author": "Smart Library Editorial Team",
                    "category": guide_obj["category"],
                    "genre": guide_obj["genre"],
                    "description": guide_obj["description"],
                    "language": "English",
                    "ebook_file": (BytesIO(fh.read()), fname),
                },
                content_type="multipart/form-data",
                follow_redirects=False,
            )
        assert resp.status_code == 302
        hit = next(s for s in em.get_ebook_submissions() if s["title"] == guide_obj["title"])
        eid = hit["ebook_id"]
        if decision == "Approved":
            _login_as(client, "ebook_admin", "AdminPass123")
            mpage = client.get("/ebooks/manage")
            mtoken = _extract_csrf(mpage.get_data(as_text=True))
            rpayload = {
                "csrf_token": mtoken,
                "ebook_id": eid,
                "decision": "Approved",
                "rejection_reason": "",
            }
            if download_allowed == "1":
                rpayload["download_allowed"] = "1"
            rresp = client.post("/ebooks/manage", data=rpayload, follow_redirects=False)
            assert rresp.status_code == 302
        return eid

    # Upload 1: Published + Protected (download_allowed = 0)
    g1, p1, r1 = generated["EB11C5A5068FE7"]
    id_protected = _upload_real_guide(g1, p1, "habit_workbook.pdf", decision="Approved", download_allowed="0")

    # Upload 2: Published + Downloadable (download_allowed = 1)
    g3, p3, r3 = generated["EB383964D3272B"]
    id_downloadable = _upload_real_guide(g3, p3, "data_systems.pdf", decision="Approved", download_allowed="1")

    # Upload 3: Approved but Unpublished
    g4, p4, _ = generated["EBE2341AD99BEF"]
    id_unpublished = _upload_real_guide(g4, p4, "env_systems.pdf", decision="Approved", download_allowed="0")
    manage_page = client.get("/ebooks/manage")
    csrf = _extract_csrf(manage_page.get_data(as_text=True))
    assert client.post(
        "/ebooks/manage-publish",
        data={"csrf_token": csrf, "ebook_id": id_unpublished, "is_published": "0"},
        follow_redirects=False,
    ).status_code == 302

    # Upload 4: Pending Review
    g7, p7, _ = generated["EBECCB274E887B"]
    id_pending = _upload_real_guide(g7, p7, "civic_rhetoric.pdf", decision="Pending", download_allowed="0")

    # Admin sees pending & unpublished books in /ebooks/manage
    _login_as(client, "ebook_admin", "AdminPass123")
    admin_manage_html = client.get("/ebooks/manage").get_data(as_text=True)
    assert g4["title"] in admin_manage_html
    assert g7["title"] in admin_manage_html

    # Member sees ONLY approved & published titles in catalogue and cannot open restricted books
    _login_as(client, "M301", "MemberPass123")
    cat_html = client.get("/ebooks").get_data(as_text=True)
    assert g1["title"] in cat_html
    assert g3["title"] in cat_html
    assert g4["title"] not in cat_html
    assert g7["title"] not in cat_html
    assert client.get(f"/ebooks/read/{id_unpublished}", follow_redirects=False).status_code != 200
    assert client.get(f"/ebooks/read/{id_pending}", follow_redirects=False).status_code != 200

    # Reader navigation, rendering across zoom scales, and PyMuPDF text search work cleanly
    reader_resp = client.get(f"/ebooks/read/{id_downloadable}")
    assert reader_resp.status_code == 200
    reader_html = reader_resp.get_data(as_text=True)
    assert g3["title"] in reader_html
    assert f"1 / {r3['page_count']}" in reader_html or f'data-total-pages="{r3["page_count"]}"' in reader_html
    r_csrf = _extract_csrf(reader_html)

    img_page4 = client.get(f"/ebooks/reader/{id_downloadable}/page/4?scale=1.25")
    assert img_page4.status_code == 200
    assert img_page4.data.startswith(b"\x89PNG")

    img_fit = client.get(f"/ebooks/reader/{id_downloadable}/page/4?scale=2.0")
    assert img_fit.status_code == 200
    assert img_fit.data.startswith(b"\x89PNG")

    search_resp = client.get(f"/ebooks/reader/{id_downloadable}/search?q=quorum")
    assert search_resp.status_code == 200
    search_json = search_resp.get_json()
    assert search_json["ok"] is True
    assert search_json["total_occurrences"] >= 1
    assert any(m["page"] == 4 for m in search_json["matches"])

    # Bookmark create & delete + progress save & resume
    bm_create = client.post(
        f"/ebooks/reader/{id_downloadable}/bookmarks",
        data={"csrf_token": r_csrf, "page_number": "4", "label": "Quorum Consensus", "note": "Check W+R>N formula"},
    )
    assert bm_create.status_code == 201
    bm_id = bm_create.get_json()["bookmark"]["bookmark_id"]

    prog_resp = client.post(
        f"/ebooks/read/{id_downloadable}/progress",
        data={"csrf_token": r_csrf, "current_page": "4"},
    )
    assert prog_resp.status_code == 200
    assert prog_resp.get_json()["progress"]["current_page"] == 4

    resumed_html = client.get(f"/ebooks/read/{id_downloadable}").get_data(as_text=True)
    assert 'data-initial-page="4"' in resumed_html

    bm_del = client.post(
        f"/ebooks/reader/{id_downloadable}/bookmarks/{bm_id}/delete",
        data={"csrf_token": r_csrf},
    )
    assert bm_del.status_code == 200

    # Download permissions strictly preserved
    assert client.get(f"/ebooks/download/{id_protected}", follow_redirects=False).status_code == 302
    dl_ok = client.get(f"/ebooks/download/{id_downloadable}")
    assert dl_ok.status_code == 200
    assert dl_ok.data.startswith(b"%PDF-")

