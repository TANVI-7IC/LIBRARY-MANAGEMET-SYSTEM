from pathlib import Path
import shutil

path = Path("modules/database_management.py")
source = path.read_text(encoding="utf-8")

start_marker = "        category_order = {\n"
end_marker = "        recommendations = recommendations[:6]\n"

start = source.find(start_marker)
end = source.find(end_marker, start)

if start == -1 or end == -1:
    raise SystemExit("ERROR: Could not find the exact recommendation section. No changes made.")

end += len(end_marker)

replacement = '''        category_order = {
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

        if personalized:
            recommendations.sort(
                key=lambda item: (
                    category_order.get(item["category"], len(category_order)),
                    -item["popularity"],
                    -item["available_copies"],
                    item["title"].lower()
                )
            )
        else:
            # For new members, spread recommendations across categories.
            books_by_category = {}

            for item in recommendations:
                books_by_category.setdefault(item["category"], []).append(item)

            for category_books in books_by_category.values():
                category_books.sort(
                    key=lambda item: (
                        -item["popularity"],
                        -item["available_copies"],
                        item["title"].lower()
                    )
                )

            diversified = []

            for category in preferred_categories:
                category_books = books_by_category.get(category, [])
                if category_books:
                    diversified.append(category_books.pop(0))

            # Add further books only after taking one from each category.
            while len(diversified) < 6:
                added_book = False

                for category in preferred_categories:
                    category_books = books_by_category.get(category, [])
                    if category_books:
                        diversified.append(category_books.pop(0))
                        added_book = True

                        if len(diversified) == 6:
                            break

                if not added_book:
                    break

            recommendations = diversified

        recommendations = recommendations[:6]
'''

backup = path.with_name("database_management_before_recommendation_diversity.py")
shutil.copy2(path, backup)

path.write_text(source[:start] + replacement + source[end:], encoding="utf-8")

print("SUCCESS: Recommendation diversity updated.")
print("Backup created:", backup)
