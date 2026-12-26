"""Safe backfill utility to fetch verified covers for existing catalogue books."""

from modules.book_covers import backfill_missing_covers
from modules.database_management import initialize_database


def main():
    initialize_database()
    summary = backfill_missing_covers()
    print("\n=== BOOK COVER BACKFILL SUMMARY ===")
    print("Processed:", summary["processed"])
    print("Matched:  ", summary["matched"])
    print("Missing:  ", summary["missing"])
    print("Failed:   ", summary["failed"])
    print("Skipped:  ", summary["skipped"])


if __name__ == "__main__":
    main()
