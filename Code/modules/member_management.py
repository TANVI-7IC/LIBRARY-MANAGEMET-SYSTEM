
from datetime import date, timedelta

from modules.database_management import (
    add_member_to_db,
    connect_db,
    parse_membership_date,
    validate_email
)

# Temporary member storage
members = []


# ==========================================
# MEMBER INPUT VALIDATION
# ==========================================

def validate_member_name(name):

    name = " ".join(name.split())

    if not name:
        return False, "Member name cannot be empty."

    if len(name) < 2:
        return False, "Name must contain at least 2 characters."

    if len(name) > 50:
        return False, "Name cannot exceed 50 characters."

    if not all(character.isalpha() or character.isspace()
               for character in name):
        return False, "Name must contain only letters and spaces."

    return True, name.title()

# ==========================================
# MEMBERSHIP VALIDITY VALIDATION
# ==========================================

def validate_membership_validity(validity_input):

    if not validity_input.isdigit():
        return False, "Membership validity must be a whole number."

    validity = int(validity_input)

    if validity <= 0:
        return False, "Membership validity must be greater than zero."

    return True, validity

# ==========================================
# MEMBER ID VALIDATION
# ==========================================

def validate_member_id(member_id):

    member_id = member_id.strip().upper()

    if not member_id:
        return False, "Member ID cannot be empty."

    if len(member_id) < 3:
        return False, "Member ID must contain at least 3 characters."

    if len(member_id) > 20:
        return False, "Member ID cannot exceed 20 characters."

    if not member_id.isalnum():
        return False, "Member ID must contain only letters and numbers."

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT member_id FROM members WHERE UPPER(member_id) = ?",
            (member_id,)
        )

        existing_member = cursor.fetchone()

        if existing_member:
            return False, "Member ID already exists!"

        return True, member_id

    finally:
        connection.close()




# ==========================================
# 1. ADD NEW MEMBER
# ==========================================


def add_member():

    print("\n--- ADD NEW MEMBER ---")

    # MEMBER ID VALIDATION
    while True:

        member_id = input("Enter Member ID: ").strip().upper()

        valid, result = validate_member_id(member_id)

        if valid:
            member_id = result
            break

        print(result)

   
    # MEMBER NAME VALIDATION
    while True:

        name = input("Enter Member Name: ").strip()

        valid, result = validate_member_name(name)

        if valid:
            name = result
            break

        print(result)

    # CATEGORY VALIDATION
    print("\nMember Categories:")
    print("1. Student")
    print("2. Teacher")
    print("3. Public")

    categories = {
        "1": "Student",
        "2": "Teacher",
        "3": "Public"
    }

    while True:

        category_choice = input("Choose category: ").strip()

        if category_choice in categories:
            break

        print("Invalid category! Please choose 1, 2 or 3.")

    # MEMBERSHIP VALIDITY VALIDATION
    while True:

        validity_input = input(
            "Enter membership validity (days): "
        ).strip()

        valid, result = validate_membership_validity(
            validity_input
        )

        if valid:
            validity = result
            break

        print(result)

    # EMAIL VALIDATION (OPTIONAL)
    while True:
        email = input("Enter Email Address (optional): ").strip()
        if not email:
            break
        valid, email_result = validate_email(email)
        if valid:
            email = email_result
            break
        print(email_result)

    # DATE CALCULATION
    registration_date = date.today()

    expiry_date = registration_date + timedelta(
        days=validity
    )

    # CREATE MEMBER RECORD
    member = {
        "member_id": member_id,
        "name": name,
        "email": email,
        "category": categories[category_choice],
        "registration_date": registration_date.strftime("%d-%m-%Y"),
        "validity": validity,
        "expiry_date": expiry_date.strftime("%d-%m-%Y"),
        "status": "Active"
    }

    # SAVE MEMBER TO DATABASE
    if add_member_to_db(member):
        members.append(member)
        print("\nMember registered successfully!")
        print(member)
    else:
        print("\nUnable to register member.")


# ==========================================
# 2. VIEW ALL MEMBERS
# ==========================================

def view_members():

    print("\n--- ALL MEMBERS ---")

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM members")

        all_members = cursor.fetchall()

        if not all_members:
            print("No members found.")
            return

        for member in all_members:

            print("\n----------------------")
            print("Member ID:", member["member_id"])
            print("Name:", member["name"])
            print("Email:", member["email"] or "-")
            print("Category:", member["category"])
            print("Registration Date:", member["registration_date"])
            print("Validity:", member["validity"], "days")
            print("Expiry Date:", member["expiry_date"])
            print("Status:", member["status"])

    finally:
        connection.close()


# ==========================================
# 3. CHECK MEMBERSHIP STATUS
# ==========================================

def check_membership():

    print("\n--- CHECK MEMBERSHIP ---")

    member_id = input("Enter Member ID: ").strip()

    if not member_id:
        print("Member ID cannot be empty.")
        return

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id,)
        )

        member = cursor.fetchone()

        if not member:
            print("Member not found.")
            return

        expiry = parse_membership_date(member["expiry_date"])

        if expiry is None:
            print("Invalid expiry date stored for this member.")
            return

        if expiry >= date.today():
            status = "Active"
        else:
            status = "Expired"

        cursor.execute(
            "UPDATE members SET status = ? WHERE member_id = ?",
            (status, member["member_id"])
        )

        connection.commit()

        print("\n--- MEMBER DETAILS ---")
        print("Member ID:", member["member_id"])
        print("Member Name:", member["name"])
        print("Email:", member["email"] or "-")
        print("Category:", member["category"])
        print("Registration Date:", member["registration_date"])
        print("Expiry Date:", member["expiry_date"])
        print("Status:", status)

    finally:
        connection.close()


# ==========================================
# 4. SEARCH MEMBER
# ==========================================

def search_member():

    print("\n--- SEARCH MEMBER ---")

    member_id = input("Enter Member ID to search: ").strip()

    if not member_id:
        print("Member ID cannot be empty.")
        return

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT * FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id,)
        )

        member = cursor.fetchone()

        if member:

            print("\n--- MEMBER FOUND ---")
            print("Member ID:", member["member_id"])
            print("Name:", member["name"])
            print("Email:", member["email"] or "-")
            print("Category:", member["category"])
            print("Registration Date:", member["registration_date"])
            print("Validity:", member["validity"], "days")
            print("Expiry Date:", member["expiry_date"])
            print("Status:", member["status"])

        else:
            print("Member not found!")

    finally:
        connection.close()


# ==========================================
# 5. DELETE MEMBER
# ==========================================

def delete_member():

    print("\n--- DELETE MEMBER ---")

    member_id = input("Enter Member ID to delete: ").strip()

    if not member_id:
        print("Member ID cannot be empty.")
        return

    connection = connect_db()

    try:
        cursor = connection.cursor()

        cursor.execute(
            "SELECT member_id, name FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id,)
        )

        member = cursor.fetchone()

        if member:

            print("\nMember Found!")
            print("Member Name:", member["name"])

            confirm = input(
                "Are you sure you want to delete this member? (yes/no): "
            ).strip().lower()

            if confirm == "yes":

                cursor.execute(
                    "DELETE FROM members WHERE member_id = ?",
                    (member["member_id"],)
                )

                connection.commit()

                print("\nMember deleted successfully!")

            else:
                print("\nDeletion cancelled.")

        else:
            print("Member not found!")

    finally:
        connection.close()
