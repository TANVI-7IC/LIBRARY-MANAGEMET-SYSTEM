import os
import re
import sqlite3
import sys
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
import requests
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT_DIR / "Code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

os.environ["DISABLE_SCHEDULER"] = "true"

import modules.book_covers as bc  # noqa: E402
import modules.database_management as dm  # noqa: E402
from modules.authentication_management import (  # noqa: E402
    register_member_user,
    setup_first_admin,
)
import app as flask_app  # noqa: E402


def _make_png_bytes(width=120, height=180, color=(20, 90, 140)):
    buf = BytesIO()
    # Use deterministic varied pixel pattern so compressed PNG exceeds 1 KB
    img = Image.effect_noise((width, height), 45).convert("RGB")
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpg_bytes(width=120, height=180, color=(150, 50, 50)):
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture()
def cover_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_covers.db"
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

    assert dm.initialize_database() is True
    assert setup_first_admin("admin", "AdminPass123")[0]

    today = __import__("datetime").date.today()
    assert dm.add_member_to_db(
        {
            "member_id": "M201",
            "name": "Cover Reader",
            "email": "cover@example.com",
            "category": "Student",
            "registration_date": today.isoformat(),
            "validity": "90",
            "expiry_date": (today + timedelta(days=90)).isoformat(),
            "status": "Active",
        }
    )
    assert register_member_user("M201", "MemberPass123")[0]
    flask_app.app.config["TESTING"] = True
    return tmp_path


def _login(client, username, password):
    html = client.get("/login").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', html).group(1)
    return client.post(
        "/login",
        data={"csrf_token": csrf, "username": username, "password": password},
        follow_redirects=True,
    )


def _extract_csrf(html):
    return re.search(r'name="csrf_token"\s+value="([^"]+)"', html).group(1)


def test_legacy_database_migration_preserves_books(tmp_path, monkeypatch):
    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE books (
            book_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            category TEXT,
            isbn TEXT UNIQUE,
            publisher TEXT,
            total_copies INTEGER NOT NULL DEFAULT 1,
            available_copies INTEGER NOT NULL DEFAULT 1,
            shelf_location TEXT,
            added_on TEXT
        )
        """
    )
    conn.execute(
        """
        INSERT INTO books (book_id, title, author, category, total_copies, available_copies)
        VALUES ('LEG01', 'Legacy Title', 'Legacy Author', 'Science', 2, 2)
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    assert dm.initialize_database() is True

    books = dm.get_all_books()
    assert len(books) == 1
    assert books[0]["book_id"] == "LEG01"
    assert books[0]["cover_image"] is None
    assert books[0]["language"] == "English"


def test_isbn_priority_and_mismatch_rejection(cover_env):
    png_bytes = _make_png_bytes(120, 180)

    class FakeResp:
        def __init__(self, status_code, json_data=None, content=b"", headers=None):
            self.status_code = status_code
            self._json = json_data
            self.content = content
            self.headers = headers or {}

        def json(self):
            return self._json

    def fake_get(url, params=None, timeout=8, headers=None):
        if "openlibrary.org/api/books" in url:
            return FakeResp(
                200,
                json_data={
                    "ISBN:9780132350884": {
                        "title": "Clean Code",
                        "authors": [{"name": "Robert C. Martin"}],
                        "cover": {"large": "https://covers.openlibrary.org/b/id/123-L.jpg"},
                    }
                },
            )
        if "covers.openlibrary.org/b/id/123-L.jpg" in url:
            return FakeResp(200, content=png_bytes, headers={"Content-Type": "image/png"})
        return FakeResp(404)

    with patch("modules.book_covers.requests.get", side_effect=fake_get):
        path1, src1 = bc.fetch_and_cache_book_cover(
            "BK01", "Clean Code", "Robert Martin", "9780132350884"
        )
        assert path1 and path1.startswith("uploads/book_covers/")
        assert src1 == "isbn"

        # Second call uses local cache without external requests
        with patch("modules.book_covers.requests.get", side_effect=AssertionError("Should hit cache")):
            path2, src2 = bc.fetch_and_cache_book_cover(
                "BK01", "Clean Code", "Robert Martin", "9780132350884"
            )
            assert path2 == path1

    # Unrelated book metadata must be rejected
    assert (
        bc._matches_book(
            "Cooking Recipes Deluxe",
            ["Someone Else"],
            "Clean Code",
            "Robert Martin",
        )
        is False
    )


def test_api_failure_handled_gracefully(cover_env):
    with patch(
        "modules.book_covers.requests.get",
        side_effect=requests.ConnectionError("Network down"),
    ):
        path, status = bc.fetch_and_cache_book_cover(
            "BK99", "Unknown Title", "Unknown Author", None
        )
        assert path is None
        assert status == "missing"

    # Backfill handles failure gracefully and preserves manual covers
    assert dm.add_book_to_db(
        {
            "book_id": "BK_MAN",
            "title": "Manual Cover Book",
            "author": "Author One",
            "total_copies": "1",
            "cover_image": "uploads/book_covers/manual_existing.png",
            "cover_source": "manual",
        }
    )
    (bc.UPLOAD_ABS_DIR / "manual_existing.png").write_bytes(_make_png_bytes())

    with patch(
        "modules.book_covers.requests.get",
        side_effect=requests.Timeout("Timed out"),
    ):
        summary = bc.backfill_missing_covers()
        assert summary["skipped"] >= 1
        # Manual cover untouched
        man = next(b for b in dm.get_all_books() if b["book_id"] == "BK_MAN")
        assert man["cover_image"] == "uploads/book_covers/manual_existing.png"


def test_manual_upload_security_validation_replacement_and_removal(cover_env):
    client = flask_app.app.test_client()
    _login(client, "admin", "AdminPass123")

    # 1. Invalid image content spoofed as .jpg must be rejected
    add_page = client.get("/add-book")
    csrf = _extract_csrf(add_page.get_data(as_text=True))
    bad_resp = client.post(
        "/add-book",
        data={
            "csrf_token": csrf,
            "book_id": "BAD01",
            "title": "Spoofed Image Book",
            "author": "Test Author",
            "total_copies": "2",
            "cover_image": (BytesIO(b"not-really-an-image"), "../../evil.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"not a valid" in bad_resp.data
    assert all(b["book_id"] != "BAD01" for b in dm.get_all_books())

    # 2. Disallowed extension (.txt) rejected
    csrf = _extract_csrf(client.get("/add-book").get_data(as_text=True))
    txt_resp = client.post(
        "/add-book",
        data={
            "csrf_token": csrf,
            "book_id": "BAD02",
            "title": "Text Upload Book",
            "author": "Test Author",
            "total_copies": "2",
            "cover_image": (BytesIO(_make_png_bytes()), "shell.txt"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert b"Invalid file type" in txt_resp.data

    # 3. Valid PNG upload succeeds with secure unique filename (ignoring original path traversal name)
    csrf = _extract_csrf(client.get("/add-book").get_data(as_text=True))
    ok_resp = client.post(
        "/add-book",
        data={
            "csrf_token": csrf,
            "book_id": "OK01",
            "title": "Valid Cover Book",
            "author": "Jane Doe",
            "category": "Programming",
            "language": "English",
            "total_copies": "3",
            "cover_image": (BytesIO(_make_png_bytes()), "../my cover!!.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert ok_resp.status_code == 200
    book = next(b for b in dm.get_all_books() if b["book_id"] == "OK01")
    first_cover = book["cover_image"]
    assert first_cover.startswith("uploads/book_covers/OK01_")
    assert ".." not in first_cover
    assert bc.is_valid_local_cover(first_cover)

    # 4. Replace cover on Edit Book -> old file removed, new JPEG saved
    edit_html = client.get("/edit-book/OK01").get_data(as_text=True)
    csrf = _extract_csrf(edit_html)
    client.post(
        "/edit-book/OK01",
        data={
            "csrf_token": csrf,
            "title": "Valid Cover Book",
            "author": "Jane Doe",
            "category": "Programming",
            "language": "French",
            "total_copies": "3",
            "cover_image": (BytesIO(_make_jpg_bytes()), "new_cover.jpeg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    book_after = next(b for b in dm.get_all_books() if b["book_id"] == "OK01")
    assert book_after["language"] == "French"
    assert book_after["cover_image"] != first_cover
    assert not bc.is_valid_local_cover(first_cover)
    assert bc.is_valid_local_cover(book_after["cover_image"])

    # 5. Remove cover -> falls back to default SVG
    edit_html = client.get("/edit-book/OK01").get_data(as_text=True)
    csrf = _extract_csrf(edit_html)
    client.post(
        "/edit-book/OK01",
        data={
            "csrf_token": csrf,
            "title": "Valid Cover Book",
            "author": "Jane Doe",
            "category": "Programming",
            "language": "French",
            "total_copies": "3",
            "remove_cover": "true",
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    book_removed = next(b for b in dm.get_all_books() if b["book_id"] == "OK01")
    assert book_removed["cover_image"] == ""
    assert bc.resolve_cover_rel_path(book_removed["cover_image"]) == bc.DEFAULT_COVER_REL


def test_admin_and_member_cover_display_and_fallback(cover_env):
    assert dm.add_book_to_db(
        {
            "book_id": "NOCOV1",
            "title": "No Cover Title",
            "author": "No Cover Author",
            "category": "Science",
            "total_copies": "2",
        }
    )
    due = (__import__("datetime").date.today() + timedelta(days=5)).isoformat()
    dm.issue_book_to_db("NOCOV1", "M201", due)

    client = flask_app.app.test_client()
    _login(client, "admin", "AdminPass123")
    admin_books = client.get("/books").get_data(as_text=True)
    assert "default_book_cover.svg" in admin_books
    assert "No Cover Title" in admin_books

    client.get("/logout")
    _login(client, "M201", "MemberPass123")
    portal_html = client.get("/member-portal").get_data(as_text=True)
    assert "default_book_cover.svg" in portal_html
    details_html = client.get("/book/NOCOV1").get_data(as_text=True)
    assert "default_book_cover.svg" in details_html



def test_centralized_cover_resolution_scenarios_and_url_validation(cover_env):
    png_bytes = _make_png_bytes(120, 180)

    # 1. Book with existing local cover -> never makes network calls
    local_file = bc.UPLOAD_ABS_DIR / "LOCAL1_existing.png"
    local_file.write_bytes(png_bytes)
    assert dm.add_book_to_db(
        {
            "book_id": "LOCAL1",
            "title": "Existing Local Book",
            "author": "Local Author",
            "total_copies": "2",
            "cover_image": "uploads/book_covers/LOCAL1_existing.png",
            "cover_source": "manual",
        }
    )
    book_local = next(b for b in dm.get_all_books() if b["book_id"] == "LOCAL1")
    with patch("modules.book_covers.requests.get", side_effect=AssertionError("No network needed")):
        assert bc.resolve_book_cover(book_local, allow_remote=True) == "uploads/book_covers/LOCAL1_existing.png"

    # 2. Invalid image URLs fall back cleanly to placeholder SVG
    for bad_url in ("javascript:alert(1)", "http://", "https://localhost", "/etc/passwd", "not_a_real_path.png"):
        assert bc.resolve_book_cover(bad_url) == bc.DEFAULT_COVER_REL

    # 3. Book with valid ISBN but no local cover -> retrieves, caches, and persists
    assert dm.add_book_to_db(
        {
            "book_id": "ISBN01",
            "title": "Pragmatic Programmer",
            "author": "Andrew Hunt",
            "isbn": "9780135957059",
            "total_copies": "1",
        }
    )

    class FakeResp:
        def __init__(self, status_code, json_data=None, content=b"", headers=None):
            self.status_code = status_code
            self._json = json_data
            self.content = content
            self.headers = headers or {}

        def json(self):
            return self._json

    def fake_isbn_get(url, params=None, timeout=6, headers=None):
        if "covers.openlibrary.org/b/isbn/9780135957059" in url:
            return FakeResp(200, content=png_bytes, headers={"Content-Type": "image/png"})
        if "openlibrary.org/api/books" in url:
            return FakeResp(404)
        if "googleapis.com" in url:
            return FakeResp(200, json_data={})
        return FakeResp(404)

    book_isbn = next(b for b in dm.get_all_books() if b["book_id"] == "ISBN01")
    with patch("modules.book_covers.requests.get", side_effect=fake_isbn_get):
        resolved_isbn = bc.resolve_book_cover(book_isbn, persist=True, allow_remote=True)
    assert resolved_isbn.startswith("uploads/book_covers/ISBN01_")
    persisted_isbn = next(b for b in dm.get_all_books() if b["book_id"] == "ISBN01")
    assert persisted_isbn["cover_image"] == resolved_isbn

    # 4. Book without ISBN resolves normalized co-author / dotted abbreviation
    assert bc.resolve_cover_rel_path(None) == bc.DEFAULT_COVER_REL
    assert bc._is_valid_isbn("BAD-ISBN-123") is False
    assert dm.add_book_to_db(
        {
            "book_id": "NOISBN1",
            "title": "The 5 AM Club",
            "author": "Robin Sharma et al.",
            "isbn": "INVALID-ISBN",
            "total_copies": "1",
        }
    )

    seen_urls = []

    def fake_title_get(url, params=None, timeout=6, headers=None):
        seen_urls.append(url)
        assert "INVALID" not in url
        if "openlibrary.org/search.json" in url:
            assert "et al" not in (params.get("author") or "").lower()
            return FakeResp(
                200,
                json_data={
                    "docs": [
                        {"title": "The 5 a.m. Club", "author_name": ["Robin S. Sharma"], "cover_i": 10326643}
                    ]
                },
            )
        if "covers.openlibrary.org/b/id/10326643-L.jpg" in url:
            return FakeResp(200, content=png_bytes, headers={"Content-Type": "image/png"})
        return FakeResp(404)

    book_noisbn = next(b for b in dm.get_all_books() if b["book_id"] == "NOISBN1")
    with patch("modules.book_covers.requests.get", side_effect=fake_title_get):
        resolved_noisbn = bc.resolve_book_cover(book_noisbn, persist=True, allow_remote=True)
    assert resolved_noisbn.startswith("uploads/book_covers/NOISBN1_")
    assert not any("/b/isbn/" in u for u in seen_urls)

    # 5. External API timeout & missing cover -> graceful fallback without crash
    assert dm.add_book_to_db(
        {
            "book_id": "TIMEOUT1",
            "title": "Timeout Book",
            "author": "Slow Server",
            "total_copies": "1",
        }
    )
    book_timeout = next(b for b in dm.get_all_books() if b["book_id"] == "TIMEOUT1")
    with patch("modules.book_covers.requests.get", side_effect=requests.Timeout("Timed out")):
        assert bc.resolve_book_cover(book_timeout, allow_remote=True) == bc.DEFAULT_COVER_REL

    # 6. Recommendation cards in member portal render resolved cover paths (never calling remote API)
    client = flask_app.app.test_client()
    _login(client, "M201", "MemberPass123")
    with patch("modules.book_covers.requests.get", side_effect=AssertionError("Portal should not hit remote APIs")):
        portal_resp = client.get("/member-portal")
        assert portal_resp.status_code == 200
        portal_html = portal_resp.get_data(as_text=True)
        assert "rec-cover" in portal_html
        assert "@media (max-width: 600px)" in portal_html


# ==========================================
# PHASE 6.1: SHARED COVER SAFETY & CACHE TESTS
# ==========================================


@pytest.fixture()
def shared_cover_env(cover_env, monkeypatch):
    import modules.bookloop_management as bl
    import modules.ebook_management as em

    monkeypatch.setattr(em, "DB_PATH", str(dm.DB_PATH))
    monkeypatch.setattr(em, "EBOOK_STORAGE", str(cover_env / "DigitalBooks"))
    ok_eb, msg_eb = em.initialize_ebook_database()
    assert ok_eb, msg_eb
    bl.initialize_bookloop_database()
    return {
        "tmp_path": cover_env,
        "em": em,
        "bl": bl,
    }


def _make_pdf_bytes():
    import pymupdf as fitz

    doc = fitz.open()
    p = doc.new_page(width=400, height=560)
    p.insert_text((48, 72), "Shared cover regression PDF")
    data = doc.tobytes()
    doc.close()
    return data


def _make_upload(data, filename):
    from werkzeug.datastructures import FileStorage

    return FileStorage(stream=BytesIO(data), filename=filename)


def test_shared_cover_between_physical_books_preserves_file_until_last_removed(shared_cover_env):
    ok, shared_rel = bc._validate_and_store_image_bytes(_make_png_bytes(), "PHYS1")
    assert ok
    bc._save_cache({
        "isbn:9780000000001": {"path": shared_rel, "source": "isbn", "status": "ok"},
        "isbn:unrelated": {"path": "uploads/book_covers/other_keep.png", "source": "isbn", "status": "ok"},
    })
    (bc.UPLOAD_ABS_DIR / "other_keep.png").write_bytes(_make_png_bytes())

    assert dm.add_book_to_db({
        "book_id": "PH1", "title": "Physical One", "author": "Author A",
        "total_copies": "1", "cover_image": shared_rel, "cover_source": "isbn",
    })
    assert dm.add_book_to_db({
        "book_id": "PH2", "title": "Physical Two", "author": "Author A",
        "total_copies": "1", "cover_image": shared_rel, "cover_source": "isbn",
    })

    # Remove PH1's cover via Flask edit-book -> PH2 still references shared_rel, so file + cache stay.
    client = flask_app.app.test_client()
    _login(client, "admin", "AdminPass123")
    csrf = _extract_csrf(client.get("/edit-book/PH1").get_data(as_text=True))
    client.post(
        "/edit-book/PH1",
        data={
            "csrf_token": csrf,
            "title": "Physical One",
            "author": "Author A",
            "total_copies": "1",
            "remove_cover": "true",
        },
        follow_redirects=True,
    )
    assert bc.is_valid_local_cover(shared_rel) is True
    cache_mid = bc._load_cache()
    assert "isbn:9780000000001" in cache_mid
    assert "isbn:unrelated" in cache_mid

    # Remove final reference (delete PH2) -> file deleted and stale cache entry pruned, unrelated preserved.
    del_csrf = _extract_csrf(client.get("/books").get_data(as_text=True))
    client.post("/delete-book/PH2", data={"csrf_token": del_csrf}, follow_redirects=True)
    assert bc.is_valid_local_cover(shared_rel) is False
    cache_after = bc._load_cache()
    assert "isbn:9780000000001" not in cache_after
    assert "isbn:unrelated" in cache_after


def test_shared_cover_between_physical_and_ebook_preserved(shared_cover_env):
    em = shared_cover_env["em"]
    ok_img, shared_rel = bc._validate_and_store_image_bytes(_make_png_bytes(), "PEB1")
    assert ok_img

    assert dm.add_book_to_db({
        "book_id": "PE_PHYS", "title": "Clean Architecture", "author": "R. Martin",
        "total_copies": "1", "cover_image": shared_rel, "cover_source": "open_library",
    })
    ok_up, msg_up, eid = em.upload_digital_book(
        _make_upload(_make_pdf_bytes(), "clean.pdf"),
        {"title": "Clean Architecture", "author": "R. Martin", "category": "Technology"},
        "admin",
        "Admin",
    )
    assert ok_up, msg_up
    with sqlite3.connect(dm.DB_PATH) as conn:
        conn.execute("UPDATE digital_books SET cover_image=?, cover_source='open_library' WHERE ebook_id=?", (shared_rel, eid))
        conn.commit()

    # Removing or replacing the E-Book cover must preserve shared_rel because PE_PHYS still uses it.
    ok_upd, msg_upd = em.update_ebook_metadata(
        eid,
        {"title": "Clean Architecture", "author": "R. Martin", "category": "Technology"},
        "Admin",
        cover_file=_make_upload(_make_png_bytes(), "replacement.png"),
    )
    assert ok_upd, msg_upd
    assert bc.is_valid_local_cover(shared_rel) is True

    # Removing the final physical reference allows deletion.
    dm.remove_book_cover_in_db("PE_PHYS")
    assert bc.delete_local_cover_file(shared_rel) is True
    assert bc.is_valid_local_cover(shared_rel) is False


def test_shared_cover_between_ebook_and_bookloop_preserved(shared_cover_env):
    em = shared_cover_env["em"]
    bl = shared_cover_env["bl"]
    ok_img, shared_rel = bc._validate_and_store_image_bytes(_make_png_bytes(), "EB_BL")
    assert ok_img

    ok_up, msg_up, eid = em.upload_digital_book(
        _make_upload(_make_pdf_bytes(), "domain.pdf"),
        {"title": "Domain Modeling", "author": "V. Author", "category": "Technology"},
        "admin",
        "Admin",
    )
    assert ok_up, msg_up
    ok_bl, res_bl = bl.create_bookloop_listing(
        "M201",
        {
            "title": "Domain Modeling",
            "author": "V. Author",
            "category": "Technology",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "250",
        },
    )
    assert ok_bl, res_bl
    lid = res_bl["listing_id"]
    with sqlite3.connect(dm.DB_PATH) as conn:
        conn.execute("UPDATE digital_books SET cover_image=?, cover_source='open_library' WHERE ebook_id=?", (shared_rel, eid))
        conn.execute("UPDATE bookloop_listings SET cover_image=? WHERE listing_id=?", (shared_rel, lid))
        conn.commit()

    # Removing E-Book cover preserves file for BookLoop listing.
    ok_rem, msg_rem = em.update_ebook_metadata(
        eid,
        {"title": "Domain Modeling", "author": "V. Author", "category": "Technology"},
        "Admin",
        remove_cover=True,
    )
    assert ok_rem, msg_rem
    assert bc.is_valid_local_cover(shared_rel) is True

    # Replacing cover on the BookLoop listing removes the now-unreferenced shared_rel.
    ok_bl_upd, msg_bl_upd = bl.update_bookloop_listing(
        lid,
        "M201",
        {
            "title": "Domain Modeling",
            "author": "V. Author",
            "category": "Technology",
            "condition": "Good",
            "listing_type": "Sale",
            "price": "250",
        },
        cover_file=_make_upload(_make_jpg_bytes(), "bl_new.jpg"),
    )
    assert ok_bl_upd, msg_bl_upd
    assert bc.is_valid_local_cover(shared_rel) is False


def test_cover_deletion_edge_cases_traversal_missing_and_malformed_cache(shared_cover_env):
    tmp_path = shared_cover_env["tmp_path"]
    outside_file = tmp_path / "do_not_delete.txt"
    outside_file.write_text("sensitive", encoding="utf-8")

    # Malformed .cover_cache.json must never crash deletion or lookup.
    bc.CACHE_FILE.write_text("{corrupt json", encoding="utf-8")
    assert bc._load_cache() == {}

    # Path traversal, outside-dir, default SVG, cache file itself, and missing files are safe.
    for bad_path in (
        "",
        None,
        "../do_not_delete.txt",
        "uploads/book_covers/../../do_not_delete.txt",
        "images/default_book_cover.svg",
        "uploads/book_covers/.cover_cache.json",
        "uploads/book_covers/does_not_exist_123.png",
    ):
        assert bc.delete_local_cover_file(bad_path) is False

    assert outside_file.is_file()

    # Stale cache entry pointing to missing file with 0 DB references is cleaned cleanly,
    # while unrelated existing cached cover remains untouched.
    ok_valid, valid_rel = bc._validate_and_store_image_bytes(_make_png_bytes(), "KEEPME")
    assert ok_valid
    bc._save_cache({
        "stale:missing": {"path": "uploads/book_covers/missing_old.png", "source": "isbn", "status": "ok"},
        "valid:keep": {"path": valid_rel, "source": "isbn", "status": "ok"},
        "missing:ttl": {"status": "missing", "checked_at": 123456.0},
    })
    assert bc.delete_local_cover_file("uploads/book_covers/missing_old.png") is False
    pruned_cache = bc._load_cache()
    assert "stale:missing" not in pruned_cache
    assert "valid:keep" in pruned_cache
    assert "missing:ttl" in pruned_cache
