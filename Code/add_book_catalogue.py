from modules.database_management import add_book_to_db

books = [
    # 1. ACADEMIC & EDUCATION
    ("AC001", "Python Crash Course", "Eric Matthes", "Academic & Education", "9781718502703", "No Starch Press", 3, "A-01"),
    ("AC002", "Hands-On Machine Learning", "Aurelien Geron", "Academic & Education", "9781098125974", "O'Reilly Media", 3, "A-02"),
    ("AC003", "An Introduction to Statistical Learning", "Gareth James et al.", "Academic & Education", "9781071614174", "Springer", 2, "A-03"),
    ("AC004", "Clean Code", "Robert C. Martin", "Academic & Education", "9780132350884", "Prentice Hall", 2, "A-04"),
    ("AC005", "The Pragmatic Programmer", "David Thomas and Andrew Hunt", "Academic & Education", "9780135957059", "Addison-Wesley", 2, "A-05"),
    ("AC006", "Think Python", "Allen B. Downey", "Academic & Education", "9781491939369", "O'Reilly Media", 2, "A-06"),
    ("AC007", "Automate the Boring Stuff with Python", "Al Sweigart", "Academic & Education", "9781593279929", "No Starch Press", 3, "A-07"),
    ("AC008", "Introduction to Algorithms", "Thomas H. Cormen et al.", "Academic & Education", None, "MIT Press", 2, "A-08"),
    ("AC009", "Calculus", "James Stewart", "Academic & Education", None, "Cengage Learning", 2, "A-09"),
    ("AC010", "Database System Concepts", "Abraham Silberschatz et al.", "Academic & Education", None, "McGraw Hill", 2, "A-10"),

    # 2. FICTION & LITERATURE
    ("FI001", "Pride and Prejudice", "Jane Austen", "Fiction & Literature", None, "Penguin Classics", 2, "B-01"),
    ("FI002", "The Great Gatsby", "F. Scott Fitzgerald", "Fiction & Literature", None, "Scribner", 2, "B-02"),
    ("FI003", "To Kill a Mockingbird", "Harper Lee", "Fiction & Literature", None, "Harper Perennial", 2, "B-03"),
    ("FI004", "1984", "George Orwell", "Fiction & Literature", None, "Penguin Books", 3, "B-04"),
    ("FI005", "The Alchemist", "Paulo Coelho", "Fiction & Literature", None, "HarperOne", 3, "B-05"),
    ("FI006", "The Book Thief", "Markus Zusak", "Fiction & Literature", None, "Picador", 2, "B-06"),
    ("FI007", "The Hobbit", "J. R. R. Tolkien", "Fiction & Literature", None, "George Allen & Unwin", 2, "B-07"),
    ("FI008", "The Kite Runner", "Khaled Hosseini", "Fiction & Literature", None, "Riverhead Books", 2, "B-08"),
    ("FI009", "The Girl with the Dragon Tattoo", "Stieg Larsson", "Fiction & Literature", None, "Knopf", 2, "B-09"),
    ("FI010", "Little Women", "Louisa May Alcott", "Fiction & Literature", None, "Roberts Brothers", 2, "B-10"),

    # 3. PERSONAL DEVELOPMENT
    ("PD001", "Atomic Habits", "James Clear", "Personal Development", "9780735211292", "Avery", 3, "C-01"),
    ("PD002", "The 7 Habits of Highly Effective People", "Stephen R. Covey", "Personal Development", None, "Free Press", 2, "C-02"),
    ("PD003", "Deep Work", "Cal Newport", "Personal Development", None, "Grand Central Publishing", 2, "C-03"),
    ("PD004", "Think and Grow Rich", "Napoleon Hill", "Personal Development", None, "The Ralston Society", 2, "C-04"),
    ("PD005", "How to Win Friends and Influence People", "Dale Carnegie", "Personal Development", None, "Simon & Schuster", 2, "C-05"),
    ("PD006", "Mindset", "Carol S. Dweck", "Personal Development", None, "Random House", 2, "C-06"),
    ("PD007", "The Power of Now", "Eckhart Tolle", "Personal Development", None, "New World Library", 2, "C-07"),
    ("PD008", "Grit", "Angela Duckworth", "Personal Development", None, "Scribner", 2, "C-08"),
    ("PD009", "The 5 AM Club", "Robin Sharma", "Personal Development", None, "HarperCollins", 2, "C-09"),
    ("PD010", "Essentialism", "Greg McKeown", "Personal Development", None, "Crown Business", 2, "C-10"),

    # 4. SCIENCE & TECHNOLOGY
    ("ST001", "A Brief History of Time", "Stephen Hawking", "Science & Technology", None, "Bantam Books", 2, "D-01"),
    ("ST002", "Cosmos", "Carl Sagan", "Science & Technology", None, "Random House", 2, "D-02"),
    ("ST003", "The Gene: An Intimate History", "Siddhartha Mukherjee", "Science & Technology", None, "Scribner", 2, "D-03"),
    ("ST004", "The Immortal Life of Henrietta Lacks", "Rebecca Skloot", "Science & Technology", None, "Crown Publishing", 2, "D-04"),
    ("ST005", "The Selfish Gene", "Richard Dawkins", "Science & Technology", None, "Oxford University Press", 2, "D-05"),
    ("ST006", "The Innovators", "Walter Isaacson", "Science & Technology", None, "Simon & Schuster", 2, "D-06"),
    ("ST007", "The Code Book", "Simon Singh", "Science & Technology", None, "Fourth Estate", 2, "D-07"),
    ("ST008", "The Hidden Life of Trees", "Peter Wohlleben", "Science & Technology", None, "Greystone Books", 2, "D-08"),
    ("ST009", "The Sixth Extinction", "Elizabeth Kolbert", "Science & Technology", None, "Henry Holt", 2, "D-09"),
    ("ST010", "Artificial Intelligence: A Modern Approach", "Stuart Russell and Peter Norvig", "Science & Technology", None, "Pearson", 2, "D-10"),

    # 5. HISTORY & BIOGRAPHY
    ("HB001", "Wings of Fire", "A. P. J. Abdul Kalam and Arun Tiwari", "History & Biography", None, "Universities Press", 3, "E-01"),
    ("HB002", "The Diary of a Young Girl", "Anne Frank", "History & Biography", None, "Contact Publishing", 2, "E-02"),
    ("HB003", "Steve Jobs", "Walter Isaacson", "History & Biography", None, "Simon & Schuster", 2, "E-03"),
    ("HB004", "Long Walk to Freedom", "Nelson Mandela", "History & Biography", None, "Little, Brown and Company", 2, "E-04"),
    ("HB005", "The Story of My Experiments with Truth", "M. K. Gandhi", "History & Biography", None, "Navajivan Publishing House", 2, "E-05"),
    ("HB006", "Sapiens", "Yuval Noah Harari", "History & Biography", None, "Harper", 3, "E-06"),
    ("HB007", "The Wright Brothers", "David McCullough", "History & Biography", None, "Simon & Schuster", 2, "E-07"),
    ("HB008", "India After Gandhi", "Ramachandra Guha", "History & Biography", None, "HarperCollins", 2, "E-08"),
    ("HB009", "The Discovery of India", "Jawaharlal Nehru", "History & Biography", None, "Oxford University Press", 2, "E-09"),
    ("HB010", "The Rise and Fall of the Third Reich", "William L. Shirer", "History & Biography", None, "Simon & Schuster", 2, "E-10"),

    # 6. HOBBIES & INTERESTS
    ("HI001", "The Food Lab", "J. Kenji Lopez-Alt", "Hobbies & Interests", None, "W. W. Norton", 2, "F-01"),
    ("HI002", "Salt, Fat, Acid, Heat", "Samin Nosrat", "Hobbies & Interests", None, "Simon & Schuster", 2, "F-02"),
    ("HI003", "The Complete Beginner's Guide to Drawing", "Walter Foster", "Hobbies & Interests", None, "Walter Foster Publishing", 2, "F-03"),
    ("HI004", "Understanding Exposure", "Bryan Peterson", "Hobbies & Interests", None, "Amphoto Books", 2, "F-04"),
    ("HI005", "The Photography Book", "Editors of Phaidon", "Hobbies & Interests", None, "Phaidon Press", 2, "F-05"),
    ("HI006", "The Art of Travel", "Alain de Botton", "Hobbies & Interests", None, "Hamish Hamilton", 2, "F-06"),
    ("HI007", "Lonely Planet's Ultimate Travel List", "Lonely Planet", "Hobbies & Interests", None, "Lonely Planet", 2, "F-07"),
    ("HI008", "The Complete Book of Chess Strategy", "Jeremy Silman", "Hobbies & Interests", None, "Siles Press", 2, "F-08"),
    ("HI009", "The Creative Act: A Way of Being", "Rick Rubin", "Hobbies & Interests", None, "Penguin Press", 2, "F-09"),
    ("HI010", "The Joy of Painting", "Bob Ross", "Hobbies & Interests", None, "Random House", 2, "F-10"),
]

success = 0
failed = []

print("\nADDING 60-BOOK SMART LIBRARY CATALOGUE\n")

for item in books:
    book_id, title, author, category, isbn, publisher, copies, shelf = item

    book = {
        "book_id": book_id,
        "title": title,
        "author": author,
        "category": category,
        "isbn": isbn,
        "publisher": publisher,
        "total_copies": copies,
        "shelf_location": shelf
    }

    if add_book_to_db(book):
        success += 1
        print(f"ADDED: {book_id} - {title}")
    else:
        failed.append(book_id)
        print(f"FAILED: {book_id} - {title}")

print("\n================================")
print("CATALOGUE INSERTION SUMMARY")
print("================================")
print("Total planned:", len(books))
print("Successfully added:", success)
print("Failed:", len(failed))
print("Failed IDs:", failed)

if success == 60:
    print("\nSUCCESS: All 60 catalogue books added!")
else:
    print("\nWARNING: Some books were not added. Check the failed IDs.")
