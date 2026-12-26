
import sqlite3
from datetime import date, datetime

from modules.database_management import connect_db


# ==========================================================
# BOOK RESERVATION MANAGEMENT SYSTEM
# ==========================================================


def reserve_book(book_id, member_id):

    connection = connect_db()

    try:
        # Check whether the book exists
        book = connection.execute(
            "SELECT * FROM books WHERE UPPER(book_id) = UPPER(?)",
            (book_id.strip(),)
        ).fetchone()

        if book is None:
            return False, "Book does not exist."

        canonical_book_id = book["book_id"]

        # Check whether the member exists
        member = connection.execute(
            "SELECT * FROM members WHERE UPPER(member_id) = UPPER(?)",
            (member_id.strip(),)
        ).fetchone()

        if member is None:
            return False, "Member does not exist."

        canonical_member_id = member["member_id"]

        # Check member status
        if (member["status"] or "").strip().lower() != "active":
            return False, "Membership is not active."

        # Check membership expiry date
        expiry_value = member["expiry_date"]

        try:
            try:
                expiry_date = datetime.strptime(
                    expiry_value, "%Y-%m-%d"
                ).date()
            except ValueError:
                expiry_date = datetime.strptime(
                    expiry_value, "%d-%m-%Y"
                ).date()

        except (ValueError, TypeError):
            return False, "Invalid membership expiry date."

        if expiry_date < date.today():
            return False, "Membership has expired."

        # Check book availability
        if book["available_copies"] > 0:
            return False, "Book is currently available. You can issue it directly."

        # Check for an existing active reservation
        existing_reservation = connection.execute("""
            SELECT reservation_id
            FROM reservations
            WHERE book_id = ?
            AND member_id = ?
            AND status IN ('Waiting', 'Ready')
        """, (canonical_book_id, canonical_member_id)).fetchone()

        if existing_reservation:
            return False, "You already have an active reservation for this book."

        # Add reservation
        connection.execute(
            """
            INSERT INTO reservations
            (book_id, member_id, reservation_date, status)
            VALUES (?, ?, ?, ?)
            """,
            (canonical_book_id, canonical_member_id, date.today().isoformat(), "Waiting")
        )

        connection.commit()

        return True, "Book reservation created successfully!"

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Database error: {error}"

    finally:
        connection.close()


# ==========================================================
# VIEW ALL RESERVATIONS
# ==========================================================

def view_reservations():

    connection = connect_db()

    try:
        reservations = connection.execute("""
            SELECT
                r.reservation_id,
                r.book_id,
                b.title,
                r.member_id,
                m.name,
                r.reservation_date,
                r.status

            FROM reservations r

            JOIN books b
                ON r.book_id = b.book_id

            JOIN members m
                ON r.member_id = m.member_id

            ORDER BY r.reservation_id ASC
        """).fetchall()

        if not reservations:
            print("\nNo reservations found.")
            return

        print("\n========== ALL RESERVATIONS ==========")

        for reservation in reservations:

            print("\nReservation ID:", reservation["reservation_id"])
            print("Book ID:", reservation["book_id"])
            print("Book Title:", reservation["title"])
            print("Member ID:", reservation["member_id"])
            print("Member Name:", reservation["name"])
            print("Reservation Date:", reservation["reservation_date"])
            print("Status:", reservation["status"])

    except sqlite3.Error as error:
        print("Database error:", error)

    finally:
        connection.close()


# ==========================================================
# VIEW RESERVATION QUEUE
# ==========================================================

def get_reservation_queue(book_id):

    connection = connect_db()

    try:
        queue = connection.execute("""
            SELECT
                r.reservation_id,
                r.member_id,
                m.name,
                r.reservation_date,
                r.status

            FROM reservations r

            JOIN members m
                ON r.member_id = m.member_id

            WHERE r.book_id = ?
            AND r.status = 'Waiting'

            ORDER BY r.reservation_id ASC
        """, (book_id,)).fetchall()

        if not queue:
            print("\nNo waiting reservations for this book.")
            return

        print("\n========== RESERVATION QUEUE ==========")

        for position, reservation in enumerate(queue, start=1):

            print("\nQueue Position:", position)
            print("Reservation ID:", reservation["reservation_id"])
            print("Member ID:", reservation["member_id"])
            print("Member Name:", reservation["name"])
            print("Reservation Date:", reservation["reservation_date"])

    except sqlite3.Error as error:
        print("Database error:", error)

    finally:
        connection.close()


# ==========================================================
# CANCEL BOOK RESERVATION
# ==========================================================

def cancel_reservation(reservation_id):

    # Validate reservation ID
    if isinstance(reservation_id, bool):
        return False, "Reservation ID must be a positive integer."

    try:
        reservation_id = int(reservation_id)
    except (TypeError, ValueError):
        return False, "Reservation ID must be a positive integer."

    if reservation_id <= 0:
        return False, "Reservation ID must be a positive integer."

    connection = connect_db()

    try:
        connection.execute("BEGIN IMMEDIATE")

        reservation = connection.execute("""
            SELECT reservation_id, book_id, status
            FROM reservations
            WHERE reservation_id = ?
        """, (reservation_id,)).fetchone()

        if reservation is None:
            raise ValueError("Reservation does not exist.")

        if reservation["status"] not in ("Waiting", "Ready"):
            raise ValueError(
                "Only Waiting or Ready reservations can be cancelled."
            )

        # Cancel the reservation
        connection.execute("""
            UPDATE reservations
            SET status = 'Cancelled'
            WHERE reservation_id = ?
        """, (reservation_id,))

        # If it was Waiting, no book copy was being held
        if reservation["status"] == "Waiting":

            connection.commit()
            try:
                from modules.email_notifications import send_reservation_cancelled_notification
                send_reservation_cancelled_notification(
                    reservation_id,
                    reason="Cancelled by library staff.",
                    status_label="Cancelled",
                )
            except Exception as error:
                print("Reservation cancel email hook error:", error)

            return True, "Waiting reservation cancelled successfully!"

        # If it was Ready, its held copy must be reassigned
        book_id = reservation["book_id"]

        next_reservation = connection.execute("""
            SELECT reservation_id
            FROM reservations
            WHERE book_id = ?
              AND status = 'Waiting'
            ORDER BY reservation_id ASC
            LIMIT 1
        """, (book_id,)).fetchone()

        if next_reservation:

            # Give the held copy to the next waiting member
            connection.execute("""
                UPDATE reservations
                SET status = 'Ready',
                    ready_since = ?
                WHERE reservation_id = ?
            """, (date.today().isoformat(), next_reservation["reservation_id"]))

            message = (
                "Ready reservation cancelled. "
                "Book assigned to the next waiting member."
            )

        else:

            # No one is waiting, so release the held copy
            cursor = connection.execute("""
                UPDATE books
                SET available_copies = available_copies + 1
                WHERE book_id = ?
                  AND available_copies < total_copies
            """, (book_id,))

            if cursor.rowcount != 1:
                raise ValueError(
                    "Book availability integrity error."
                )

            message = (
                "Ready reservation cancelled. "
                "Book is now available."
            )

        connection.commit()

        try:
            from modules.email_notifications import (
                send_reservation_available_notification,
                send_reservation_cancelled_notification,
            )
            send_reservation_cancelled_notification(
                reservation_id,
                reason="Cancelled by library staff.",
                status_label="Cancelled",
            )
            if next_reservation:
                send_reservation_available_notification(
                    next_reservation["reservation_id"]
                )
        except Exception as error:
            print("Reservation cancel email hook error:", error)

        return True, message

    except ValueError as error:
        connection.rollback()
        return False, str(error)

    except sqlite3.Error as error:
        connection.rollback()
        return False, f"Database error: {error}"

    finally:
        connection.close()

