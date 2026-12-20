from pathlib import Path
import shutil

path = Path("modules/database_management.py")
backup = Path("modules/database_management_before_recommendations.py")

shutil.copy2(path, backup)
content = path.read_text(encoding="utf-8")

old = '''        return {
            "member": dict(member),
            "transactions": transaction_data,
            "reservations": [dict(row) for row in reservations],
            "total_outstanding_fine": round(
                total_outstanding_fine, 2
            )
        }
'''

new = '''        # --------------------------------------------------
        # PERSONALIZED BOOK RECOMMENDATIONS
        # --------------------------------------------------

        member_category_history = connection.execute("""
            SELECT b.category, COUNT(*) AS borrow_count
            FROM transactions t
            JOIN books b ON t.book_id = b.book_id
            WHERE t.member_id = ?
            GROUP BY b.category
            ORDER BY borrow_count DESC
        """, (member_id,)).fetchall()

        category_popularity = connection.execute("""
            SELECT b.category, COUNT(t.transaction_id) AS borrow_count
            FROM books b
            LEFT JOIN transactions t ON b.book_id = t.book_id
            GROUP BY b.category
            ORDER BY borrow_count DESC, b.category
        """).fetchall()

        if member_category_history:
            preferred_categories = [
                row["category"] for row in member_category_history
            ]
            personalized = True
        else:
            preferred_categories = [
                row["category"] for row in category_popularity
            ]
            personalized = False

        books_for_recommendation = connection.execute("""
            SELECT
                b.book_id,
                b.title,
                b.author,
                b.category,
                b.available_copies,
                COUNT(t.transaction_id) AS popularity
            FROM books b
            LEFT JOIN transactions t ON b.book_id = t.book_id
            WHERE b.available_copies > 0
              AND NOT EXISTS (
                  SELECT 1
                  FROM transactions mt
                  WHERE mt.member_id = ?
                    AND mt.book_id = b.book_id
              )
              AND NOT EXISTS (
                  SELECT 1
                  FROM reservations mr
                  WHERE mr.member_id = ?
                    AND mr.book_id = b.book_id
                    AND mr.status IN ('Waiting', 'Ready')
              )
            GROUP BY b.book_id
        """, (member_id, member_id)).fetchall()

        category_order = {
            category: index
            for index, category in enumerate(preferred_categories)
        }

        recommendations = []

        for book in books_for_recommendation:
            item = dict(book)
            category = item["category"]

            if personalized and category in category_order:
                reason = "Based on your previous reading in " + str(category)
            elif not personalized and item["popularity"] > 0:
                reason = "Popular with library readers"
            elif not personalized:
                reason = "A suggested pick from our collection"
            else:
                reason = "Explore another category"

            item["recommendation_reason"] = reason
            recommendations.append(item)

        recommendations.sort(
            key=lambda item: (
                category_order.get(item["category"], len(category_order)),
                -item["popularity"],
                -item["available_copies"],
                item["title"].lower()
            )
        )

        recommendations = recommendations[:6]

        return {
            "member": dict(member),
            "transactions": transaction_data,
            "reservations": [dict(row) for row in reservations],
            "total_outstanding_fine": round(
                total_outstanding_fine, 2
            ),
            "recommendations": recommendations
        }
'''

if old not in content:
    raise SystemExit("ERROR: Expected function section not found. No changes made.")

path.write_text(content.replace(old, new, 1), encoding="utf-8")
print("SUCCESS: Recommendation engine added.")
print("Backup created:", backup)
