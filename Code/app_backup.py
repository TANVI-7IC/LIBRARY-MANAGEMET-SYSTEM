
import os
import secrets

from datetime import timedelta
from functools import wraps

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash
)

from modules.authentication_management import login_user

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
    renew_book_in_db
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

    if role not in ("Admin", "Librarian", "Staff", "Member"):
        session.clear()
        flash("Your account role is not supported.", "error")
        return redirect(url_for("login"))

    statistics = dict(get_library_statistics())

    return render_template(
        "dashboard.html",
        username=session.get("username"),
        role=role,
        statistics=statistics
    )


# ==========================================================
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
            "category": request.form.get("category", "").strip(),
            "registration_date": request.form.get("registration_date", "").strip(),
            "validity": request.form.get("validity", "").strip(),
            "expiry_date": request.form.get("expiry_date", "").strip(),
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

    return render_template(
        "issue_book.html",
        books=get_all_books()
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
# LOGOUT
# ==========================================================

@app.route("/logout")
@login_required
def logout():

    session.clear()

    flash("You have been logged out successfully.", "success")

    return redirect(url_for("home"))


# ==========================================================
# APPLICATION START
# ==========================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )
