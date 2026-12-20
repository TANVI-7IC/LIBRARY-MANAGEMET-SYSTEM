from pathlib import Path
import shutil

path = Path("templates/member_portal.html")
source = path.read_text(encoding="utf-8")

backup = path.with_name("member_portal_before_display_polish.html")
shutil.copy2(path, backup)

replacements = [
    ('content: "??";', 'content: "\\\\1F4DA";'),
    ('<div class="brand-icon">??</div>', '<div class="brand-icon">&#128218;</div>'),
    ('Logout ?', 'Logout'),
    ('activity and membership details ? all in one place.',
     'activity and membership details &mdash; all in one place.'),
    ('<div class="card-icon">??</div>', '<div class="card-icon">&#128218;</div>', 1),
    ('<div class="card-icon">??</div>', '<div class="card-icon">&#128221;</div>', 1),
    ('<div class="card-icon">??</div>', '<div class="card-icon">&#128230;</div>', 1),
    ('<div class="card-icon">?</div>', '<div class="card-icon">&#8377;</div>'),
    ('<div class="number">?{{ "%.2f"|format(data.total_outstanding_fine) }}</div>',
     '<div class="number">&#8377;{{ "%.2f"|format(data.total_outstanding_fine) }}</div>'),
    ('{{ book.available_copies }} cop(y/ies) available',
     "{{ book.available_copies }} {{ 'copy' if book.available_copies == 1 else 'copies' }} available"),
    ('<td>?{{ "%.2f"|format(item.outstanding_fine) }}</td>',
     '<td>&#8377;{{ "%.2f"|format(item.outstanding_fine) }}</td>')
]

for entry in replacements:
    old, new = entry[0], entry[1]
    count = entry[2] if len(entry) == 3 else -1

    if count == -1:
        if old not in source:
            print("NOT FOUND:", old)
        else:
            source = source.replace(old, new)
    else:
        if old not in source:
            print("NOT FOUND:", old)
        else:
            source = source.replace(old, new, count)

path.write_text(source, encoding="utf-8")

print("SUCCESS: Member portal display updated.")
print("Backup created:", backup)
