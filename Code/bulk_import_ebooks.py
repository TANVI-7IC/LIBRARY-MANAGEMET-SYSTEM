import csv
import io
import os
import re
import hashlib
import urllib.request
from urllib.parse import urljoin, urlparse
from html.parser import HTMLParser

from modules.ebook_management import (
    upload_digital_book,
    initialize_ebook_database,
    MAX_PDF_SIZE
)
from modules.database_management import connect_db


CSV_FILE = "open_textbooks.csv"
TARGET = 200
USERNAME = "library_admin"


class PDFLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        attrs = dict(attrs)
        href = attrs.get("href", "")
        label = attrs.get("title", "") + " " + attrs.get("download", "")
        if href and (".pdf" in href.lower() or "pdf" in label.lower()):
            self.links.append(href)


def request_url(url, limit):
    if urlparse(url).scheme not in ("http", "https"):
        return None, None

    req = urllib.request.Request(
        url,
        headers={"User-Agent": "SmartLibraryOpenBookImporter/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            data = response.read(limit + 1)
            return data, response.headers.get("Content-Type", "").lower()
    except Exception:
        return None, None


def get_pdf(url):
    data, content_type = request_url(url, MAX_PDF_SIZE)

    if not data:
        return None

    if len(data) <= MAX_PDF_SIZE and b"%PDF-" in data[:1024]:
        return data

    # Some catalogue PDF links open a webpage instead.
    if "html" not in content_type and b"<html" not in data[:1000].lower():
        return None

    parser = PDFLinks()
    try:
        parser.feed(data[:2_000_000].decode("utf-8", errors="ignore"))
    except Exception:
        return None

    for link in parser.links[:10]:
        candidate = urljoin(url, link)
        pdf_data, _ = request_url(candidate, MAX_PDF_SIZE)

        if (
            pdf_data
            and len(pdf_data) <= MAX_PDF_SIZE
            and b"%PDF-" in pdf_data[:1024]
        ):
            return pdf_data

    return None


def allowed_license(value):
    license_name = (value or "").lower()

    if "all rights reserved" in license_name:
        return False

    if "no derivatives" in license_name or "cc by-nd" in license_name:
        return False

    allowed_terms = (
        "public domain",
        "cc0",
        "creative commons",
        "attribution",
        "free documentation license",
        "gnu fdl"
    )
    return any(term in license_name for term in allowed_terms)


def clean_author(value):
    value = (value or "").strip()
    value = re.sub(r"\s*-\s*Author\s*$", "", value, flags=re.I)
    return value.strip(" ;,")


def main():
    if not os.path.exists(CSV_FILE):
        print("ERROR: open_textbooks.csv not found.")
        return

    initialized, message = initialize_ebook_database()
    if not initialized:
        print(message)
        return

    connection = connect_db()
    try:
        rows = connection.execute(
            "SELECT title, author, sha256 FROM digital_books"
        ).fetchall()
        existing_titles = {
            (r["title"].strip().casefold(), r["author"].strip().casefold())
            for r in rows
        }
        existing_hashes = {r["sha256"] for r in rows}
    finally:
        connection.close()

    imported = 0
    skipped = 0
    failed = 0
    attempted = 0

    with open(CSV_FILE, "r", encoding="utf-8-sig", newline="") as file:
        books = csv.DictReader(file)

        for book in books:
            if imported >= TARGET:
                break

            title = (book.get("Title") or "").strip()
            author = clean_author(book.get("Contributors"))
            license_name = book.get("License", "")
            publisher = (book.get("Publisher") or "").strip()
            description = (book.get("Description") or "").strip()
            year = (book.get("Copyright year") or "").strip()
            isbn = (book.get("ISBN13") or book.get("ISBN10") or "").strip()

            if not title or not author or not allowed_license(license_name):
                skipped += 1
                continue

            identity = (title.casefold(), author.casefold())
            if identity in existing_titles:
                skipped += 1
                continue

            pdf_urls = []
            for number in range(1, 7):
                if (book.get(f"Type {number}") or "").strip().lower() == "pdf":
                    link = (book.get(f"URL {number}") or "").strip()
                    if link:
                        pdf_urls.append(link)

            if not pdf_urls:
                skipped += 1
                continue

            attempted += 1
            pdf_data = None

            for url in pdf_urls:
                pdf_data = get_pdf(url)
                if pdf_data:
                    break

            if not pdf_data:
                failed += 1
                print(f"PDF unavailable: {title}")
                continue

            digest = hashlib.sha256(pdf_data).hexdigest()
            if digest in existing_hashes:
                skipped += 1
                continue

            subject = (book.get("Subject 1") or "Academic").strip()
            category = subject.split(" - ")[0].strip() or "Academic"
            genre = (book.get("Subject 2") or "").strip()

            try:
                publication_year = int(year) if year else ""
            except ValueError:
                publication_year = ""

            metadata = {
                "title": title,
                "author": author,
                "category": category[:80],
                "genre": genre[:80],
                "description": description[:2000],
                "publisher": publisher[:150],
                "publication_year": publication_year,
                "language": "English",
                "isbn": isbn[:30]
            }

            class UploadedPDF:
                filename = "open_book.pdf"
                stream = io.BytesIO(pdf_data)

            success, result, ebook_id = upload_digital_book(
                UploadedPDF(), metadata, USERNAME, "Admin"
            )

            if success:
                imported += 1
                existing_titles.add(identity)
                existing_hashes.add(digest)
                print(f"IMPORTED [{imported}/{TARGET}]: {title} ({ebook_id})")
            else:
                failed += 1
                print(f"FAILED: {title} - {result}")

    print("\n========== BULK IMPORT REPORT ==========")
    print("Successfully imported:", imported)
    print("Skipped:", skipped)
    print("Failed/unavailable:", failed)
    print("PDF candidates attempted:", attempted)
    print("Approval status: Pending Admin approval")
    print("Storage folder: DigitalBooks")
    print("========================================")


if __name__ == "__main__":
    main()
