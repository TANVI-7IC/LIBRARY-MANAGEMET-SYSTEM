
# ==========================================================
#          SMART LIBRARY MANAGEMENT SYSTEM
#          MAIN PROGRAM
# ==========================================================

# MEMBER MANAGEMENT IMPORTS

from modules.member_management import (
    add_member,
    view_members,
    check_membership,
    search_member,
    delete_member
)

# DATABASE MANAGEMENT IMPORTS

from modules.database_management import (
    initialize_database,
    add_book_to_db,
    get_all_books,
    search_book_in_db,
    delete_book_from_db,
    update_book_in_db,
    issue_book_to_db,
    return_book_to_db,
    renew_book_in_db,
    get_all_transactions,
    get_overdue_transactions,
    get_library_statistics,
    get_library_settings,
    get_low_stock_books,
    get_category_statistics,
    get_most_borrowed_books,
    get_member_borrowing_statistics,
    record_fine_payment,
    get_fine_payment_summary,
    get_fine_payment_history

)

# AUTHENTICATION AND SECURITY

from getpass import getpass
from modules.authentication_management import (
    login_user,
    has_permission,
    register_user
)

# RESERVATION MANAGEMENT IMPORTS

from modules.reservation_management import (
    reserve_book,
    view_reservations,
    get_reservation_queue,
    cancel_reservation
)
# ==========================================================
# 1. PROJECT INTRODUCTION
# ==========================================================

print("=" * 55)
print("          SMART LIBRARY MANAGEMENT SYSTEM")
print("=" * 55)

library_name = "Smart Library"

print("Library Name:", library_name)
print("Project Status: Development Started")


# ==========================================================
# 2. DISPLAY ALL BOOKS
# ==========================================================

def display_books():

    print("\n--- ALL LIBRARY BOOKS ---")

    books = get_all_books()

    if not books:
        print("No books available.")
        return

    for book in books:

        print("\n-------------------------")
        print("Book ID:", book["book_id"])
        print("Title:", book["title"])
        print("Author:", book["author"])
        print("Category:", book["category"])
        print("Total Copies:", book["total_copies"])
        print("Available Copies:", book["available_copies"])
        print("Shelf Location:", book["shelf_location"])

        if book["available_copies"] > 0:
            print("Status: Available")
        else:
            print("Status: Currently Unavailable")


# ==========================================================
# 3. SEARCH BOOK
# ==========================================================
 
def search_book():

    print("\n========== ADVANCED BOOK SEARCH ==========")

    keyword = input(
        "Enter Book ID, title, author, ISBN or category: "
    ).strip()

    if not keyword:
        print("Search field cannot be empty!")
        return

    print("\n--- CATEGORY FILTER ---")
    category = input(
        "Enter category (press Enter to skip): "
    ).strip()

    print("\n--- AVAILABILITY FILTER ---")
    print("1. All Books")
    print("2. Available Books Only")
    print("3. Unavailable Books Only")

    choice = input("Enter choice (1-3): ").strip()

    if choice == "1":
        availability = None
    elif choice == "2":
        availability = "available"
    elif choice == "3":
        availability = "unavailable"
    else:
        print("Invalid filter choice!")
        return

    books = search_book_in_db(
        keyword,
        category if category else None,
        availability
    )

    if not books:
        print("\nNo matching books found!")
        return

    print("\n========== SEARCH RESULTS ==========")

    for book in books:

        print("\n-------------------------")
        print("Book ID:", book["book_id"])
        print("Title:", book["title"])
        print("Author:", book["author"])
        print("Category:", book["category"])
        print("ISBN:", book["isbn"])
        print("Available Copies:", book["available_copies"])
        print("Total Copies:", book["total_copies"])

        if book["available_copies"] > 0:
            print("Status: Available")
        else:
            print("Status: Unavailable")


# ==========================================================
# 4. ADD NEW BOOK
# ==========================================================

def add_book():

    print("\n--- ADD NEW BOOK ---")

    book_id = input("Enter Book ID: ").strip()
    title = input("Enter Book Title: ").strip()
    author = input("Enter Author Name: ").strip()
    category = input("Enter Category: ").strip()
    isbn = input("Enter ISBN (optional): ").strip()
    publisher = input("Enter Publisher: ").strip()
    shelf_location = input("Enter Shelf Location: ").strip()

    if not book_id or not title or not author:
        print("Book ID, title and author are required!")
        return

    try:
        total_copies = int(input("Enter Total Copies: "))

        if total_copies < 1:
            print("Total copies must be at least 1!")
            return

    except ValueError:
        print("Please enter a valid number of copies!")
        return

    book = {
        "book_id": book_id,
        "title": title,
        "author": author,
        "category": category,
        "isbn": isbn,
        "publisher": publisher,
        "total_copies": total_copies,
        "shelf_location": shelf_location
    }

    result = add_book_to_db(book)

    if result:
        print("\nBook added and saved permanently!")
    else:
        print("\nBook could not be added.")
        print("Check whether the Book ID or ISBN already exists.")


# ==========================================================
# 5. DELETE BOOK
# ==========================================================

def delete_book():

    print("\n--- DELETE BOOK ---")

    book_id = input("Enter Book ID to delete: ").strip()

    if not book_id:
        print("Book ID cannot be empty!")
        return

    confirm = input(
        f"Are you sure you want to delete {book_id}? (yes/no): "
    ).strip().lower()

    if confirm != "yes":
        print("Deletion cancelled.")
        return

    result = delete_book_from_db(book_id)

    if result:
        print("Book deleted successfully!")
    else:
        print("Book not found or cannot be deleted.")
        print("A book with transaction history cannot be deleted.")


# ==========================================================
# 6. EDIT BOOK
# ==========================================================

def edit_book():

    print("\n--- EDIT BOOK ---")

    book_id = input("Enter Book ID to edit: ").strip()

    if not book_id:
        print("Book ID cannot be empty!")
        return

    books = search_book_in_db(book_id)

    book = next(
        (item for item in books if item["book_id"] == book_id),
        None
    )

    if book is None:
        print("Book not found!")
        return

    print("\n--- CURRENT BOOK DETAILS ---")
    print("Title:", book["title"])
    print("Author:", book["author"])
    print("Category:", book["category"])
    print("Total Copies:", book["total_copies"])

    print("\nPress Enter to keep the existing value.")

    title = input("New Title: ").strip() or book["title"]
    author = input("New Author: ").strip() or book["author"]
    category = input("New Category: ").strip() or book["category"]
    isbn = input("New ISBN: ").strip() or book["isbn"] or ""
    publisher = input("New Publisher: ").strip() or book["publisher"] or ""
    shelf = input("New Shelf Location: ").strip() or book["shelf_location"] or ""

    copies_input = input("New Total Copies: ").strip()

    try:

        total_copies = (
            int(copies_input)
            if copies_input
            else book["total_copies"]
        )

        if total_copies < 1:
            print("Total copies must be at least 1!")
            return

        issued_copies = (
            book["total_copies"] - book["available_copies"]
        )

        if total_copies < issued_copies:
            print("Total copies cannot be less than issued copies!")
            return

    except ValueError:
        print("Invalid number of copies!")
        return

    result = update_book_in_db(
        book_id,
        title,
        author,
        category,
        isbn,
        publisher,
        total_copies,
        shelf
    )

    if result:
        print("Book updated successfully!")
    else:
        print("Book could not be updated.")
        print("Check the ISBN or book details.")


# ==========================================================
# 7. ISSUE BOOK
# ==========================================================
def issue_book():

    print("\n--- ISSUE BOOK ---")

    book_id = input("Enter Book ID: ").strip()
    member_id = input("Enter Member ID: ").strip()
    due_date = input("Enter Due Date (YYYY-MM-DD): ").strip()

    if not book_id or not member_id or not due_date:
        print("All fields are required!")
        return

    result = issue_book_to_db(
        book_id,
        member_id,
        due_date
    )

    print("\n" + result)

# ==========================================================
# 8. RETURN BOOK
# ==========================================================

def return_book():

    print("\n--- RETURN BOOK ---")

    transactions = get_all_transactions()

    active_transactions = [
        transaction
        for transaction in transactions
        if transaction["status"] == "Issued"
    ]

    if not active_transactions:
        print("No books are currently issued.")
        return

    print("\n--- CURRENTLY ISSUED BOOKS ---")

    for transaction in active_transactions:

        print("\n-------------------------")
        print("Transaction ID:", transaction["transaction_id"])
        print("Book ID:", transaction["book_id"])
        print("Member ID:", transaction["member_id"])
        print("Due Date:", transaction["due_date"])

    try:
        transaction_id = int(
            input("\nEnter Transaction ID to return: ").strip()
        )

    except ValueError:
        print("Please enter a valid Transaction ID!")
        return

    result = return_book_to_db(transaction_id)

    print("\n" + str(result))

# ==========================================================
# BOOK RENEWAL
# ==========================================================

def renew_book():

    print("\n--- RENEW BOOK ---")

    transactions = get_all_transactions()

    active_transactions = [
        transaction
        for transaction in transactions
        if transaction["status"] == "Issued"
    ]

    if not active_transactions:
        print("No currently issued books to renew.")
        return

    print("\n--- CURRENTLY ISSUED BOOKS ---")

    for transaction in active_transactions:
        print("\n-------------------------")
        print("Transaction ID:", transaction["transaction_id"])
        print("Book ID:", transaction["book_id"])
        print("Member ID:", transaction["member_id"])
        print("Due Date:", transaction["due_date"])

    try:
        transaction_id = int(
            input("\nEnter Transaction ID to renew: ").strip()
        )

    except ValueError:
        print("Please enter a valid Transaction ID!")
        return

    result = renew_book_in_db(transaction_id)

    print("\n" + str(result))

# ==========================================================
# VIEW TRANSACTION HISTORY
# ==========================================================

def view_transaction_history():

    print("\n--- TRANSACTION HISTORY ---")

    transactions = get_all_transactions()

    if not transactions:
        print("No transaction records found.")
        return

    for transaction in transactions:

        print("\n-----------------------------------")
        print("Transaction ID:", transaction["transaction_id"])
        print("Book ID:", transaction["book_id"])
        print("Book Title:", transaction["title"])
        print("Member ID:", transaction["member_id"])
        print("Member Name:", transaction["member_name"])
        print("Issue Date:", transaction["issue_date"])
        print("Due Date:", transaction["due_date"])
        print("Return Date:", transaction["return_date"])
        print("Fine: Rs.", transaction["fine_amount"])
        print("Status:", transaction["status"])

    print("\n-----------------------------------")
    print("Total Transactions:", len(transactions))


# ==========================================================
# VIEW OVERDUE BOOKS
# ==========================================================

def view_overdue_books():

    print("\n--- OVERDUE BOOKS REPORT ---")

    overdue_books = get_overdue_transactions()

    if not overdue_books:
        print("\nNo overdue books found!")
        return

    fine_per_day = float(get_library_settings().get("fine_per_day", 5))

    for book in overdue_books:

        print("\n-----------------------------------")
        print("Transaction ID:", book["transaction_id"])
        print("Book ID:", book["book_id"])
        print("Book Title:", book["title"])
        print("Member ID:", book["member_id"])
        print("Member Name:", book["member_name"])
        print("Issue Date:", book["issue_date"])
        print("Due Date:", book["due_date"])
        print("Overdue Days:", book["overdue_days"])
        print("Estimated Fine: Rs.", round(book["overdue_days"] * fine_per_day, 2))

    print("\n-----------------------------------")
    print("Total Overdue Books:", len(overdue_books))


# ==========================================================
# LIBRARY STATISTICS DASHBOARD
# ==========================================================

def display_library_dashboard():

    print("\n" + "=" * 55)
    print("             LIBRARY STATISTICS DASHBOARD")
    print("=" * 55)

    stats = get_library_statistics()

    print("\n--- BOOK STATISTICS ---")
    print("Total Book Titles:", stats["total_books"])
    print("Total Book Copies:", stats["total_copies"])
    print("Available Copies:", stats["available_copies"])
    print("Issued Copies:", stats["issued_copies"])

    print("\n--- MEMBER STATISTICS ---")
    print("Total Members:", stats["total_members"])
    print("Active Members:", stats["active_members"])

    print("\n--- TRANSACTION STATISTICS ---")
    print("Currently Issued Books:", stats["currently_issued"])
    print("Overdue Books:", stats["overdue_books"])
    print("Total Fines Recorded: Rs.", stats["total_fines"])
    print("\n--- LOW STOCK ALERTS ---")

    low_stock_books = get_low_stock_books()

    if not low_stock_books:
        print("No low-stock books found!")
    else:
        for book in low_stock_books:
            print(
                book["title"],
                "| Available Copies:",
                book["available_copies"]
            )
    print("\n" + "=" * 55)
    print("             END OF DASHBOARD")
    print("=" * 55)

# ==========================================================
# BOOK CATEGORY ANALYTICS
# ==========================================================

def display_category_analytics():

    print("\n" + "=" * 55)
    print("          BOOK CATEGORY ANALYTICS")
    print("=" * 55)

    categories = get_category_statistics()

    if not categories:
        print("\nNo book category records found.")
        return

    for category in categories:

        print("\n-----------------------------------")
        print("Category:", category["category"])
        print("Total Titles:", category["total_titles"])
        print("Total Copies:", category["total_copies"])
        print("Available Copies:", category["available_copies"])

    print("\n" + "=" * 55)
    print("          END OF CATEGORY ANALYTICS")
    print("=" * 55)


# ==========================================================
# MOST BORROWED BOOKS REPORT
# ==========================================================

def display_most_borrowed_books():

    print("\n" + "=" * 55)
    print("          MOST BORROWED BOOKS REPORT")
    print("=" * 55)

    books = get_most_borrowed_books()

    if not books:
        print("\nNo borrowing records found.")
        return

    for rank, book in enumerate(books, start=1):

        print("\n-----------------------------------")
        print("Rank:", rank)
        print("Book ID:", book["book_id"])
        print("Title:", book["title"])
        print("Author:", book["author"])
        print("Times Borrowed:", book["borrow_count"])

    print("\n" + "=" * 55)
    print("          END OF REPORT")
    print("=" * 55)


# ==========================================================
# MEMBER BORROWING ANALYTICS
# ==========================================================

def display_member_borrowing_analytics():

    print("\n" + "=" * 55)
    print("          MEMBER BORROWING ANALYTICS")
    print("=" * 55)

    members = get_member_borrowing_statistics()

    if not members:
        print("\nNo member records found.")
        return

    for member in members:

        print("\n-----------------------------------")
        print("Member ID:", member["member_id"])
        print("Member Name:", member["name"])
        print("Total Books Borrowed:", member["total_borrowed"])
        print("Currently Issued:", member["currently_issued"])
        print("Returned Books:", member["returned_books"])
        print("Total Fines Recorded: Rs.", member["total_fines"])

    print("\n" + "=" * 55)
    print("          END OF MEMBER ANALYTICS")
    print("=" * 55)


def fine_payment_management():

    print("\n" + "=" * 55)
    print("             FINE PAYMENT MANAGEMENT")
    print("=" * 55)

    try:
        transaction_id = int(input("Enter Transaction ID: ").strip())
    except ValueError:
        print("Invalid Transaction ID.")
        return

    summary = get_fine_payment_summary(transaction_id)

    if summary is None:
        print("Transaction not found.")
        return

    print("\n--- FINE DETAILS ---")
    print(f"Transaction ID : {summary['transaction_id']}")
    print(f"Total Fine     : Rs. {summary['total_fine']:.2f}")
    print(f"Total Paid     : Rs. {summary['total_paid']:.2f}")
    print(f"Pending Amount : Rs. {summary['pending_amount']:.2f}")
    print(f"Payment Status : {summary['payment_status']}")

    if summary["pending_amount"] <= 0:
        print("\nNo pending fine payment.")
        return

    print("\n--- RECORD FINE PAYMENT ---")

    try:
        amount_paid = float(input("Enter Amount to Pay: Rs. ").strip())
    except ValueError:
        print("Invalid payment amount.")
        return

    payment_method = input(
        "Enter Payment Method (Cash/UPI/Card): "
    ).strip()

    reference_id = input(
        "Enter Reference ID (or press Enter to skip): "
    ).strip()

    result = record_fine_payment(
        transaction_id,
        amount_paid,
        payment_method,
        reference_id if reference_id else None
    )

    print("\n" + result)

    # Display updated payment summary
    summary = get_fine_payment_summary(transaction_id)

    print("\n--- UPDATED FINE SUMMARY ---")
    print(f"Total Fine     : Rs. {summary['total_fine']:.2f}")
    print(f"Total Paid     : Rs. {summary['total_paid']:.2f}")
    print(f"Pending Amount : Rs. {summary['pending_amount']:.2f}")
    print(f"Payment Status : {summary['payment_status']}")

    # Display payment history
    history = get_fine_payment_history(transaction_id)

    if history:
        print("\n--- PAYMENT HISTORY ---")

        for payment in history:
            print(
                f"Payment ID: {payment['payment_id']} | "
                f"Amount: Rs. {payment['amount_paid']:.2f} | "
                f"Date: {payment['payment_date']} | "
                f"Method: {payment['payment_method']}"
            )


# ==========================================================
# USER LOGIN
# ==========================================================

def authenticate_session():

    print("\n" + "=" * 45)
    print("       SMART LIBRARY LOGIN")
    print("=" * 45)

    attempts = 3

    while attempts > 0:

        username = input("Username: ").strip()
        password = getpass("Password: ")

        success, result = login_user(username, password)

        if success:
            print("\nLogin successful!")
            print("Welcome:", result["username"])
            print("Role:", result["role"])
            return result

        attempts -= 1
        print("\nInvalid username or password.")
        print("Attempts remaining:", attempts)

    print("\nMaximum login attempts reached.")
    return None


def check_user_permission(current_user, permission):

    role = current_user["role"]

    if has_permission(role, permission):
        return True

    print("\nAccess denied!")
    print("Your role does not have permission for this operation.")

    return False

# ==========================================================
# RESERVATION MENU FUNCTIONS
# ==========================================================

def reserve_book_menu():

    print("\n========== RESERVE A BOOK ==========")

    book_id = input("Enter Book ID: ").strip()
    member_id = input("Enter Member ID: ").strip()

    result = reserve_book(book_id, member_id)

    print("\n", result[1] if isinstance(result, tuple) else result)


def view_all_reservations():

    print("\n========== VIEW ALL RESERVATIONS ==========")

    view_reservations()


def cancel_reservation_menu():

    print("\n========== CANCEL RESERVATION ==========")

    reservation_id = input("Enter Reservation ID: ").strip()

    success, message = cancel_reservation(reservation_id)

    print("\n" + message)


def collect_reserved_book_menu():

    print("\n========== COLLECT RESERVED BOOK ==========")

    book_id = input("Enter Book ID: ").strip()
    member_id = input("Enter Member ID: ").strip()

    due_date = input("Enter Due Date (YYYY-MM-DD): ").strip()

    result = issue_book_to_db(book_id, member_id, due_date)

    print("\n" + result)


# ==========================================================
# ADMIN USER MANAGEMENT
# ==========================================================

def register_user_menu():

    print("\n========== REGISTER NEW USER ==========")

    username = input("Enter new username: ").strip()

    password = getpass("Enter password: ")
    confirm_password = getpass("Confirm password: ")

    if password != confirm_password:
        print("\nPasswords do not match!")
        return

    print("\nSelect User Role:")
    print("1. Staff")
    print("2. Librarian")

    role_choice = input("Enter your choice (1-2): ").strip()

    if role_choice == "1":
        role = "Staff"
    elif role_choice == "2":
        role = "Librarian"
    else:
        print("\nInvalid role choice!")
        return

    success, message = register_user(username, password, role)

    print("\n" + message)

# ==========================================================
# 9. MAIN MENU
# ==========================================================

def main():

    initialize_database()

    print("\nDatabase initialized successfully!")

    current_user = authenticate_session()

    if current_user is None:
        print("\nAccess denied. Program closing.")
        return

    print("\nLogged-in user:", current_user["username"])
    print("User role:", current_user["role"])

    while True:

        print("\n")
        print("=" * 55)
        print("       SMART LIBRARY MANAGEMENT SYSTEM")
        print("=" * 55)

        print("\n---------- BOOK MANAGEMENT ----------")
        print("1. View All Books")
        print("2. Search Book")
        print("3. Add Book")
        print("4. Delete Book")
        print("5. Edit Book")

        print("\n---------- ISSUE & RETURN ----------")
        print("6. Issue Book")
        print("7. Return Book")
        print("26. Renew Book")

        print("\n---------- MEMBER MANAGEMENT ----------")
        print("8. Add Member")
        print("9. View Members")
        print("10. Check Membership Status")
        print("11. Search Member")
        print("12. Delete Member")

        print("\n---------- TRANSACTION MANAGEMENT ----------")
        print("13. Transaction History")
        print("14. Overdue Books")

        print("\n---------- ANALYTICS & REPORTS ----------")
        print("15. Dashboard")
        print("16. Category Analytics")
        print("17. Most Borrowed Books")
        print("18. Member Borrowing Analytics")

        print("\n---------- FINE MANAGEMENT ----------")
        print("19. Fine Payment Management")

        print("\n---------- RESERVATION MANAGEMENT ----------")
        print("20. Reserve Book")
        print("21. View All Reservations")
        print("22. Cancel Reservation")
        print("23. Collect Reserved Book")

        print("\n---------- USER MANAGEMENT ----------")
        print("25. Register New User (Admin Only)")

        print("\n---------- SYSTEM ----------")
        print("27. Exit")

        print("=" * 55)

        choice = input("\nEnter your choice (1-27): ").strip()

        if choice == "1":
            if check_user_permission(current_user, "view_books"):
                display_books()

        elif choice == "2":
            if check_user_permission(current_user, "search_books"):
                search_book()

        elif choice == "3":
            if check_user_permission(current_user, "manage_books"):
                add_book()

        elif choice == "4":
            if check_user_permission(current_user, "manage_books"):
                delete_book()

        elif choice == "5":
            if check_user_permission(current_user, "manage_books"):
                edit_book()

        elif choice == "6":
            if check_user_permission(current_user, "issue_return_books"):
                issue_book()

        elif choice == "7":
            if check_user_permission(current_user, "issue_return_books"):
                return_book()

        elif choice == "8":
            if check_user_permission(current_user, "manage_members"):
                add_member()

        elif choice == "9":
            if check_user_permission(current_user, "manage_members"):
                view_members()

        elif choice == "10":
            if check_user_permission(current_user, "manage_members"):
                check_membership()

        elif choice == "11":
            if check_user_permission(current_user, "manage_members"):
                search_member()

        elif choice == "12":
            if check_user_permission(current_user, "manage_members"):
                delete_member()

        elif choice == "13":
            if check_user_permission(current_user, "view_transactions"):
                view_transaction_history()

        elif choice == "14":
            if check_user_permission(current_user, "view_overdue"):
                view_overdue_books()

        elif choice == "15":
            if check_user_permission(current_user, "view_analytics"):
                display_library_dashboard()

        elif choice == "16":
            if check_user_permission(current_user, "view_analytics"):
                display_category_analytics()

        elif choice == "17":
            if check_user_permission(current_user, "view_analytics"):
                display_most_borrowed_books()

        elif choice == "18":
            if check_user_permission(current_user, "view_analytics"):
                display_member_borrowing_analytics()

        elif choice == "19":
            if check_user_permission(current_user, "manage_fines"):
                fine_payment_management()

        elif choice == "20":
            if check_user_permission(current_user, "manage_reservations"):
                reserve_book_menu()

        elif choice == "21":
            if check_user_permission(current_user, "manage_reservations"):
                view_all_reservations()

        elif choice == "22":
            if check_user_permission(current_user, "manage_reservations"):
                cancel_reservation_menu()

        elif choice == "23":
            if check_user_permission(current_user, "manage_reservations"):
                collect_reserved_book_menu()

        elif choice == "24":
            print("\nOption 24 is currently unused.")

        elif choice == "25":
            if check_user_permission(current_user, "manage_users"):
                register_user_menu()

        elif choice == "26":
            if check_user_permission(current_user, "issue_return_books"):
                renew_book()

        elif choice == "27":
            print("\nThank you for using Smart Library Management System!")
            print("Goodbye!")
            break

        else:
            print("\nInvalid choice! Please enter a number between 1 and 27.")



# ==========================================================
# 10. PROGRAM START
# ==========================================================

if __name__ == "__main__":

    main()

    print("\n" + "=" * 45)
    print("       SMART LIBRARY PROGRAM ENDED")
    print("=" * 45)
