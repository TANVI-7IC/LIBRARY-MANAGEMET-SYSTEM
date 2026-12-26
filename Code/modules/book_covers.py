import json
import os
import re
import secrets
import sqlite3
import threading
import time
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, UnidentifiedImageError

from modules.database_management import (
    connect_db,
    update_book_cover_in_db,
)

STATIC_ABS_DIR = Path(__file__).resolve().parents[1] / "static"
UPLOAD_REL_DIR = "uploads/book_covers"
UPLOAD_ABS_DIR = STATIC_ABS_DIR / "uploads" / "book_covers"
DEFAULT_COVER_REL = "images/default_book_cover.svg"
CACHE_FILE = UPLOAD_ABS_DIR / ".cover_cache.json"

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
PIL_FORMAT_TO_EXT = {
    "JPEG": "jpg",
    "PNG": "png",
    "WEBP": "webp",
}
MAX_COVER_BYTES = 5 * 1024 * 1024  # 5 MB
MIN_REMOTE_IMAGE_BYTES = 1024
HTTP_TIMEOUT = 6
MISSING_CACHE_TTL_SECONDS = 24 * 3600

TITLE_STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "on", "to", "for", "with", "by", "from"
}

UPLOAD_ABS_DIR.mkdir(parents=True, exist_ok=True)
_CACHE_LOCK = threading.RLock()


def _normalize_text(text):
    if not text:
        return ""
    core = str(text).split(":", 1)[0].lower()
    # Collapse short dotted abbreviations such as "a.m." -> "am"
    core = re.sub(r"\b([a-z])\.([a-z])\.?", r"\1\2", core)
    cleaned = re.sub(r"[^a-z0-9\s]", " ", core)
    return " ".join(cleaned.split())


def _clean_title_for_query(title):
    raw = " ".join(str(title or "").split())
    if not raw:
        return ""
    core = raw.split(":", 1)[0].strip()
    return core if len(core.split()) >= 2 else raw


def _clean_author_for_query(author):
    raw = " ".join(str(author or "").split())
    if not raw:
        return ""
    cleaned = re.sub(r"\bet\s+al\.?", "", raw, flags=re.IGNORECASE)
    cleaned = re.split(r"\band\b|,|&|;", cleaned, maxsplit=1)[0]
    cleaned = re.sub(r"(?:^|\s)(?:[A-Za-z]\.\s*)+", " ", cleaned)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) >= 3:
        return cleaned
    return " ".join(re.sub(r"\bet\s+al\.?", "", raw, flags=re.IGNORECASE).split())


def _significant_tokens(text):
    tokens = _normalize_text(text).split()
    return {t for t in tokens if t not in TITLE_STOPWORDS and len(t) > 1}


def _author_tokens(author):
    cleaned = re.sub(r"[^a-z0-9\s]", " ", (author or "").lower())
    return {t for t in cleaned.split() if len(t) > 1 and t not in {"et", "al", "and", "editors", "of"}}


def _clean_isbn(isbn):
    return re.sub(r"[^0-9Xx]", "", isbn or "").upper()


def _is_valid_isbn(isbn):
    clean = _clean_isbn(isbn)
    if len(clean) == 10:
        return clean[:-1].isdigit() and (clean[-1].isdigit() or clean[-1] == "X")
    if len(clean) == 13:
        return clean.isdigit()
    return False


def _is_valid_external_url(url):
    if not isinstance(url, str):
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc) and "." in parsed.netloc


def _matches_book(
    cand_title,
    cand_authors,
    target_title,
    target_author,
    target_isbn=None,
    cand_isbns=None,
):
    """Validate returned API metadata actually matches the requested book."""
    clean_target_isbn = _clean_isbn(target_isbn)
    if clean_target_isbn and cand_isbns:
        cleaned_cands = {_clean_isbn(x) for x in cand_isbns if x}
        if clean_target_isbn in cleaned_cands:
            return True

    t_norm = _normalize_text(target_title)
    c_norm = _normalize_text(cand_title)
    if not t_norm or not c_norm:
        return False

    t_tokens = _significant_tokens(target_title) or set(t_norm.split())
    c_tokens = _significant_tokens(cand_title) or set(c_norm.split())
    if not t_tokens or not c_tokens:
        return False

    title_overlap = len(t_tokens & c_tokens) / max(len(t_tokens), len(c_tokens))
    title_contained = t_norm == c_norm or (
        len(t_tokens) >= 2 and t_tokens.issubset(c_tokens)
    )
    if not title_contained and title_overlap < 0.6:
        return False

    a_target = _author_tokens(target_author)
    a_cand = _author_tokens(" ".join(cand_authors or []))
    if a_target and a_cand:
        if not (a_target & a_cand):
            return False

    return True


def _load_cache():
    with _CACHE_LOCK:
        if not CACHE_FILE.exists():
            return {}
        try:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}


def _save_cache(cache):
    if not isinstance(cache, dict):
        return
    with _CACHE_LOCK:
        try:
            UPLOAD_ABS_DIR.mkdir(parents=True, exist_ok=True)
            CACHE_FILE.write_text(json.dumps(cache, indent=2), encoding="utf-8")
        except OSError:
            pass


def _normalize_cover_rel_path(cover_rel_path):
    if not cover_rel_path or not isinstance(cover_rel_path, str):
        return ""
    return cover_rel_path.strip().replace("\\", "/").lstrip("/")


def _count_cover_references(normalized_rel_path):
    """Count remaining references to a local cover path across library, E-Book, and BookLoop tables."""
    if not normalized_rel_path:
        return 0

    connection = None
    total_refs = 0
    try:
        connection = connect_db()
        existing_tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        for table_name in ("books", "digital_books", "bookloop_listings"):
            if table_name not in existing_tables:
                continue
            row = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM {table_name}
                WHERE REPLACE(LTRIM(COALESCE(cover_image, ''), '/'), '\\', '/') = ?
                """,
                (normalized_rel_path,),
            ).fetchone()
            if row:
                total_refs += int(row[0] or 0)
        return total_refs
    except sqlite3.Error:
        # Fail safe: preserve the file if database verification fails.
        return 1
    finally:
        if connection is not None:
            connection.close()


def _prune_stale_cache_entries(target_rel_path=None):
    """Remove cache entries pointing to deleted/missing covers while keeping valid/referenced entries."""
    with _CACHE_LOCK:
        cache = _load_cache()
        if not cache:
            return

        cleaned = {}
        changed = False
        for key, entry in cache.items():
            if not isinstance(entry, dict):
                changed = True
                continue

            if entry.get("status") == "missing":
                cleaned[key] = entry
                continue

            entry_rel = _normalize_cover_rel_path(entry.get("path"))
            if not entry_rel:
                changed = True
                continue

            is_target = bool(target_rel_path and entry_rel == target_rel_path)
            if is_target or not is_valid_local_cover(entry_rel):
                if _count_cover_references(entry_rel) == 0:
                    changed = True
                    continue

            cleaned[key] = entry

        if changed:
            _save_cache(cleaned)


def delete_local_cover_file(cover_rel_path):
    """Safely remove an unreferenced file inside static/uploads/book_covers only."""
    normalized = _normalize_cover_rel_path(cover_rel_path)
    if not normalized or not normalized.startswith(f"{UPLOAD_REL_DIR}/"):
        return False

    upload_root = UPLOAD_ABS_DIR.resolve()
    candidate = (STATIC_ABS_DIR / normalized).resolve()
    try:
        if candidate.parent != upload_root or candidate.name == CACHE_FILE.name:
            return False
    except OSError:
        return False

    if _count_cover_references(normalized) > 0:
        return False

    deleted = False
    try:
        if candidate.is_file():
            candidate.unlink()
            deleted = True
    except OSError:
        return False

    _prune_stale_cache_entries(target_rel_path=normalized)
    return deleted


def is_valid_local_cover(cover_rel_path):
    if not cover_rel_path or not isinstance(cover_rel_path, str):
        return False
    normalized = cover_rel_path.strip().replace("\\", "/").lstrip("/")
    if normalized.startswith(("http://", "https://")):
        return _is_valid_external_url(normalized)
    candidate = (STATIC_ABS_DIR / normalized).resolve()
    try:
        return candidate.is_relative_to(STATIC_ABS_DIR.resolve()) and candidate.is_file()
    except OSError:
        return False


def resolve_cover_rel_path(cover_value):
    """Return a valid static-relative path (or external URL), falling back to default SVG."""
    if isinstance(cover_value, str) and cover_value.strip():
        cleaned = cover_value.strip().replace("\\", "/")
        if cleaned.startswith(("http://", "https://")):
            return cleaned if _is_valid_external_url(cleaned) else DEFAULT_COVER_REL
        if is_valid_local_cover(cleaned):
            return cleaned.lstrip("/")
    return DEFAULT_COVER_REL


def resolve_book_cover(book_or_value, *, persist=True, allow_remote=False):
    """
    Centralized book-cover resolver:
    1. Valid existing local/external cover on record
    2. ISBN lookup via Open Library Covers API / metadata fallback (when allow_remote=True)
    3. Normalized title & author search (when allow_remote=True)
    4. Smart Library placeholder fallback
    """
    if book_or_value is None:
        return DEFAULT_COVER_REL
    if isinstance(book_or_value, str):
        return resolve_cover_rel_path(book_or_value)

    try:
        existing = (
            book_or_value.get("cover_image")
            if hasattr(book_or_value, "get")
            else book_or_value["cover_image"]
        )
    except (KeyError, IndexError, TypeError):
        existing = None

    if not existing:
        try:
            existing = (
                book_or_value.get("cover_url")
                if hasattr(book_or_value, "get")
                else book_or_value["cover_url"]
            )
        except (KeyError, IndexError, TypeError):
            existing = None

    resolved_existing = resolve_cover_rel_path(existing)
    if resolved_existing != DEFAULT_COVER_REL:
        return resolved_existing

    if not allow_remote:
        return DEFAULT_COVER_REL

    try:
        book_id = book_or_value["book_id"]
        title = book_or_value["title"]
        author = book_or_value["author"] if "author" in book_or_value.keys() else ""
        isbn = book_or_value["isbn"] if "isbn" in book_or_value.keys() else None
    except (KeyError, IndexError, TypeError, AttributeError):
        if isinstance(book_or_value, dict):
            book_id = book_or_value.get("book_id")
            title = book_or_value.get("title")
            author = book_or_value.get("author", "")
            isbn = book_or_value.get("isbn")
        else:
            return DEFAULT_COVER_REL

    if not book_id or not title:
        return DEFAULT_COVER_REL

    cover_path, source = fetch_and_cache_book_cover(book_id, title, author, isbn)
    if cover_path:
        if persist and source:
            try:
                update_book_cover_in_db(book_id, cover_path, source)
            except Exception:
                pass
        return cover_path
    return DEFAULT_COVER_REL


def _safe_book_prefix(book_id):
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", str(book_id or "book"))[:24]
    return cleaned or "book"


def _validate_and_store_image_bytes(raw_bytes, book_id, min_width=10, min_height=10):
    """Validate actual image content with Pillow and save securely."""
    if not raw_bytes or len(raw_bytes) > MAX_COVER_BYTES:
        return False, "Cover image must be non-empty and at most 5 MB."

    try:
        with Image.open(BytesIO(raw_bytes)) as probe:
            probe.verify()

        with Image.open(BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in PIL_FORMAT_TO_EXT:
                return False, "Unsupported image format. Allowed: JPG, JPEG, PNG, WebP."
            width, height = img.size
            if width < min_width or height < min_height:
                return False, "Image dimensions are too small."

            ext = PIL_FORMAT_TO_EXT[fmt]
            UPLOAD_ABS_DIR.mkdir(parents=True, exist_ok=True)
            filename = f"{_safe_book_prefix(book_id)}_{secrets.token_hex(8)}.{ext}"
            target_path = (UPLOAD_ABS_DIR / filename).resolve()
            if target_path.parent != UPLOAD_ABS_DIR.resolve():
                return False, "Invalid upload destination."

            if fmt == "JPEG" and img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(target_path, format=fmt)
    except (UnidentifiedImageError, OSError, ValueError):
        return False, "Uploaded file is not a valid JPG, PNG, or WebP image."

    return True, f"{UPLOAD_REL_DIR}/{filename}"


def save_uploaded_cover(file_storage, book_id, previous_cover=None):
    """Securely validate and store a manually uploaded book cover."""
    if file_storage is None or not getattr(file_storage, "filename", ""):
        return False, "No image file selected."

    original_name = os.path.basename(file_storage.filename)
    if "." not in original_name:
        return False, "Image file must have a valid extension (.jpg, .jpeg, .png, .webp)."

    ext = original_name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False, "Invalid file type. Allowed formats: JPG, JPEG, PNG, WebP."

    raw_bytes = file_storage.read(MAX_COVER_BYTES + 1)
    if len(raw_bytes) > MAX_COVER_BYTES:
        return False, "Cover image exceeds the 5 MB upload limit."

    ok, result = _validate_and_store_image_bytes(raw_bytes, book_id)
    if not ok:
        return False, result

    if previous_cover and previous_cover != result:
        delete_local_cover_file(previous_cover)

    return True, result


def _download_image_bytes(url):
    if not _is_valid_external_url(url):
        return None
    clean_url = url.strip()
    if clean_url.startswith("http://"):
        clean_url = "https://" + clean_url[len("http://"):]

    try:
        resp = requests.get(
            clean_url,
            timeout=HTTP_TIMEOUT,
            headers={"User-Agent": "SmartLibrarySystem/2.0"},
        )
        if resp.status_code != 200:
            return None
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if ctype and not ctype.startswith("image/"):
            return None
        data = resp.content
        if len(data) < MIN_REMOTE_IMAGE_BYTES or len(data) > MAX_COVER_BYTES:
            return None
        return data
    except requests.RequestException:
        return None


def _lookup_by_isbn(isbn, title, author):
    if not _is_valid_isbn(isbn):
        return None, None
    clean_isbn = _clean_isbn(isbn)

    # 1a. Open Library Books API by ISBN
    try:
        ol_resp = requests.get(
            f"https://openlibrary.org/api/books?bibkeys=ISBN:{clean_isbn}&format=json&jscmd=data",
            timeout=HTTP_TIMEOUT,
        )
        if ol_resp.status_code == 200:
            payload = ol_resp.json().get(f"ISBN:{clean_isbn}", {})
            if payload:
                cand_title = payload.get("title", "")
                cand_authors = [a.get("name", "") for a in payload.get("authors", [])]
                cover_dict = payload.get("cover", {})
                img_url = cover_dict.get("large") or cover_dict.get("medium") or cover_dict.get("small")
                if img_url and _matches_book(
                    cand_title, cand_authors, title, author,
                    target_isbn=clean_isbn, cand_isbns=[clean_isbn]
                ):
                    return img_url, "isbn"
    except (requests.RequestException, ValueError):
        pass

    # 1b. Google Books API by ISBN
    try:
        gb_resp = requests.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": f"isbn:{clean_isbn}", "maxResults": 3},
            timeout=HTTP_TIMEOUT,
        )
        if gb_resp.status_code == 200:
            for item in gb_resp.json().get("items", []):
                info = item.get("volumeInfo", {})
                cand_isbns = [
                    ident.get("identifier", "")
                    for ident in info.get("industryIdentifiers", [])
                ]
                links = info.get("imageLinks", {})
                img_url = links.get("thumbnail") or links.get("smallThumbnail")
                if img_url and _matches_book(
                    info.get("title", ""),
                    info.get("authors", []),
                    title,
                    author,
                    target_isbn=clean_isbn,
                    cand_isbns=cand_isbns,
                ):
                    return img_url, "isbn"
    except (requests.RequestException, ValueError):
        pass

    # 1c. Open Library Covers direct ISBN endpoint (verified for real image bytes before acceptance)
    direct_url = f"https://covers.openlibrary.org/b/isbn/{clean_isbn}-L.jpg?default=false"
    return direct_url, "isbn"


def _lookup_google_books(title, author):
    core_title = _clean_title_for_query(title)
    clean_author = _clean_author_for_query(author)
    if not core_title:
        return None, None
    try:
        query = f"intitle:{core_title}"
        if clean_author:
            query += f"+inauthor:{clean_author}"
        resp = requests.get(
            "https://www.googleapis.com/books/v1/volumes",
            params={"q": query, "maxResults": 5},
            timeout=HTTP_TIMEOUT,
        )
        if resp.status_code != 200:
            return None, None
        for item in resp.json().get("items", []):
            info = item.get("volumeInfo", {})
            links = info.get("imageLinks", {})
            img_url = links.get("thumbnail") or links.get("smallThumbnail")
            if img_url and _matches_book(
                info.get("title", ""), info.get("authors", []), title, author
            ):
                return img_url, "google_books"
    except (requests.RequestException, ValueError):
        pass
    return None, None


def _lookup_open_library(title, author):
    core_title = _clean_title_for_query(title)
    clean_author = _clean_author_for_query(author)
    if not core_title:
        return None, None

    query_attempts = [{"title": core_title, "limit": 8}]
    if clean_author:
        query_attempts[0]["author"] = clean_author
        query_attempts.append({"q": f"{core_title} {clean_author}", "limit": 8})

    for params in query_attempts:
        try:
            resp = requests.get(
                "https://openlibrary.org/search.json",
                params=params,
                timeout=HTTP_TIMEOUT,
            )
            if resp.status_code != 200:
                continue
            for doc in resp.json().get("docs", []):
                cover_id = doc.get("cover_i")
                if not cover_id:
                    continue
                if _matches_book(
                    doc.get("title", ""),
                    doc.get("author_name", []),
                    title,
                    author,
                ):
                    return f"https://covers.openlibrary.org/b/id/{cover_id}-L.jpg?default=false", "open_library"
        except (requests.RequestException, ValueError):
            continue
    return None, None


def fetch_and_cache_book_cover(book_id, title, author, isbn=None, retry_missing=False):
    """
    Fetch and locally cache a verified book cover image.
    Priority: 1) Valid ISBN lookup, 2) Open Library / Google Books (normalized title+author).
    Returns (cover_rel_path_or_None, source_or_status).
    """
    valid_isbn = _clean_isbn(isbn) if _is_valid_isbn(isbn) else ""
    cache_key = (
        f"isbn:{valid_isbn}"
        if valid_isbn
        else f"ta:{_normalize_text(title)}|{_normalize_text(author)}"
    )

    with _CACHE_LOCK:
        cache = _load_cache()
        cached = cache.get(cache_key)
        if cached:
            if cached.get("status") == "missing":
                checked_at = float(cached.get("checked_at") or 0)
                if not retry_missing and (time.time() - checked_at) < MISSING_CACHE_TTL_SECONDS:
                    return None, "cached_missing"
            else:
                cached_path = cached.get("path")
                if cached_path and is_valid_local_cover(cached_path):
                    return cached_path, cached.get("source", "cache")

    def _try_candidate(img_url, source):
        if not img_url:
            return None
        raw_bytes = _download_image_bytes(img_url)
        if not raw_bytes:
            return None
        ok, stored_path = _validate_and_store_image_bytes(
            raw_bytes, book_id, min_width=60, min_height=80
        )
        if ok:
            with _CACHE_LOCK:
                latest_cache = _load_cache()
                latest_cache[cache_key] = {"path": stored_path, "source": source, "status": "ok"}
                _save_cache(latest_cache)
            return stored_path, source
        return None

    lookup_steps = []
    if valid_isbn:
        lookup_steps.append(lambda: _lookup_by_isbn(valid_isbn, title, author))
    lookup_steps.append(lambda: _lookup_open_library(title, author))
    lookup_steps.append(lambda: _lookup_google_books(title, author))

    for step in lookup_steps:
        img_url, source = step()
        hit = _try_candidate(img_url, source)
        if hit:
            return hit

    with _CACHE_LOCK:
        latest_cache = _load_cache()
        latest_cache[cache_key] = {"status": "missing", "checked_at": time.time()}
        _save_cache(latest_cache)
    return None, "missing"


def backfill_missing_covers(limit=None, retry_missing=True):
    """Safely fetch covers for existing books without overwriting manual uploads."""
    connection = connect_db()
    try:
        rows = connection.execute(
            """
            SELECT book_id, title, author, isbn, cover_image, cover_source
            FROM books
            ORDER BY book_id
            """
        ).fetchall()
    finally:
        connection.close()

    summary = {
        "processed": 0,
        "matched": 0,
        "missing": 0,
        "failed": 0,
        "skipped": 0,
        "details": [],
    }

    for row in rows:
        if limit is not None and summary["processed"] >= limit:
            break

        source = (row["cover_source"] or "").strip().lower()
        existing = (row["cover_image"] or "").strip()

        # Never overwrite manual uploads or already valid cached covers
        if source == "manual" or (existing and is_valid_local_cover(existing)):
            summary["skipped"] += 1
            continue

        summary["processed"] += 1
        try:
            cover_path, match_source = fetch_and_cache_book_cover(
                row["book_id"],
                row["title"],
                row["author"],
                row["isbn"],
                retry_missing=retry_missing,
            )
            if cover_path:
                update_book_cover_in_db(row["book_id"], cover_path, match_source)
                summary["matched"] += 1
                summary["details"].append(
                    {"book_id": row["book_id"], "status": "matched", "source": match_source}
                )
            else:
                summary["missing"] += 1
                summary["details"].append(
                    {"book_id": row["book_id"], "status": "missing", "source": match_source}
                )
        except Exception as error:
            summary["failed"] += 1
            summary["details"].append(
                {"book_id": row["book_id"], "status": "failed", "error": str(error)}
            )

    return summary
