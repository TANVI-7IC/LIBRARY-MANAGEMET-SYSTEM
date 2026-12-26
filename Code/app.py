
import hmac
import os
import secrets
from io import BytesIO
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)
except ImportError:
    pass

try:
    import qrcode
except ImportError:
    qrcode = None

from datetime import date, timedelta
from functools import wraps

from flask import (
    Flask,
    Response,
    abort,
    jsonify,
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
    DB_FOLDER,
    initialize_database,
    get_library_statistics,
    get_all_books,
    get_all_members,
    get_all_transactions,
    add_member_to_db,
    update_member_email,
    validate_email,
    search_book_in_db,
    add_book_to_db,
    update_book_in_db,
    update_book_cover_in_db,
    remove_book_cover_in_db,
    delete_book_from_db,
    issue_book_to_db,
    return_book_to_db,
    renew_book_in_db,
    get_overdue_transactions,
    get_category_statistics,
    get_most_borrowed_books,
    get_member_borrowing_statistics,
    get_low_stock_books,
    get_transactions_with_pending_fines,
    get_monthly_borrowing_summary,
    record_fine_payment,
    get_all_reservations,
    cancel_reservation_in_db,
    get_member_portal_data,
    record_member_activity,
    record_recommendation_dismissal,
    connect_db,
    get_library_settings,
    update_library_settings,
    get_email_settings,
    update_email_settings
)
from modules.book_covers import (
    DEFAULT_COVER_REL,
    MAX_COVER_BYTES,
    backfill_missing_covers,
    delete_local_cover_file,
    fetch_and_cache_book_cover,
    resolve_book_cover,
    resolve_cover_rel_path,
    save_uploaded_cover,
)
from modules.email_notifications import (
    get_email_dashboard_metrics,
    get_email_logs,
    get_smtp_status,
    run_daily_notifications,
    send_test_email
)
from modules.notification_scheduler import (
    get_scheduler_status,
    reschedule_notification_job,
    start_notification_scheduler
)
from modules.reservation_management import reserve_book


from modules.ebook_management import (
    initialize_ebook_database,
    upload_digital_book,
    get_ebook_submissions,
    review_digital_book,
    get_approved_ebook_categories,
    get_approved_ebooks,
    get_approved_ebook_detail,
    get_approved_ebook_file,
    get_approved_ebook_for_reader,
    render_ebook_page_image,
    search_ebook_text,
    record_ebook_open,
    update_ebook_progress,
    get_ebook_reading_progress,
    get_ebook_bookmarks,
    add_ebook_bookmark,
    delete_ebook_bookmark,
    get_user_ebook_bookshelf,
    get_user_ebooks_in_progress,
    get_user_ebook_reading_history,
    get_user_ebook_bookmarks,
    get_user_completed_ebooks,
    get_user_ebook_statistics,
    update_ebook_download_permission,
    toggle_ebook_bookshelf,
    log_ebook_download,
)
from modules.bookloop_management import (
    BOOKLOOP_CATEGORIES,
    BOOKLOOP_CONDITIONS,
    BOOKLOOP_LISTING_TYPES,
    BOOKLOOP_REPORT_REASONS,
    add_wishlist_item,
    admin_moderate_listing,
    admin_resolve_report,
    admin_suspend_all_member_listings,
    cancel_bookloop_transaction,
    change_listing_status,
    confirm_bookloop_handover,
    create_bookloop_listing,
    create_bookloop_request,
    get_admin_bookloop_overview,
    get_bookloop_impact_metrics,
    get_listing_detail,
    get_marketplace_listings,
    get_member_requests_overview,
    get_member_transactions,
    get_member_trust_profile,
    get_member_wishlist,
    get_related_listings,
    get_transaction_detail,
    initialize_bookloop_database,
    remove_wishlist_item,
    respond_to_bookloop_request,
    submit_listing_report,
    submit_transaction_review,
    update_bookloop_listing,
)
from modules.bookloop_matching import (
    get_smart_exchange_matches,
    get_smart_marketplace_recommendations,
)
from modules.ai_assistant import (
    SmartLibAIService,
    allowed_modes_for_role,
    build_turn_context,
    clear_user_ai_session,
    get_ai_provider_status,
    get_session_messages,
    get_suggested_questions,
    get_user_ai_session,
    initialize_ai_database,
    list_user_ai_sessions,
    save_ai_feedback,
)
from modules.bookloop_notifications import (
    notify_handover_progress,
    notify_listing_withdrawn,
    notify_new_request,
    notify_new_smart_matches_for_member,
    notify_request_decision,
)

# ==========================================================
# APPLICATION CONFIGURATION
# ==========================================================

def _load_or_create_secret_key():
    env_key = os.environ.get("SECRET_KEY", "").strip()
    if env_key and not env_key.startswith("replace-with-"):
        return env_key

    key_file = os.path.join(DB_FOLDER, ".secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as handle:
            existing = handle.read().strip()
            if existing:
                return existing

    new_key = secrets.token_hex(32)
    with open(key_file, "w", encoding="utf-8") as handle:
        handle.write(new_key)
    return new_key


app = Flask(__name__)

app.config["SECRET_KEY"] = _load_or_create_secret_key()

app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=2)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024

initialize_database()
initialize_ebook_database()
initialize_ai_database()
start_notification_scheduler(app)


# ==========================================================
# CSRF PROTECTION & GLOBAL TEMPLATE CONTEXT
# ==========================================================

def generate_csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


@app.before_request
def validate_csrf_token():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        session_token = session.get("_csrf_token")
        submitted_token = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRFToken")
            or ""
        )
        if not session_token or not hmac.compare_digest(session_token, submitted_token):
            abort(400, description="Invalid or missing CSRF token.")


def cover_url_for(cover_value):
    resolved = resolve_book_cover(cover_value)
    if resolved.startswith(("http://", "https://")):
        return resolved
    return url_for("static", filename=resolved)


@app.context_processor
def inject_library_settings():
    role = session.get("role", "") if session.get("username") else ""
    return {
        "library_settings": get_library_settings(),
        "csrf_token": generate_csrf_token,
        "cover_url_for": cover_url_for,
        "default_cover_url": url_for("static", filename=DEFAULT_COVER_REL),
        "ai_allowed_modes": allowed_modes_for_role(role) if role else [],
    }


@app.errorhandler(413)
def request_entity_too_large(_error):
    flash("Uploaded file is too large (max 5 MB for book covers, 25 MB for e-books).", "error")
    return redirect(request.referrer or url_for("books"))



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

    if role not in ("Admin", "Librarian", "Staff"):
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
        if session.get("role") == "Member":
            record_member_activity(
                session.get("username", ""),
                "search",
                search_query=keyword,
            )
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
         if item["book_id"].upper() == book_id.upper()),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    if resolve_book_cover(book, allow_remote=False) == DEFAULT_COVER_REL:
        resolved_cover = resolve_book_cover(book, persist=True, allow_remote=True)
        if resolved_cover != DEFAULT_COVER_REL:
            book = dict(book)
            book["cover_image"] = resolved_cover

    if session.get("role") == "Member":
        record_member_activity(
            session.get("username", ""),
            "book_view",
            book_id=book["book_id"],
            category=book["category"],
        )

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
         if item["book_id"].upper() == book_id.upper()),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    if qrcode is None:
        flash("QR code generation requires the 'qrcode' package.", "error")
        return redirect(url_for("book_details", book_id=book_id))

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

        email_input = request.form.get("email", "").strip()
        if email_input:
            valid_email, email_msg = validate_email(email_input)
            if not valid_email:
                flash(email_msg, "error")
                return redirect(url_for("manage_members"))
            email_input = email_msg

        member = {
            "member_id": request.form.get("member_id", "").strip(),
            "name": request.form.get("name", "").strip(),
            "email": email_input,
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


@app.route("/members/update-email", methods=["POST"])
@login_required
def update_member_email_route():

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to update member emails.", "error")
        return redirect(url_for("manage_members"))

    member_id = request.form.get("member_id", "").strip()
    email = request.form.get("email", "").strip()

    success, message = update_member_email(member_id, email)
    flash(message, "success" if success else "error")

    return redirect(url_for("manage_members"))



# ==========================================================
# VIEW TRANSACTIONS
# ==========================================================

@app.route("/transactions")
@login_required
def view_transactions():

    if session.get("role") not in ("Admin", "Librarian", "Staff"):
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

        book_id = request.form.get("book_id", "").strip()
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        isbn = request.form.get("isbn", "").strip()
        uploaded_file = request.files.get("cover_image")

        manual_cover_path = ""
        cover_source = ""
        if uploaded_file and uploaded_file.filename:
            ok, upload_res = save_uploaded_cover(uploaded_file, book_id)
            if not ok:
                flash(upload_res, "error")
                return render_template("add_book.html")
            manual_cover_path = upload_res
            cover_source = "manual"

        book = {
            "book_id": book_id,
            "title": title,
            "author": author,
            "category": request.form.get("category", "").strip(),
            "isbn": isbn,
            "publisher": request.form.get("publisher", "").strip(),
            "total_copies": request.form.get("total_copies", "").strip(),
            "shelf_location": request.form.get("shelf_location", "").strip(),
            "language": request.form.get("language", "English").strip(),
            "cover_image": manual_cover_path,
            "cover_source": cover_source,
        }

        if add_book_to_db(book):
            if not manual_cover_path:
                try:
                    fetched_path, fetched_src = fetch_and_cache_book_cover(
                        book_id, title, author, isbn
                    )
                    if fetched_path:
                        update_book_cover_in_db(book_id, fetched_path, fetched_src)
                except Exception:
                    pass
            flash("Book added successfully!", "success")
            return redirect(url_for("books"))

        if manual_cover_path:
            delete_local_cover_file(manual_cover_path)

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
        (item for item in books if item["book_id"].upper() == book_id.upper()),
        None
    )

    if book is None:
        flash("Book not found.", "error")
        return redirect(url_for("books"))

    if request.method == "POST":

        uploaded_file = request.files.get("cover_image")
        remove_cover = request.form.get("remove_cover") == "true"
        auto_fetch = request.form.get("auto_fetch_cover") == "true"

        new_cover_path = None
        if not remove_cover and uploaded_file and uploaded_file.filename:
            ok, upload_res = save_uploaded_cover(
                uploaded_file,
                book["book_id"],
                previous_cover=None,
            )
            if not ok:
                flash(upload_res, "error")
                return render_template("edit_book.html", book=book)
            new_cover_path = upload_res

        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        isbn = request.form.get("isbn", "").strip()

        success = update_book_in_db(
            book["book_id"],
            title,
            author,
            request.form.get("category", "").strip(),
            isbn,
            request.form.get("publisher", "").strip(),
            request.form.get("total_copies", "").strip(),
            request.form.get("shelf_location", "").strip(),
            language=request.form.get("language", "English").strip(),
        )

        if success:
            old_cover = book["cover_image"]
            if remove_cover:
                _, old_cov = remove_book_cover_in_db(book["book_id"])
                delete_local_cover_file(old_cov)
            elif new_cover_path:
                update_book_cover_in_db(book["book_id"], new_cover_path, "manual")
                if old_cover and old_cover != new_cover_path:
                    delete_local_cover_file(old_cover)
            elif auto_fetch:
                try:
                    fetched_path, fetched_src = fetch_and_cache_book_cover(
                        book["book_id"], title, author, isbn
                    )
                    if fetched_path:
                        update_book_cover_in_db(book["book_id"], fetched_path, fetched_src)
                        if old_cover and old_cover != fetched_path:
                            delete_local_cover_file(old_cover)
                except Exception:
                    pass

            flash("Book updated successfully!", "success")
            return redirect(url_for("books"))

        if new_cover_path:
            delete_local_cover_file(new_cover_path)

        flash("Unable to update book. Please check the details.", "error")

    return render_template(
        "edit_book.html",
        book=book
    )


@app.route("/books/backfill-covers", methods=["POST"])
@login_required
def backfill_book_covers_route():

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to fetch book covers.", "error")
        return redirect(url_for("books"))

    summary = backfill_missing_covers()
    flash(
        f"Cover sync complete: {summary['matched']} matched, "
        f"{summary['missing']} not found, {summary['failed']} failed, "
        f"{summary['skipped']} skipped.",
        "success" if summary["failed"] == 0 else "error",
    )
    return redirect(url_for("books"))


# ==========================================================
# DELETE BOOK
# ==========================================================

@app.route("/delete-book/<book_id>", methods=["POST"])
@login_required
def delete_book(book_id):

    if session.get("role") not in ("Admin", "Librarian"):
        flash("You are not authorized to delete books.", "error")
        return redirect(url_for("books"))

    existing_book = next(
        (item for item in get_all_books() if item["book_id"].upper() == book_id.upper()),
        None,
    )
    if delete_book_from_db(book_id):
        if existing_book and existing_book["cover_image"]:
            delete_local_cover_file(existing_book["cover_image"])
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


@app.route("/recommendations/dismiss", methods=["POST"])
@login_required
def dismiss_recommendation():

    if session.get("role") != "Member":
        flash("Only members can customize recommendations.", "error")
        return redirect(url_for("dashboard"))

    book_id = request.form.get("book_id", "").strip()
    if record_recommendation_dismissal(session.get("username", ""), book_id):
        flash("Recommendation preference updated.", "success")
    else:
        flash("Could not update recommendation preference.", "error")

    return redirect(url_for("member_portal"))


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

    return render_template(
        "create_member_account.html",
        username=session.get("username")
    )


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
# EMAIL NOTIFICATIONS DASHBOARD
# ==========================================================

@app.route("/email-notifications", methods=["GET", "POST"])
@login_required
def email_notifications_dashboard():

    role = session.get("role")
    if role not in ("Admin", "Librarian"):
        flash("You are not authorized to access Email Notifications.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        action = request.form.get("action", "").strip()

        if action == "update_settings":
            settings = {
                "email_notifications_enabled": (
                    "true" if request.form.get("email_notifications_enabled") == "true" else "false"
                ),
                "due_reminder_days_before": request.form.get("due_reminder_days_before", "2").strip(),
                "send_due_today_reminder": (
                    "true" if request.form.get("send_due_today_reminder") == "true" else "false"
                ),
                "overdue_reminder_frequency_days": request.form.get(
                    "overdue_reminder_frequency_days", "1"
                ).strip(),
                "fine_reminder_frequency_days": request.form.get(
                    "fine_reminder_frequency_days", "3"
                ).strip(),
                "reservation_expiry_days": request.form.get(
                    "reservation_expiry_days", "3"
                ).strip(),
                "daily_reminder_hour": request.form.get("daily_reminder_hour", "09").strip(),
                "daily_reminder_minute": request.form.get("daily_reminder_minute", "00").strip(),
            }
            success, message = update_email_settings(settings)
            if success:
                reschedule_notification_job()
            flash(message, "success" if success else "error")

        elif action == "send_test":
            test_recipient = request.form.get("test_email", "").strip()
            success, message = send_test_email(test_recipient)
            flash(message, "success" if success else "error")

        elif action == "run_now":
            summary = run_daily_notifications(force=True)
            flash(
                f"Reminder run completed: {summary['sent']} sent, "
                f"{summary['failed']} failed, "
                f"{summary['skipped_duplicates']} skipped.",
                "success" if summary["failed"] == 0 else "error",
            )

        else:
            flash("Invalid email notification action.", "error")

        return redirect(url_for("email_notifications_dashboard"))

    search = request.args.get("search", "").strip()
    notification_type = request.args.get("notification_type", "").strip()
    status_filter = request.args.get("status", "").strip()
    date_filter = request.args.get("date_filter", "").strip()

    return render_template(
        "email_notifications.html",
        username=session.get("username"),
        role=role,
        metrics=get_email_dashboard_metrics(),
        email_settings=get_email_settings(),
        smtp_status=get_smtp_status(),
        scheduler_status=get_scheduler_status(),
        logs=get_email_logs(
            search=search,
            notification_type=notification_type,
            status=status_filter,
            date_filter=date_filter,
        ),
        filters={
            "search": search,
            "notification_type": notification_type,
            "status": status_filter,
            "date_filter": date_filter,
        },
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

@app.route("/reserve-book", methods=["POST"])
@login_required
def reserve_book_route():

    role = session.get("role")
    book_id = request.form.get("book_id", "").strip()

    if role == "Member":
        member_id = session.get("username", "")
    elif role in ("Admin", "Librarian", "Staff"):
        member_id = request.form.get("member_id", "").strip()
    else:
        flash("You are not authorized to reserve books.", "error")
        return redirect(url_for("dashboard"))

    success, message = reserve_book(book_id, member_id)
    flash(message, "success" if success else "error")

    if role == "Member":
        return redirect(url_for("books"))
    return redirect(url_for("management", page="reservations"))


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
            "transactions": get_transactions_with_pending_fines()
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
            "low_stock": get_low_stock_books(),
            "monthly_borrowing": get_monthly_borrowing_summary()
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
    return generate_csrf_token()


def validate_ebook_csrf():

    submitted_token = request.form.get("csrf_token", "")
    stored_token = session.get("_csrf_token", "")

    return bool(
        submitted_token
        and stored_token
        and hmac.compare_digest(submitted_token, stored_token)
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
    download_filter = request.args.get("download", "").strip()
    if download_filter not in ("", "allowed", "restricted"):
        download_filter = ""
    featured_only = request.args.get("featured", "").strip() == "1"
    sort_by = request.args.get("sort", "featured").strip()
    if sort_by not in ("featured", "newest", "title", "most_read"):
        sort_by = "featured"

    categories = get_approved_ebook_categories()

    ebooks = get_approved_ebooks(
        search=search,
        category=category,
        download_filter=download_filter,
        featured_only=featured_only,
        sort_by=sort_by,
        user_id=session.get("username"),
    )

    return render_template(
        "ebook_library.html",
        ebooks=ebooks,
        categories=categories,
        search=search,
        selected_category=category,
        download_filter=download_filter,
        featured_only=featured_only,
        sort_by=sort_by,
        role=session.get("role"),
        username=session.get("username"),
    )


# ==========================================================
# E-BOOK UPLOAD
# ==========================================================

@app.route("/ebooks/upload", methods=["GET", "POST"])
@ebook_role_required("Admin", "Librarian")
def upload_ebook():

    form_data = {}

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
        form_data = dict(metadata)

        uploaded_file = request.files.get("ebook_file")
        uploaded_cover = request.files.get("cover_image")
        auto_fetch_cover = request.form.get("auto_fetch_cover") == "1"

        success, message, ebook_id = upload_digital_book(
            uploaded_file,
            metadata,
            session.get("username"),
            session.get("role"),
            cover_file=uploaded_cover,
            auto_fetch_cover=auto_fetch_cover,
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
        username=session.get("username"),
        form_data=form_data,
    )


# ==========================================================
# ADMIN: E-BOOK SUBMISSION MANAGEMENT
# ==========================================================

from modules.ebook_management import (
    get_ebook_admin_summary,
    get_ebook_for_admin_edit,
    get_ebook_submission_categories,
    update_ebook_featured_status,
    update_ebook_metadata,
    update_ebook_publish_status,
)


def _ebook_manage_redirect_kwargs(form_data):
    """Build safe whitelisted filter query parameters when redirecting to manage_ebooks."""
    kwargs = {}
    search = form_data.get("filter_search", "").strip()
    approval_status = form_data.get("filter_approval_status", "").strip()
    publish_status = form_data.get("filter_publish_status", "").strip()
    category = form_data.get("filter_category", "").strip()
    featured = form_data.get("filter_featured", "").strip()

    if search:
        kwargs["search"] = search
    if approval_status in ("Pending", "Approved", "Rejected"):
        kwargs["approval_status"] = approval_status
    if publish_status in ("published", "unpublished"):
        kwargs["publish_status"] = publish_status
    if category:
        kwargs["category"] = category
    if featured in ("featured", "standard"):
        kwargs["featured"] = featured
    return kwargs


@app.route("/ebooks/manage", methods=["GET", "POST"])
@ebook_role_required("Admin")
def manage_ebooks():

    if request.method == "POST":

        if not validate_ebook_csrf():
            flash("Security validation failed. Please try again.", "error")
            return redirect(url_for("manage_ebooks", **_ebook_manage_redirect_kwargs(request.form)))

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

        return redirect(url_for("manage_ebooks", **_ebook_manage_redirect_kwargs(request.form)))

    search = request.args.get("search", "").strip()
    approval_status = request.args.get("approval_status", "").strip()
    publish_status = request.args.get("publish_status", "").strip()
    category = request.args.get("category", "").strip()
    featured_filter = request.args.get("featured", "").strip()

    if approval_status not in ("Pending", "Approved", "Rejected"):
        approval_status = ""
    if publish_status not in ("published", "unpublished"):
        publish_status = ""
    if featured_filter not in ("featured", "standard"):
        featured_filter = ""

    submissions = get_ebook_submissions(
        search=search,
        approval_status=approval_status,
        publish_status=publish_status,
        category=category,
        featured_filter=featured_filter,
    )
    summary = get_ebook_admin_summary()
    categories = get_ebook_submission_categories()

    return render_template(
        "ebook_manage.html",
        submissions=submissions,
        summary=summary,
        categories=categories,
        search=search,
        approval_status=approval_status,
        publish_status=publish_status,
        selected_category=category,
        featured_filter=featured_filter,
        csrf_token=get_ebook_csrf_token(),
        username=session.get("username")
    )


@app.route("/ebooks/edit/<ebook_id>", methods=["GET", "POST"])
@ebook_role_required("Admin")
def edit_ebook(ebook_id):

    ebook = get_ebook_for_admin_edit(ebook_id)

    if request.method == "POST":
        if not validate_ebook_csrf():
            flash("Security validation failed. Please try again.", "error")
            if ebook is None:
                return redirect(url_for("manage_ebooks"))
            return redirect(url_for("edit_ebook", ebook_id=ebook["ebook_id"]))

        if ebook is None:
            flash("Digital book not found.", "error")
            return redirect(url_for("manage_ebooks"))

        metadata = {
            "title": request.form.get("title", ""),
            "author": request.form.get("author", ""),
            "category": request.form.get("category", ""),
            "genre": request.form.get("genre", ""),
            "description": request.form.get("description", ""),
            "publisher": request.form.get("publisher", ""),
            "publication_year": request.form.get("publication_year", ""),
            "language": request.form.get("language", ""),
            "isbn": request.form.get("isbn", ""),
        }
        cover_file = request.files.get("cover_image")
        remove_cover = request.form.get("remove_cover") == "1"

        success, message = update_ebook_metadata(
            ebook["ebook_id"],
            metadata,
            session.get("role"),
            cover_file=cover_file,
            remove_cover=remove_cover,
        )

        if success:
            flash(message, "success")
            return redirect(url_for("manage_ebooks"))

        flash(message, "error")
        return render_template(
            "ebook_edit.html",
            ebook=ebook,
            form_data=metadata,
            csrf_token=get_ebook_csrf_token(),
            username=session.get("username"),
        )

    if ebook is None:
        flash("Digital book not found.", "error")
        return redirect(url_for("manage_ebooks"))

    return render_template(
        "ebook_edit.html",
        ebook=ebook,
        form_data=ebook,
        csrf_token=get_ebook_csrf_token(),
        username=session.get("username"),
    )


@app.route("/ebooks/manage-publish", methods=["POST"])
@ebook_role_required("Admin")
def manage_ebook_publish():

    redirect_kwargs = _ebook_manage_redirect_kwargs(request.form)

    if not validate_ebook_csrf():
        flash("Security validation failed. Please try again.", "error")
        return redirect(url_for("manage_ebooks", **redirect_kwargs))

    ebook_id = request.form.get("ebook_id", "").strip()
    published = request.form.get("is_published") == "1"

    success, message = update_ebook_publish_status(
        ebook_id,
        published,
        session.get("role"),
    )

    flash(message, "success" if success else "error")
    return redirect(url_for("manage_ebooks", **redirect_kwargs))


@app.route("/ebooks/manage-featured", methods=["POST"])
@ebook_role_required("Admin")
def manage_ebook_featured():

    redirect_kwargs = _ebook_manage_redirect_kwargs(request.form)

    if not validate_ebook_csrf():
        flash("Security validation failed. Please try again.", "error")
        return redirect(url_for("manage_ebooks", **redirect_kwargs))

    ebook_id = request.form.get("ebook_id", "").strip()
    featured = request.form.get("is_featured") == "1"

    success, message = update_ebook_featured_status(
        ebook_id,
        featured,
        session.get("role"),
    )

    flash(message, "success" if success else "error")
    return redirect(url_for("manage_ebooks", **redirect_kwargs))


# ==========================================================
# E-BOOK: MODERN PYMUPDF SERVER-RENDERED READER
# ==========================================================

@app.route("/ebooks/read/<ebook_id>")
@login_required
def read_ebook(ebook_id):

    book, _file_path, total_pages = get_approved_ebook_for_reader(ebook_id)

    if book is None:
        abort(404, description="This E-Book is unavailable or has not been published.")

    username = session.get("username")
    role = session.get("role")

    progress = record_ebook_open(
        ebook_id,
        username,
        role,
        total_pages=total_pages,
    ) or {
        "ebook_id": book["ebook_id"],
        "current_page": 1,
        "total_pages": total_pages,
        "completion_percentage": round((1 / max(total_pages, 1)) * 100.0, 2),
    }

    requested_page = request.args.get("page", "").strip()
    if requested_page.isdigit():
        target_page = min(max(int(requested_page), 1), max(int(total_pages), 1))
        progress = dict(progress)
        progress["current_page"] = target_page

    bookmarks = get_ebook_bookmarks(ebook_id, username)

    return render_template(
        "ebook_reader.html",
        book=book,
        progress=progress,
        bookmarks=bookmarks,
        csrf_token=get_ebook_csrf_token(),
        username=username,
        role=role,
    )


@app.route("/ebooks/reader/<ebook_id>/page/<page_number>")
@login_required
def render_ebook_page(ebook_id, page_number):

    scale = request.args.get("scale", "").strip()
    ok, result, download_allowed, _page = render_ebook_page_image(
        ebook_id,
        page_number,
        dpi_scale=scale or None,
    )

    if not ok:
        abort(404, description="Requested page image is unavailable.")

    response = Response(result, mimetype="image/png")
    response.headers["X-Content-Type-Options"] = "nosniff"
    if not download_allowed:
        response.headers["Cache-Control"] = "private, no-store, max-age=0"
    else:
        response.headers["Cache-Control"] = "private, max-age=120"
    return response


@app.route("/ebooks/reader/<ebook_id>/search")
@login_required
def search_ebook(ebook_id):

    query = request.args.get("q", "")
    ok, payload, err_msg, status = search_ebook_text(ebook_id, query)

    if not ok:
        return jsonify({"ok": False, "error": err_msg}), status

    return jsonify({"ok": True, **payload}), 200


@app.route("/ebooks/read/<ebook_id>/progress", methods=["POST"])
@login_required
def update_ebook_progress_route(ebook_id):

    if not validate_ebook_csrf():
        return jsonify({"ok": False, "error": "Security validation failed."}), 400

    ok, msg, payload, status = update_ebook_progress(
        ebook_id,
        session.get("username"),
        session.get("role"),
        request.form.get("current_page", ""),
    )

    return jsonify({"ok": ok, "message": msg, "progress": payload}), status


@app.route("/ebooks/reader/<ebook_id>/bookmarks", methods=["GET", "POST"])
@login_required
def ebook_bookmarks_route(ebook_id):

    username = session.get("username")

    if request.method == "GET":
        book, _path, _pages = get_approved_ebook_for_reader(ebook_id)
        if book is None:
            return jsonify({"ok": False, "error": "Book not found."}), 404
        return jsonify({
            "ok": True,
            "bookmarks": get_ebook_bookmarks(ebook_id, username),
        }), 200

    if not validate_ebook_csrf():
        return jsonify({"ok": False, "error": "Security validation failed."}), 400

    ok, msg, payload, status = add_ebook_bookmark(
        ebook_id,
        username,
        request.form.get("page_number", ""),
        request.form.get("label", ""),
        request.form.get("note", ""),
    )
    return jsonify({"ok": ok, "message": msg, "bookmark": payload}), status


@app.route("/ebooks/reader/<ebook_id>/bookmarks/<bookmark_id>/delete", methods=["POST"])
@login_required
def delete_ebook_bookmark_route(ebook_id, bookmark_id):

    if not validate_ebook_csrf():
        if request.form.get("next_view", "").strip() == "bookshelf":
            flash("Security validation failed. Please try again.", "error")
            return redirect(url_for("ebook_bookshelf"))
        return jsonify({"ok": False, "error": "Security validation failed."}), 400

    ok, msg, status = delete_ebook_bookmark(
        bookmark_id,
        ebook_id,
        session.get("username"),
    )
    if request.form.get("next_view", "").strip() == "bookshelf":
        flash(msg, "success" if ok else "error")
        return redirect(url_for("ebook_bookshelf"))

    return jsonify({"ok": ok, "message": msg}), status


# ==========================================================
# E-BOOK: PERMISSION-BASED DOWNLOAD & LOGGING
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

    log_ebook_download(
        book["ebook_id"],
        session.get("username"),
        session.get("role"),
    )

    response = send_file(
        file_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=book["original_filename"] or "ebook.pdf"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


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


# ==========================================================
# E-BOOK: PERSONAL BOOKSHELF & READING DASHBOARD
# ==========================================================

@app.route("/ebooks/bookshelf")
@login_required
def ebook_bookshelf():

    canonical_user = session.get("username")

    return render_template(
        "ebook_bookshelf.html",
        stats=get_user_ebook_statistics(canonical_user),
        in_progress=get_user_ebooks_in_progress(canonical_user),
        saved_books=get_user_ebook_bookshelf(canonical_user),
        reading_history=get_user_ebook_reading_history(canonical_user),
        bookmarks=get_user_ebook_bookmarks(canonical_user),
        completed_books=get_user_completed_ebooks(canonical_user),
        csrf_token=get_ebook_csrf_token(),
        username=canonical_user,
        role=session.get("role"),
    )


# ==========================================================
# E-BOOK DETAILS & PERSONAL BOOKSHELF TOGGLE
# ==========================================================

@app.route("/ebooks/<ebook_id>")
@login_required
def ebook_detail(ebook_id):

    book = get_approved_ebook_detail(
        ebook_id,
        user_id=session.get("username"),
    )

    if book is None:
        abort(404, description="This E-Book is unavailable or has not been published.")

    filter_params = {
        "search": request.args.get("search", "").strip(),
        "category": request.args.get("category", "").strip(),
        "download": request.args.get("download", "").strip(),
        "featured": request.args.get("featured", "").strip(),
        "sort": request.args.get("sort", "").strip(),
    }

    return render_template(
        "ebook_detail.html",
        book=book,
        filter_params=filter_params,
        csrf_token=get_ebook_csrf_token(),
        username=session.get("username"),
        role=session.get("role"),
    )


@app.route("/ebooks/<ebook_id>/shelf", methods=["POST"])
@login_required
def toggle_ebook_shelf(ebook_id):

    if not validate_ebook_csrf():
        flash("Security validation failed. Please try again.", "error")
        return redirect(url_for("ebook_library"))

    success, message, _saved = toggle_ebook_bookshelf(
        ebook_id,
        session.get("username"),
        session.get("role"),
    )

    flash(message, "success" if success else "error")

    filter_kwargs = {}
    for key in ("search", "category", "download", "featured", "sort"):
        val = request.form.get(key, "").strip()
        if val:
            filter_kwargs[key] = val

    next_view = request.form.get("next_view", "detail").strip()
    if next_view == "bookshelf":
        return redirect(url_for("ebook_bookshelf"))
    if next_view == "library" or not success:
        return redirect(url_for("ebook_library", **filter_kwargs))

    return redirect(url_for("ebook_detail", ebook_id=ebook_id, **filter_kwargs))


# ==========================================================
# BOOKLOOP: PRE-OWNED BOOK MARKETPLACE & EXCHANGE MODULE
# ==========================================================

def bookloop_member_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            flash("Please log in as a library member to access BookLoop.", "error")
            return redirect(url_for("login"))
        if session.get("role") != "Member":
            abort(403, description="BookLoop member actions require a Member account.")
        return function(*args, **kwargs)
    return wrapper


def bookloop_admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if "username" not in session:
            flash("Please log in as Admin to access BookLoop moderation.", "error")
            return redirect(url_for("login"))
        if session.get("role") != "Admin":
            abort(403, description="BookLoop moderation is restricted to Administrators.")
        return function(*args, **kwargs)
    return wrapper


@app.route("/bookloop/design-system")
@login_required
def bookloop_design_system():
    sample_list = get_marketplace_listings(limit=1)
    return render_template(
        "bookloop_design_system.html",
        active_tab="",
        sample_listing=sample_list[0] if sample_list else None,
    )


@app.route("/bookloop")
@login_required
def bookloop_marketplace():
    filters = {
        "q": request.args.get("q", "").strip(),
        "category": request.args.get("category", "").strip(),
        "condition": request.args.get("condition", "").strip(),
        "listing_type": request.args.get("listing_type", "").strip(),
        "max_price": request.args.get("max_price", "").strip(),
        "sort": request.args.get("sort", "newest").strip(),
    }
    if filters["sort"] not in ("newest", "price_asc", "price_desc", "condition_best"):
        filters["sort"] = "newest"

    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    per_page = 8

    all_matching = get_marketplace_listings(
        search=filters["q"],
        category=filters["category"],
        condition=filters["condition"],
        listing_type=filters["listing_type"],
        max_price=filters["max_price"],
        sort_by=filters["sort"],
    )
    total_count = len(all_matching)
    visible_limit = page * per_page
    listings = all_matching[:visible_limit]
    has_more = total_count > visible_limit

    recent_listings = get_marketplace_listings(sort_by="newest", limit=4)
    role = session.get("role")
    wishlist_titles = set()
    if role == "Member":
        wishlist_titles = {
            w["wanted_title"].strip().lower()
            for w in get_member_wishlist(session.get("username"))
            if w.get("wanted_title")
        }

    return render_template(
        "bookloop_marketplace.html",
        active_tab="marketplace",
        page_title="BookLoop Marketplace",
        page_subtitle="Discover verified pre-owned books shared by library members for offline purchase or book exchange.",
        form_action=url_for("bookloop_marketplace"),
        allow_type_filter=True,
        listings=listings,
        recent_listings=recent_listings,
        total_count=total_count,
        page=page,
        per_page=per_page,
        has_more=has_more,
        wishlist_titles=wishlist_titles,
        filters=filters,
        categories=BOOKLOOP_CATEGORIES,
        conditions=BOOKLOOP_CONDITIONS,
        listing_types=BOOKLOOP_LISTING_TYPES,
    )


@app.route("/bookloop/exchange", methods=["GET", "POST"])
@bookloop_member_required
def bookloop_exchange():
    member_id = session.get("username")
    if request.method == "POST":
        ok, res = create_bookloop_listing(
            member_id, request.form, request.files.get("cover_image")
        )
        if ok:
            notify_new_smart_matches_for_member(member_id)
            flash(res["message"], "success")
            return redirect(url_for("bookloop_exchange"))
        flash(res, "error")

    filters = {
        "q": request.args.get("q", "").strip(),
        "category": request.args.get("category", "").strip(),
        "condition": request.args.get("condition", "").strip(),
        "listing_type": "Exchange",
        "max_price": "",
        "sort": request.args.get("sort", "newest").strip(),
    }
    my_exchange_listings = get_marketplace_listings(
        only_owner_id=member_id,
        include_statuses=("Active", "Paused", "Reserved"),
        listing_type="Exchange",
    )
    my_active_exchange = [item for item in my_exchange_listings if item["status"] == "Active"]
    target_listings = get_marketplace_listings(
        search=filters["q"],
        category=filters["category"],
        condition=filters["condition"],
        listing_type="Exchange",
        exclude_owner_id=member_id,
        sort_by=filters["sort"] if filters["sort"] in ("newest", "condition_best") else "newest",
    )
    req_overview = get_member_requests_overview(member_id)
    exchange_incoming = [r for r in req_overview["incoming"] if r["request_type"] == "Exchange"]
    exchange_outgoing = [r for r in req_overview["outgoing"] if r["request_type"] == "Exchange"]

    return render_template(
        "bookloop_exchange.html",
        active_tab="exchange",
        my_listings=my_exchange_listings,
        my_active_listings=my_active_exchange,
        target_listings=target_listings,
        exchange_incoming=exchange_incoming,
        exchange_outgoing=exchange_outgoing,
        filters=filters,
        categories=BOOKLOOP_CATEGORIES,
        conditions=BOOKLOOP_CONDITIONS,
    )


@app.route("/bookloop/sell", methods=["GET", "POST"])
@bookloop_member_required
def bookloop_sell():
    member_id = session.get("username")
    if request.method == "POST":
        submit_action = request.form.get("submit_action", "publish").strip().lower()
        initial_status = "Paused" if submit_action == "draft" else "Active"
        ok, res = create_bookloop_listing(
            member_id,
            request.form,
            request.files.get("cover_image"),
            initial_status=initial_status,
        )
        if ok:
            if initial_status == "Active" and request.form.get("listing_type") in ("Exchange", "Both"):
                notify_new_smart_matches_for_member(member_id)
            flash(res["message"], "success")
            return redirect(url_for("bookloop_my_listings"))
        flash(res, "error")

    return render_template(
        "bookloop_form.html",
        active_tab="sell",
        form_title="Sell a Pre-Owned Book",
        form_subtitle="Create a verified BookLoop listing for offline sale or both sale & exchange.",
        form_action=url_for("bookloop_sell"),
        submit_label="Publish Listing",
        default_listing_type="Sale",
        listing=None,
        categories=BOOKLOOP_CATEGORIES,
        conditions=BOOKLOOP_CONDITIONS,
        listing_types=BOOKLOOP_LISTING_TYPES,
    )


@app.route("/bookloop/listing/<listing_id>", methods=["GET", "POST"])
@login_required
def bookloop_listing_detail(listing_id):
    role = session.get("role")
    member_id = session.get("username") if role == "Member" else None
    if request.method == "POST":
        if role != "Member":
            abort(403, description="BookLoop member actions require a Member account.")
        req_type = request.form.get("request_type", "").strip()
        offered_id = request.form.get("offered_listing_id", "").strip() or None
        message = request.form.get("message", "")
        ok, res = create_bookloop_request(
            listing_id,
            member_id,
            req_type,
            offered_listing_id=offered_id,
            message=message,
        )
        if ok:
            notify_new_request(res)
            flash(res["message"], "success")
            tab = "exchange" if req_type == "Exchange" else "purchase"
            return redirect(url_for("bookloop_requests", tab=tab))
        flash(res, "error")
        return redirect(url_for("bookloop_listing_detail", listing_id=listing_id))

    listing = get_listing_detail(listing_id)
    if listing is None:
        flash("BookLoop listing not found.", "error")
        return redirect(url_for("bookloop_marketplace"))

    my_exchange_listings = (
        get_marketplace_listings(
            only_owner_id=member_id,
            include_statuses=("Active",),
            listing_type="Exchange",
        )
        if member_id
        else []
    )
    related_listings = get_related_listings(
        listing["listing_id"],
        listing["category"],
        listing["author"],
        limit=4,
    )
    return render_template(
        "bookloop_detail.html",
        active_tab="marketplace",
        listing=listing,
        current_member_id=member_id,
        my_exchange_listings=my_exchange_listings,
        related_listings=related_listings,
        report_reasons=BOOKLOOP_REPORT_REASONS,
    )


@app.route("/bookloop/listing/<listing_id>/edit", methods=["GET", "POST"])
@bookloop_member_required
def bookloop_edit_listing(listing_id):
    member_id = session.get("username")
    listing = get_listing_detail(listing_id)
    if listing is None:
        flash("Listing not found.", "error")
        return redirect(url_for("bookloop_my_listings"))
    if listing["owner_member_id"] != member_id:
        abort(403, description="You do not own this listing.")

    if request.method == "POST":
        submit_action = request.form.get("submit_action", "publish").strip().lower()
        target_status = "Paused" if submit_action == "draft" else (
            "Active" if submit_action == "publish" else None
        )
        ok, message = update_bookloop_listing(
            listing_id,
            member_id,
            request.form,
            cover_file=request.files.get("cover_image"),
            remove_cover=request.form.get("remove_cover") == "1",
            new_status=target_status,
        )
        flash(message, "success" if ok else "error")
        if ok:
            if request.form.get("listing_type") in ("Exchange", "Both"):
                notify_new_smart_matches_for_member(member_id)
            return redirect(url_for("bookloop_my_listings"))

    return render_template(
        "bookloop_form.html",
        active_tab="my_listings",
        form_title=f"Edit Listing: {listing['title']}",
        form_subtitle="Update price, condition, cover image, or handover notes.",
        form_action=url_for("bookloop_edit_listing", listing_id=listing_id),
        submit_label="Save Changes",
        default_listing_type=listing["listing_type"],
        listing=listing,
        categories=BOOKLOOP_CATEGORIES,
        conditions=BOOKLOOP_CONDITIONS,
        listing_types=BOOKLOOP_LISTING_TYPES,
    )


@app.route("/bookloop/listing/<listing_id>/status", methods=["POST"])
@bookloop_member_required
def bookloop_listing_status(listing_id):
    member_id = session.get("username")
    action = request.form.get("action", "").strip()
    listing = get_listing_detail(listing_id)
    if listing is not None and listing["owner_member_id"] != member_id:
        abort(403, description="You do not own this listing.")

    ok, res = change_listing_status(listing_id, member_id, action)
    if ok:
        if action == "Withdrawn":
            notify_listing_withdrawn(res)
        flash(res["message"], "success")
    else:
        flash(res, "error")
    return redirect(url_for("bookloop_my_listings"))


@app.route("/bookloop/listing/<listing_id>/report", methods=["POST"])
@bookloop_member_required
def bookloop_report_listing(listing_id):
    member_id = session.get("username")
    reason = request.form.get("reason", "").strip()
    details = request.form.get("details", "")
    ok, msg = submit_listing_report(listing_id, member_id, reason, details)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("bookloop_listing_detail", listing_id=listing_id))


@app.route("/bookloop/my-listings")
@bookloop_member_required
def bookloop_my_listings():
    member_id = session.get("username")
    status_filter = request.args.get("status", "All").strip()
    search_q = request.args.get("q", "").strip()
    all_listings = get_marketplace_listings(
        only_owner_id=member_id,
        include_statuses=("Active", "Paused", "Reserved", "Completed", "Withdrawn", "Suspended"),
    )
    status_counts = {
        "All": len(all_listings),
        "Active": sum(1 for x in all_listings if x["status"] == "Active"),
        "Reserved": sum(1 for x in all_listings if x["status"] == "Reserved"),
        "Completed": sum(1 for x in all_listings if x["status"] == "Completed"),
        "Other": sum(1 for x in all_listings if x["status"] in ("Paused", "Withdrawn", "Suspended")),
    }
    if status_filter == "Active":
        listings = [x for x in all_listings if x["status"] == "Active"]
    elif status_filter == "Reserved":
        listings = [x for x in all_listings if x["status"] == "Reserved"]
    elif status_filter == "Completed":
        listings = [x for x in all_listings if x["status"] == "Completed"]
    elif status_filter == "Other":
        listings = [x for x in all_listings if x["status"] in ("Paused", "Withdrawn", "Suspended")]
    else:
        status_filter = "All"
        listings = all_listings

    if search_q:
        ql = search_q.lower()
        listings = [
            x for x in listings
            if ql in x["title"].lower() or ql in x["author"].lower() or ql in x["listing_id"].lower()
        ]

    engagement = {
        "total_requests": sum(int(x.get("total_requests_count") or 0) for x in all_listings),
        "pending_requests": sum(int(x.get("pending_requests_count") or 0) for x in all_listings),
        "with_pending": sum(1 for x in all_listings if int(x.get("pending_requests_count") or 0) > 0),
    }
    return render_template(
        "bookloop_my_listings.html",
        active_tab="my_listings",
        listings=listings,
        status_filter=status_filter,
        search_q=search_q,
        status_counts=status_counts,
        engagement=engagement,
    )


@app.route("/bookloop/requests")
@bookloop_member_required
def bookloop_requests():
    member_id = session.get("username")
    tab = request.args.get("tab", "purchase").strip().lower()
    if tab not in ("purchase", "exchange"):
        tab = "purchase"
    status_filter = request.args.get("status", "All").strip()
    search_q = request.args.get("q", "").strip()
    target_type = "Exchange" if tab == "exchange" else "Purchase"

    overview = get_member_requests_overview(member_id)
    incoming_all = [r for r in overview["incoming"] if r["request_type"] == target_type]
    outgoing_all = [r for r in overview["outgoing"] if r["request_type"] == target_type]

    def _matches_req(req_row):
        if status_filter == "Cancelled":
            st_ok = req_row["status"] in ("Cancelled", "Withdrawn")
        elif status_filter != "All":
            st_ok = req_row["status"] == status_filter
        else:
            st_ok = True
        if not st_ok:
            return False
        if not search_q:
            return True
        ql = search_q.lower()
        return (
            ql in (req_row.get("listing_title") or "").lower()
            or ql in (req_row.get("offered_title") or "").lower()
            or ql in (req_row.get("requester_name") or "").lower()
            or ql in (req_row.get("owner_name") or "").lower()
            or ql in (req_row.get("request_id") or "").lower()
        )

    incoming = [r for r in incoming_all if _matches_req(r)]
    outgoing = [r for r in outgoing_all if _matches_req(r)]
    combined = incoming_all + outgoing_all
    status_counts = {
        "All": len(combined),
        "Pending": sum(1 for r in combined if r["status"] == "Pending"),
        "Accepted": sum(1 for r in combined if r["status"] == "Accepted"),
        "Rejected": sum(1 for r in combined if r["status"] == "Rejected"),
        "Cancelled": sum(1 for r in combined if r["status"] in ("Cancelled", "Withdrawn")),
    }

    return render_template(
        "bookloop_requests.html",
        active_tab="exchange_requests" if tab == "exchange" else "purchase_requests",
        request_tab=tab,
        status_filter=status_filter,
        search_q=search_q,
        status_counts=status_counts,
        incoming=incoming,
        outgoing=outgoing,
    )


@app.route("/bookloop/request/<request_id>/respond", methods=["POST"])
@bookloop_member_required
def bookloop_respond_request(request_id):
    member_id = session.get("username")
    decision = request.form.get("decision", "").strip()
    tab = request.form.get("tab", "purchase").strip()
    ok, res = respond_to_bookloop_request(request_id, member_id, decision)
    if ok:
        if decision in ("Accept", "Reject"):
            notify_request_decision(res)
        flash(res["message"], "success")
    else:
        flash(res, "error")
    return redirect(url_for("bookloop_requests", tab=tab if tab in ("purchase", "exchange") else "purchase"))


@app.route("/bookloop/transactions")
@bookloop_member_required
def bookloop_transactions():
    member_id = session.get("username")
    status_filter = request.args.get("status", "All").strip()
    search_q = request.args.get("q", "").strip()
    all_tx = get_member_transactions(member_id)
    if status_filter == "Active":
        transactions = [t for t in all_tx if t["status"] in ("Accepted", "Awaiting Buyer Confirmation", "Awaiting Seller Confirmation")]
    elif status_filter in ("Completed", "Cancelled"):
        transactions = [t for t in all_tx if t["status"] == status_filter]
    else:
        status_filter = "All"
        transactions = all_tx
    if search_q:
        ql = search_q.lower()
        transactions = [
            t for t in transactions
            if ql in (t.get("listing_title") or "").lower()
            or ql in (t.get("transaction_id") or "").lower()
            or ql in (t.get("seller_name") or "").lower()
            or ql in (t.get("buyer_name") or "").lower()
        ]
    return render_template(
        "bookloop_transactions.html",
        active_tab="transactions",
        transactions=transactions,
        all_count=len(all_tx),
        status_filter=status_filter,
        search_q=search_q,
    )


@app.route("/bookloop/transactions/<transaction_id>")
@bookloop_member_required
def bookloop_transaction_detail(transaction_id):
    member_id = session.get("username")
    tx = get_transaction_detail(transaction_id, member_id)
    if tx is None:
        flash("Transaction not found or access denied.", "error")
        return redirect(url_for("bookloop_transactions"))
    return render_template(
        "bookloop_transaction_detail.html",
        active_tab="transactions",
        tx=tx,
    )


@app.route("/bookloop/transactions/<transaction_id>/confirm", methods=["POST"])
@bookloop_member_required
def bookloop_confirm_transaction(transaction_id):
    member_id = session.get("username")
    notes = request.form.get("notes", "")
    ok, res = confirm_bookloop_handover(transaction_id, member_id, notes)
    if ok:
        notify_handover_progress(res)
        flash(res["message"], "success")
    else:
        flash(res, "error")
    return redirect(url_for("bookloop_transactions"))


@app.route("/bookloop/transactions/<transaction_id>/cancel", methods=["POST"])
@bookloop_member_required
def bookloop_cancel_transaction(transaction_id):
    member_id = session.get("username")
    reason = request.form.get("reason", "")
    ok, msg = cancel_bookloop_transaction(transaction_id, member_id, reason)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("bookloop_transactions"))


@app.route("/bookloop/transactions/<transaction_id>/review", methods=["POST"])
@bookloop_member_required
def bookloop_review_transaction(transaction_id):
    member_id = session.get("username")
    rating = request.form.get("rating", "")
    comment = request.form.get("comment", "")
    ok, msg = submit_transaction_review(transaction_id, member_id, rating, comment)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("bookloop_transactions"))


@app.route("/bookloop/matches")
@bookloop_member_required
def bookloop_matches():
    member_id = session.get("username")
    matches = get_smart_exchange_matches(member_id)
    smart_recs = get_smart_marketplace_recommendations(member_id)
    wishlist = get_member_wishlist(member_id)
    return render_template(
        "bookloop_matches.html",
        active_tab="matches",
        matches=matches,
        recommended_books=smart_recs["recommended_books"],
        purchase_books=smart_recs["purchase_books"],
        wishlist=wishlist,
        categories=BOOKLOOP_CATEGORIES,
        conditions=BOOKLOOP_CONDITIONS,
    )


@app.route("/bookloop/wishlist/add", methods=["POST"])
@bookloop_member_required
def bookloop_add_wishlist():
    member_id = session.get("username")
    ok, res = add_wishlist_item(member_id, request.form)
    if ok:
        notify_new_smart_matches_for_member(member_id)
        flash(res["message"], "success")
    else:
        flash(res, "error")
    next_url = request.form.get("next", "").strip()
    if next_url.startswith("/bookloop"):
        return redirect(next_url)
    return redirect(url_for("bookloop_matches"))


@app.route("/bookloop/wishlist/<wishlist_id>/remove", methods=["POST"])
@bookloop_member_required
def bookloop_remove_wishlist(wishlist_id):
    member_id = session.get("username")
    ok, msg = remove_wishlist_item(wishlist_id, member_id)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("bookloop_matches"))


@app.route("/bookloop/impact")
@login_required
def bookloop_impact():
    impact = get_bookloop_impact_metrics()
    return render_template(
        "bookloop_impact.html",
        active_tab="impact",
        impact=impact,
    )


@app.route("/bookloop/trust/<member_id>")
@login_required
def bookloop_trust_profile(member_id):
    profile = get_member_trust_profile(member_id)
    if profile is None:
        flash("Member profile not found.", "error")
        return redirect(url_for("bookloop_marketplace"))
    return render_template(
        "bookloop_trust.html",
        active_tab="marketplace",
        profile=profile,
    )


@app.route("/admin/bookloop")
@bookloop_admin_required
def admin_bookloop():
    overview = get_admin_bookloop_overview()
    return render_template(
        "bookloop_admin.html",
        active_tab="admin",
        overview=overview,
    )


@app.route("/admin/bookloop/listing/<listing_id>/moderate", methods=["POST"])
@bookloop_admin_required
def admin_bookloop_moderate_listing(listing_id):
    action = request.form.get("action", "").strip()
    reason = request.form.get("reason", "")
    ok, msg = admin_moderate_listing(listing_id, session.get("username"), action, reason)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("admin_bookloop"))


@app.route("/admin/bookloop/report/<report_id>/resolve", methods=["POST"])
@bookloop_admin_required
def admin_bookloop_resolve_report(report_id):
    resolution_status = request.form.get("resolution_status", "").strip()
    notes = request.form.get("notes", "")
    suspend_listing = request.form.get("suspend_listing") == "1"
    ok, msg = admin_resolve_report(
        report_id,
        session.get("username"),
        resolution_status,
        notes=notes,
        also_suspend_listing=suspend_listing,
    )
    flash(msg, "success" if ok else "error")
    return redirect(url_for("admin_bookloop"))


@app.route("/admin/bookloop/member/<member_id>/suspend", methods=["POST"])
@bookloop_admin_required
def admin_bookloop_suspend_member(member_id):
    reason = request.form.get("reason", "")
    ok, msg = admin_suspend_all_member_listings(member_id, session.get("username"), reason)
    flash(msg, "success" if ok else "error")
    return redirect(url_for("admin_bookloop"))


# ==========================================================
# SMARTLIB AI CHAT & CONVERSATION MANAGEMENT ROUTES (PHASE 2)
# ==========================================================

@app.route("/api/ai/status", methods=["GET"])
@login_required
def ai_status():
    role = session.get("role", "")
    modes = allowed_modes_for_role(role)
    if not modes:
        return jsonify({"ok": False, "error": "Unsupported account role."}), 403
    return jsonify({
        "ok": True,
        "role": role,
        "allowed_modes": modes,
        "provider": get_ai_provider_status(),
    }), 200


@app.route("/api/ai/suggestions", methods=["GET"])
@login_required
def ai_suggestions():
    role = session.get("role", "")
    mode = request.args.get("mode", "").strip().lower() or None
    ebook_id = request.args.get("ebook_id", "").strip() or None
    if not allowed_modes_for_role(role):
        return jsonify({"ok": False, "error": "Unsupported account role."}), 403
    return jsonify({
        "ok": True,
        "suggestions": get_suggested_questions(role, mode=mode, ebook_id=ebook_id),
    }), 200


@app.route("/api/ai/sessions", methods=["GET"])
@login_required
def ai_sessions_list():
    username = session.get("username", "")
    role = session.get("role", "")
    sessions = list_user_ai_sessions(username, limit=15)
    return jsonify({
        "ok": True,
        "sessions": sessions,
        "allowed_modes": allowed_modes_for_role(role),
        "suggestions": get_suggested_questions(role),
    }), 200


@app.route("/api/ai/sessions/<session_id>", methods=["GET"])
@login_required
def ai_session_detail(session_id):
    username = session.get("username", "")
    sess = get_user_ai_session(session_id, username)
    if sess is None:
        return jsonify({"ok": False, "error": "Conversation not found."}), 404
    messages = get_session_messages(session_id, username, limit=80) or []
    return jsonify({"ok": True, "session": sess, "messages": messages}), 200


@app.route("/api/ai/sessions/<session_id>/clear", methods=["POST"])
@login_required
def ai_session_clear(session_id):
    username = session.get("username", "")
    cleared = clear_user_ai_session(session_id, username)
    if not cleared:
        return jsonify({"ok": False, "error": "Conversation not found."}), 404
    return jsonify({"ok": True, "message": "Conversation cleared."}), 200


@app.route("/api/ai/chat", methods=["POST"])
@login_required
def ai_chat():
    payload = request.get_json(silent=True) if request.is_json else None
    data = payload if isinstance(payload, dict) else request.form

    message = data.get("message", "")
    mode = data.get("mode", "")
    session_id = data.get("session_id", "") or None
    ebook_id = data.get("ebook_id", "") or None
    page_number = data.get("page_number", "") or None

    service = SmartLibAIService()
    ok, msg, res_payload, status = service.handle_chat_turn(
        user_id=session.get("username", ""),
        user_role=session.get("role", ""),
        prompt=message,
        mode=mode,
        session_id=session_id,
        ebook_id=ebook_id,
        page_number=page_number,
        context_builder=build_turn_context,
    )
    if not ok:
        return jsonify({"ok": False, "error": msg}), status

    resolved_mode = res_payload.get("resolved_mode") or res_payload["session"]["assistant_mode"]
    return jsonify({
        "ok": True,
        **res_payload,
        "suggestions": get_suggested_questions(
            session.get("role", ""),
            mode=resolved_mode,
            ebook_id=res_payload["session"].get("ebook_id"),
        ),
    }), 200


@app.route("/api/ai/feedback", methods=["POST"])
@login_required
def ai_feedback_route():
    payload = request.get_json(silent=True) if request.is_json else None
    data = payload if isinstance(payload, dict) else request.form

    ok, msg, status = save_ai_feedback(
        message_id=data.get("message_id"),
        user_id=session.get("username", ""),
        rating=str(data.get("rating", "")).strip(),
    )
    if not ok:
        return jsonify({"ok": False, "error": msg}), status
    return jsonify({"ok": True, "message": msg}), 200


# APPLICATION START
# ==========================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    )
