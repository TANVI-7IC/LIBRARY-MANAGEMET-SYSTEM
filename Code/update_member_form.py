from pathlib import Path

path = Path("templates/members.html")
content = path.read_text(encoding="utf-8")

content = content.replace(
    '<label>Membership Validity (Days)</label>',
    '<label>Membership Validity (Months)</label>'
)

content = content.replace(
    '''        <div class="form-group">
            <label>Expiry Date</label>
            <input type="date" name="expiry_date" required>
        </div>

''',
    ''
)

content = content.replace(
    '<th>Validity (Days)</th>',
    '<th>Validity (Months)</th>'
)

path.write_text(content, encoding="utf-8")
print("SUCCESS: Member form updated.")
