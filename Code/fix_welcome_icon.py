from pathlib import Path

path = Path("templates/member_portal.html")
source = path.read_text(encoding="utf-8")
source = source.replace(r'content: "\\1F4DA";', r'content: "\1F4DA";')
path.write_text(source, encoding="utf-8")
print("SUCCESS: Welcome icon CSS corrected.")
