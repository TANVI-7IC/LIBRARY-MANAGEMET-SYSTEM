
import os
import secrets
import qrcode
from io import BytesIO

from datetime import date, timedelta
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    send_file
)

from modules.authentication_management import (
    login_user,
    register_member_user,
    register_user
)

from modules.database_management import (
    get_library_statistics,
    get_all_books,
    get_all_members,
    get_all_transactions,
    add_member_to_db,
    search_book_in_db,
    add_book_to_db,
    update_book_in_db,
    delete_book_from_db,
    issue_book_to_db,
    return_book_to_db,
    renew_book_in_db,
    get_overdue_transactions,
    get_category_statistics,
    get_most_borrowed_books,
    get_member_borrowing_statistics,
    get_low_stock_books,
    record_fine_payment,
    get_all_reservations,
    cancel_reservation_in_db,
    get_member_portal_data,
    connect_db,
    get_library_settings,
    update_library_settings
)


from modules.ebook_management import (
    upload_digital_book,
    get_ebook_submissions,
    review_digital_book,
    get_approved_ebooks,
    get_approved_ebook_file,
    update_ebook_download_permission
)

# ==========================================================
# APPLICATION CONFIGURATION
# ==========================================================

app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY",
    secrets.token_hex(32)
)

app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False

# ==========================================================
# GLOBAL LIBRARY SETTINGS FOR ALL TEMPLATES
# ==========================================================

@app.context_processor
def inject_library_settings():
    return {
        "library_settings": get_library_settings()
    }



# ==========================================================
# LOGIN REQUIRED DECORATOR
# ==========================================================

def login_required(function):

    @wraps(function)
    def decorated_function(*args, **kwargs):

        if "username" not in session:
            flash("Please log in to access your dashboard.", "error")
            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return decorated_function


# ==========================================================
# HOME PAGE
# ==========================================================

@app.route("/")
def home():

    return render_template("index.html")


# ==========================================================
# LOGIN PAGE
# ==========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if "username" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        success, result = login_user(username, password)

        if success:

            session.clear()
            session.permanent = True

            session["username"] = result["username"]
            session["role"] = result["role"]

            flash("Login successful. Welcome!", "success")

            if result["role"] == "Member":
                return redirect(url_for("member_portal"))

            return redirect(url_for("dashboard"))

        flash(result, "error")

    return render_template("login.html")


# ==========================================================
# ROLE-BASED DASHBOARD
# ==========================================================

@app.route("/dashboard")
@login_required
def dashboard():

    role = session.get("role")

    if role == "Member":
        return redirect(url_for("member_portal"))

    if role not in ("Admin", "Librarian", "Staff", "Member"):
        session.clear()
        flash("Your account role is not supported.", "error")
        return redirect(url_for("login"))

    statistics = dict(get_library_statistics())

    categories = get_category_statistics()
    reservations = get_all_reservations()
    overdue_transactions = get_overdue_transactions()
    recent_transactions = get_all_transactions()[:5]

    active_reservations = [
        reservation for reservation in reservations
        if reservation["status"] in ("Waiting", "Ready")
    ]

    return render_template(
        "dashboard.html",
        username=session.get("username"),
        role=role,
        statistics=statistics,
        categories=categories,
        reservations=active_reservations,
        overdue_transactions=overdue_transactions,
        recent_transactions=recent_transactions
    )

# VIEW AND SEARCH BOOKS
# ==========================================================

@app.route("/books")
@login_required
def books():

    keyword = request.args.get("keyword", "").strip()

    if keyword:
        book_list = search_book_in_db(keyword)
    else:
        book_list = get_all_books()

    return render_template(
        "books.html",
        books=book_list,
        keyword=keyword,
        username=session.get("username"),
        role=session.get("role")
    )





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


# ==========================================================
# MANAGE MEMBERS
# ==========================================================

@app.route("/members", methods=["GET", "POST"])
@login_required
def manage_members():

    role = session.get("role")

    # Only Admin and Librarian can register members
    if request.method == "POST":

        if role not in ("Admin", "Librarian"):
            flash("You are not authorized to add members.", "error")
            return redirect(url_for("manage_members"))

        member = {
            "member_id": request.form.get("member_id", "").strip(),
            "name": request.form.get("name", "").strip(),
            "email": request.form.get("email", "").strip(),
            "category": request.form.get("category", "").strip(),
            "registration_date": request.form.get("registration_date", "").strip(),
            "validity": request.form.get("validity", "").strip(),
            "status": request.form.get("status", "Active").strip()
        }

        if add_member_to_db(member):
            flash("Member added successfully!", "success")
        else:
            flash("Unable to add member. Please check the details.", "error")

        return redirect(url_for("manage_members"))

    # Admin, Librarian and Staff can view members
    if role not in ("Admin", "Librarian", "Staff"):
        flash("You are not authorized to view members.", "error")
        return redirect(url_for("dashboard"))

    return render_template(
        "members.html",
        members=get_all_members(),
        username=session.get("username"),
        role=role
    )



# ==========================================================
# VIEW TRANSACTIONS
# ==========================================================

@app.route("/transactions")
@login_required
def view_transactions():

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to view transactions.", "error")
        return redirect(url_for("dashboard"))

    return render_template(
        "transactions.html",
        transactions=get_all_transactions(),
        username=session.get("username"),
        role=session.get("role")
    )


# ==========================================================
# ADD BOOK
# ==========================================================

@app.route("/add-book", methods=["GET", "POST"])
@login_required
def add_book():

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to add books.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        book = {
            "book_id": request.form.get("book_id", "").strip(),
            "title": request.form.get("title", "").strip(),
            "author": request.form.get("author", "").strip(),
            "category": request.form.get("category", "").strip(),
            "isbn": request.form.get("isbn", "").strip(),
            "publisher": request.form.get("publisher", "").strip(),
            "total_copies": request.form.get("total_copies", "").strip(),
            "shelf_location": request.form.get("shelf_location", "").strip()
        }

        if add_book_to_db(book):
            flash("Book added successfully!", "success")
            return redirect(url_for("books"))

        flash(
            "Unable to add book. Check the details or duplicate ID/ISBN.",
            "error"
        )

    return render_template("add_book.html")


# ==========================================================
# EDIT BOOK
# ==========================================================

@app.route("/edit-book/<book_id>", methods=["GET", "POST"])
@login_required
def edit_book(book_id):

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to edit books.", "error")
        return redirect(url_for("dashboard"))

    books = get_all_books()

    book = next(
        (item for item in books if item["book_id"] == book_id),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    if request.method == "POST":

        success = update_book_in_db(
            book_id,
            request.form.get("title", "").strip(),
            request.form.get("author", "").strip(),
            request.form.get("category", "").strip(),
            request.form.get("isbn", "").strip(),
            request.form.get("publisher", "").strip(),
            request.form.get("total_copies", "").strip(),
            request.form.get("shelf_location", "").strip()
        )

        if success:
            flash("Book updated successfully!", "success")
            return redirect(url_for("books"))

        flash("Unable to update book. Please check the details.", "error")

    return render_template(
        "edit_book.html",
        book=book
    )


# ==========================================================
# DELETE BOOK
# ==========================================================

@app.route("/delete-book/<book_id>", methods=["POST"])
@login_required
def delete_book(book_id):

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to delete books.", "error")
        return redirect(url_for("books"))

    if delete_book_from_db(book_id):
        flash("Book deleted successfully!", "success")
    else:
        flash(
            "Unable to delete book. It may have transaction history.",
            "error"
        )

    return redirect(url_for("books"))


# ==========================================================
# ISSUE BOOK
# ==========================================================

@app.route("/issue-book", methods=["GET", "POST"])
@login_required
def issue_book():

    if session.get("role") not in ("Admin", "Librarian", "Staff"):
        flash("You are not authorized to issue books.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        book_id = request.form.get("book_id", "").strip()
        member_id = request.form.get("member_id", "").strip()
        due_date = request.form.get("due_date", "").strip()

        message = issue_book_to_db(
            book_id,
            member_id,
            due_date
        )

        if "successfully" in message.lower():
            flash(message, "success")
            return redirect(url_for("issue_book"))

        flash(message, "error")

    settings = get_library_settings()
    loan_period = int(settings.get("loan_period", 14))

    default_due_date = (
        date.today() + timedelta(days=loan_period)
    ).isoformat()

    return render_template(
        "issue_book.html",
        books=get_all_books(),
        default_due_date=default_due_date
    )


# ==========================================================
# RETURN BOOK
# ==========================================================

@app.route("/return-book", methods=["GET", "POST"])
@login_required
def return_book():

    if session.get("role") not in ("Admin", "Librarian", "Staff"):
        flash("You are not authorized to return books.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        transaction_id = request.form.get(
            "transaction_id", ""
        ).strip()

        message = return_book_to_db(transaction_id)

        if "book returned successfully" in message.lower():
            flash(message, "success")
            return redirect(url_for("return_book"))

        flash(message, "error")

    return render_template("return_book.html")


# ==========================================================
# RENEW BOOK
# ==========================================================

@app.route("/renew-book", methods=["GET", "POST"])
@login_required
def renew_book():

    if session.get("role") not in ("Admin", "Librarian", "Staff"):
        flash("You are not authorized to renew books.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        transaction_id = request.form.get(
            "transaction_id", ""
        ).strip()

        additional_days = request.form.get(
            "additional_days", "7"
        ).strip()

        message = renew_book_in_db(
            transaction_id,
            additional_days
        )

        if "book renewed successfully" in message.lower():
            flash(message, "success")
            return redirect(url_for("renew_book"))

        flash(message, "error")

    return render_template("renew_book.html")




# ==========================================================
# MEMBER PORTAL
# ==========================================================

@app.route("/member-portal")
@login_required
def member_portal():

    if session.get("role") != "Member":
        flash("This portal is only for library members.", "error")
        return redirect(url_for("dashboard"))

    member_id = session.get("username")
    portal_data = get_member_portal_data(member_id)

    if portal_data is None:
        session.clear()
        flash("Member account not found. Please contact the library.", "error")
        return redirect(url_for("login"))

    return render_template(
        "member_portal.html",
        data=portal_data,
        username=member_id
    )


# ==========================================================
# CREATE MEMBER PORTAL ACCOUNT
# ==========================================================

@app.route("/create-member-account", methods=["GET", "POST"])
@login_required
def create_member_account():

    if session.get("role") not in ("Admin", "Librarian"):
        flash("Only Admin or Librarian can create member accounts.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        member_id = request.form.get("member_id", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
        else:
            success, message = register_member_user(
                member_id,
                password
            )

            flash(
                message,
                "success" if success else "error"
            )

            if success:
                return redirect(url_for("create_member_account"))

    return render_template("create_member_account.html")


# ==========================================================
# SYSTEM SETTINGS
# ==========================================================

@app.route("/system-settings", methods=["GET", "POST"])
@login_required
def system_settings():

    if session.get("role") != "Admin":
        flash("Only Admin can access System Settings.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        settings = {
            "library_name": request.form.get("library_name", "").strip(),
            "fine_per_day": request.form.get("fine_per_day", "").strip(),
            "student_limit": request.form.get("student_limit", "").strip(),
            "teacher_limit": request.form.get("teacher_limit", "").strip(),
            "public_limit": request.form.get("public_limit", "").strip(),
            "loan_period": request.form.get("loan_period", "").strip()
        }

        success, message = update_library_settings(settings)

        flash(message, "success" if success else "error")

        return redirect(url_for("system_settings"))

    return render_template(
        "system_settings.html",
        settings=get_library_settings()
    )


# ==========================================================
# LOGOUT
# ==========================================================

@app.route("/logout")
@login_required
def logout():

    session.clear()

    flash("You have been logged out successfully.", "success")

    return redirect(url_for("home"))

@app.route("/management/<page>", methods=["GET", "POST"])
@login_required
def management(page):

    role = session.get("role")

    allowed_pages = ("reservations", "fines", "reports", "analytics", "member_accounts", "staff_accounts")

    if page not in allowed_pages:
        flash("Page not found.", "error")
        return redirect(url_for("dashboard"))

    if page != "reservations" and role not in ("Admin", "Librarian"):
        flash("You are not authorized to access this page.", "error")
        return redirect(url_for("dashboard"))

    if page == "member_accounts":

        if role not in ("Admin", "Librarian"):
            flash("Only Admin or Librarian can create member accounts.", "error")
            return redirect(url_for("dashboard"))

        if request.method == "POST":

            member_id = request.form.get("member_id", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if password != confirm_password:
                flash("Passwords do not match.", "error")
            else:
                success, message = register_member_user(
                    member_id,
                    password
                )

                flash(message, "success" if success else "error")

            return redirect(url_for("management", page="member_accounts"))

        data = {}

    elif page == "staff_accounts":

        if role != "Admin":
            flash("Only Admin can manage Staff and Librarian accounts.", "error")
            return redirect(url_for("dashboard"))

        if request.method == "POST":

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            selected_role = request.form.get("account_role", "")

            if password != confirm_password:
                flash("Passwords do not match.", "error")
            else:
                success, message = register_user(
                    username,
                    password,
                    selected_role
                )
                flash(message, "success" if success else "error")

            return redirect(url_for("management", page="staff_accounts"))

        connection = connect_db()

        try:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT username, role, created_at FROM users "
                "WHERE role IN ('Staff', 'Librarian') ORDER BY role, username"
            )
            data = {"users": [dict(row) for row in cursor.fetchall()]}
        finally:
            connection.close()

    elif page == "reservations":

        if role not in ("Admin", "Librarian", "Staff"):
            return redirect(url_for("dashboard"))

        if request.method == "POST":

            if role not in ("Admin", "Librarian"):
                flash("Only Admin or Librarian can cancel reservations.", "error")
            else:
                message = cancel_reservation_in_db(
                    request.form.get("reservation_id", "")
                )
                flash(
                    message,
                    "success" if "successfully" in message.lower() else "error"
                )

            return redirect(url_for("management", page=page))

        data = {
            "reservations": get_all_reservations()
        }

    elif page == "fines":

        if request.method == "POST":

            message = record_fine_payment(
                request.form.get("transaction_id", ""),
                request.form.get("amount_paid", ""),
                request.form.get("payment_method", ""),
                request.form.get("reference_id", "") or None
            )

            flash(
                message,
                "success" if "success" in message.lower() else "error"
            )

            return redirect(url_for("management", page=page))

        data = {
            "transactions": [
                transaction
                for transaction in get_all_transactions()
                if transaction["status"] == "Returned"
                and float(transaction["fine_amount"] or 0) > 0
            ]
        }

    elif page == "reports":

        data = {
            "transactions": get_all_transactions(),
            "overdue": get_overdue_transactions()
        }

    else:

        data = {
            "categories": get_category_statistics(),
            "popular": get_most_borrowed_books(),
            "members": get_member_borrowing_statistics(),
            "low_stock": get_low_stock_books()
        }

    return render_template(
        "management.html",
        page=page,
        data=data,
        username=session.get("username"),
        role=role
    )
# ==========================================================
# E-BOOK SECURITY HELPERS
# ==========================================================

def ebook_role_required(*allowed_roles):

    def decorator(function):

        @wraps(function)
        @login_required
        def decorated_function(*args, **kwargs):

            if session.get("role") not in allowed_roles:
                flash("You do not have permission to perform this action.", "error")
                return redirect(url_for("ebook_library"))

            return function(*args, **kwargs)

        return decorated_function

    return decorator


def get_ebook_csrf_token():

    if "ebook_csrf_token" not in session:
        session["ebook_csrf_token"] = secrets.token_urlsafe(32)

    return session["ebook_csrf_token"]


def validate_ebook_csrf():

    submitted_token = request.form.get("csrf_token", "")
    stored_token = session.get("ebook_csrf_token", "")

    return bool(
        submitted_token
        and stored_token
        and secrets.compare_digest(submitted_token, stored_token)
    )


# ==========================================================
# ==========================================================
# E-BOOK DIGITAL LIBRARY
# ==========================================================

@app.route("/ebooks")
@login_required
def ebook_library():

    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()

    all_ebooks = get_approved_ebooks()

    categories = sorted({
        book["category"]
        for book in all_ebooks
        if book.get("category")
    })

    ebooks = get_approved_ebooks(
        search=search,
        category=category
    )

    return render_template(
        "ebook_library.html",
        ebooks=ebooks,
        categories=categories,
        search=search,
        selected_category=category,
        role=session.get("role"),
        username=session.get("username")
    )


# ==========================================================
# E-BOOK UPLOAD
# ==========================================================

@app.route("/ebooks/upload", methods=["GET", "POST"])
@ebook_role_required("Admin", "Librarian")
def upload_ebook():

    if request.method == "POST":

        if not validate_ebook_csrf():
            flash("Security validation failed. Please try again.", "error")
            return redirect(url_for("upload_ebook"))

        metadata = {
            "title": request.form.get("title", ""),
            "author": request.form.get("author", ""),
            "category": request.form.get("category", ""),
            "genre": request.form.get("genre", ""),
            "description": request.form.get("description", ""),
            "publisher": request.form.get("publisher", ""),
            "publication_year": request.form.get("publication_year", ""),
            "language": request.form.get("language", "English"),
            "isbn": request.form.get("isbn", "")
        }

        uploaded_file = request.files.get("ebook_file")

        success, message, ebook_id = upload_digital_book(
            uploaded_file,
            metadata,
            session.get("username"),
            session.get("role")
        )

        if success:
            flash(
                "E-Book submitted successfully. It is awaiting Admin approval.",
                "success"
            )
            return redirect(url_for("ebook_library"))

        flash(message, "error")

    return render_template(
        "ebook_upload.html",
        csrf_token=get_ebook_csrf_token(),
        username=session.get("username")
    )


# ==========================================================
# ADMIN: E-BOOK SUBMISSION MANAGEMENT
# ==========================================================

@app.route("/ebooks/manage", methods=["GET", "POST"])
@ebook_role_required("Admin")
def manage_ebooks():

    if request.method == "POST":

        if not validate_ebook_csrf():
            flash("Security validation failed. Please try again.", "error")
            return redirect(url_for("manage_ebooks"))

        ebook_id = request.form.get("ebook_id", "").strip()
        decision = request.form.get("decision", "").strip()
        rejection_reason = request.form.get("rejection_reason", "").strip()

        download_allowed = request.form.get("download_allowed") == "1"

        success, message = review_digital_book(
            ebook_id,
            session.get("username"),
            session.get("role"),
            decision,
            rejection_reason,
            download_allowed
        )

        flash(message, "success" if success else "error")

        return redirect(url_for("manage_ebooks"))

    submissions = get_ebook_submissions()

    return render_template(
        "ebook_manage.html",
        submissions=submissions,
        csrf_token=get_ebook_csrf_token(),
        username=session.get("username")
    )


# ==========================================================
# E-BOOK: SECURE ONLINE READING
# ==========================================================

@app.route("/ebooks/read/<ebook_id>")
@login_required
def read_ebook(ebook_id):

    book, file_path = get_approved_ebook_file(ebook_id)

    if book is None:
        flash("This E-Book is unavailable or has not been approved.", "error")
        return redirect(url_for("ebook_library"))

    return send_file(
        file_path,
        mimetype="application/pdf",
        as_attachment=False,
        download_name=book["original_filename"] or "ebook.pdf"
    )


# ==========================================================
# E-BOOK: PERMISSION-BASED DOWNLOAD
# ==========================================================

@app.route("/ebooks/download/<ebook_id>")
@login_required
def download_ebook(ebook_id):

    book, file_path = get_approved_ebook_file(ebook_id)

    if book is None:
        flash("This E-Book is unavailable or has not been approved.", "error")
        return redirect(url_for("ebook_library"))

    if not book["download_allowed"]:
        flash("Downloading this E-Book is restricted by the library.", "error")
        return redirect(url_for("ebook_library"))

    return send_file(
        file_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=book["original_filename"] or "ebook.pdf"
    )


# ==========================================================
# ADMIN: CHANGE EXISTING E-BOOK DOWNLOAD PERMISSION
# ==========================================================

@app.route("/ebooks/manage-download", methods=["POST"])
@ebook_role_required("Admin")
def manage_ebook_download():

    if not validate_ebook_csrf():
        flash("Security validation failed. Please try again.", "error")
        return redirect(url_for("manage_ebooks"))

    ebook_id = request.form.get("ebook_id", "").strip()
    allowed = request.form.get("download_allowed") == "1"

    success, message = update_ebook_download_permission(
        ebook_id,
        allowed,
        session.get("role")
    )

    flash(message, "success" if success else "error")
    return redirect(url_for("manage_ebooks"))


# APPLICATION START
# ==========================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
