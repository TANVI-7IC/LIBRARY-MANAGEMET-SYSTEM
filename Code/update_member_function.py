from pathlib import Path
import calendar

path = Path("modules/database_management.py")
content = path.read_text(encoding="utf-8")

if "import calendar" not in content:
    content = content.replace("import math\n", "import math\nimport calendar\n", 1)

start = content.index("def add_member_to_db(member):")
end = content.index("# ==========================================================\n# ADD BOOK", start)

new_function = '''def add_member_to_db(member):

    if not isinstance(member, dict):
        print("Invalid member details.")
        return False

    connection = connect_db()

    try:
        member_id = member.get("member_id")
        valid, result = validate_id(member_id, "Member ID")

        if not valid:
            print(result)
            return False

        member_id = result.upper()

        valid, name = validate_required_text(
            member.get("name"), "Member name", 50
        )

        if not valid:
            print(name)
            return False

        category = member.get("category")

        if category not in ("Student", "Teacher", "Public"):
            print("Invalid member category.")
            return False

        valid, validity = validate_positive_integer(
            member.get("validity"), "Membership validity"
        )

        if not valid:
            print(validity)
            return False

        registration = parse_membership_date(
            member.get("registration_date")
        )

        if registration is None:
            print("Registration date is required.")
            return False

        month_index = registration.year * 12 + registration.month - 1 + validity
        expiry_year, expiry_month_index = divmod(month_index, 12)
        expiry_month = expiry_month_index + 1
        expiry_day = min(
            registration.day,
            calendar.monthrange(expiry_year, expiry_month)[1]
        )
        expiry = date(expiry_year, expiry_month, expiry_day)

        requested_status = member.get("status", "Active")

        if requested_status not in ("Active", "Inactive"):
            print("Invalid member status.")
            return False

        status = (
            "Inactive" if requested_status == "Inactive"
            else "Expired" if expiry < date.today()
            else "Active"
        )

        existing = connection.execute("""
            SELECT member_id
            FROM members
            WHERE UPPER(member_id) = ?
        """, (member_id,)).fetchone()

        if existing:
            print("Member ID already exists!")
            return False

        connection.execute("""
            INSERT INTO members (
                member_id, name, email, category,
                registration_date, validity, expiry_date, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            member_id,
            name,
            member.get("email", "").strip(),
            category,
            registration.strftime("%d-%m-%Y"),
            validity,
            expiry.strftime("%d-%m-%Y"),
            status
        ))

        connection.commit()
        print("Member saved successfully!")
        return True

    except (ValueError, TypeError) as error:
        connection.rollback()
        print("Invalid member details:", error)
        return False

    except sqlite3.Error as error:
        connection.rollback()
        print("Database error:", error)
        return False

    finally:
        connection.close()


'''

content = content[:start] + new_function + content[end:]
path.write_text(content, encoding="utf-8")
print("SUCCESS: Membership validity now calculates expiry in months.")
