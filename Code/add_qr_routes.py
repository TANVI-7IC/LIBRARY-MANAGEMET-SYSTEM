from pathlib import Path
import shutil

path = Path("app.py")
content = path.read_text(encoding="utf-8")

if "import qrcode" in content or "def book_details(" in content:
    print("QR routes or imports already exist. No changes made.")
    raise SystemExit

if "    flash\n)" not in content:
    print("ERROR: Flask import section did not match. No changes made.")
    raise SystemExit

marker = "# ==========================================================\n# MANAGE MEMBERS"

if content.count(marker) != 1:
    print("ERROR: Could not identify the route insertion point. No changes made.")
    raise SystemExit

shutil.copy2(path, "app_before_qr.py")

content = content.replace(
    "import secrets\n",
    "import secrets\nimport qrcode\nfrom io import BytesIO\n",
    1
)

content = content.replace(
    "    flash\n)",
    "    flash,\n    send_file\n)",
    1
)

new_routes = '''
# ==========================================================
# QR CODE BOOK DETAILS AND DOWNLOAD
# ==========================================================

@app.route("/book/<book_id>")
@login_required
def book_details(book_id):

    book = next(
        (item for item in get_all_books()
         if item["book_id"] == book_id),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    return render_template(
        "book_details.html",
        book=book,
        username=session.get("username"),
        role=session.get("role")
    )


@app.route("/book/<book_id>/qr")
@login_required
def download_book_qr(book_id):

    book = next(
        (item for item in get_all_books()
         if item["book_id"] == book_id),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    book_url = url_for(
        "book_details",
        book_id=book_id,
        _external=True
    )

    qr_image = qrcode.make(book_url)

    image_buffer = BytesIO()
    qr_image.save(image_buffer, format="PNG")
    image_buffer.seek(0)

    return send_file(
        image_buffer,
        mimetype="image/png",
        as_attachment=True,
        download_name=f"{book_id}_QR.png"
    )


'''

content = content.replace(marker, new_routes + marker, 1)
path.write_text(content, encoding="utf-8")

print("SUCCESS: QR code routes added!")
print("Backup: app_before_qr.py")
