from pathlib import Path
import shutil

path = Path("templates/member_portal.html")
backup = Path("templates/member_portal_before_recommendations.html")

content = path.read_text(encoding="utf-8")
shutil.copy2(path, backup)

css_marker = "        .profile-grid {"

css = """
        .recommendation-grid {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 17px;
        }

        .recommendation-card {
            background: white;
            border: 1px solid #e2e8f0;
            border-radius: 15px;
            padding: 21px;
            transition: .25s;
        }

        .recommendation-card:hover {
            transform: translateY(-5px);
            box-shadow: 0 12px 25px rgba(15,23,42,.08);
        }

        .recommendation-category {
            display: inline-block;
            background: #ccfbf1;
            color: #115e59;
            padding: 6px 10px;
            border-radius: 20px;
            font-size: 11px;
            font-weight: 700;
            margin-bottom: 13px;
        }

        .recommendation-card h3 {
            color: #172554;
            font-size: 17px;
            margin: 0 0 7px;
        }

        .recommendation-author {
            color: #64748b;
            font-size: 13px;
            margin-bottom: 14px;
        }

        .recommendation-reason {
            color: #475569;
            font-size: 12px;
            line-height: 1.5;
            min-height: 36px;
        }

        .recommendation-availability {
            margin-top: 15px;
            color: #166534;
            font-size: 12px;
            font-weight: 700;
        }

        @media (max-width: 900px) {
            .recommendation-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }

        @media (max-width: 600px) {
            .recommendation-grid {
                grid-template-columns: 1fr;
            }
        }

"""

if css_marker not in content:
    raise SystemExit("CSS insertion point not found. No changes made.")

if "recommendation-grid" in content:
    raise SystemExit("Recommendation styling already exists. No changes made.")

content = content.replace(css_marker, css + css_marker, 1)

html_marker = '''    <div class="section-heading">
        <h2>My Membership</h2>'''

html = '''    <div class="section-heading">
        <h2>Recommended for You</h2>
        <span>Discover your next favourite book</span>
    </div>

    <section class="recommendation-grid">
        {% if data.recommendations %}
            {% for book in data.recommendations %}
            <article class="recommendation-card">
                <span class="recommendation-category">
                    {{ book.category }}
                </span>

                <h3>{{ book.title }}</h3>

                <div class="recommendation-author">
                    By {{ book.author or 'Author not specified' }}
                </div>

                <div class="recommendation-reason">
                    {{ book.recommendation_reason }}
                </div>

                <div class="recommendation-availability">
                    {{ book.available_copies }} cop(y/ies) available
                </div>
            </article>
            {% endfor %}
        {% else %}
            <div class="panel empty">
                <span class="empty-icon">BOOKS</span>
                <strong>No recommendations available right now</strong>
                <p>Check back when more books become available.</p>
            </div>
        {% endif %}
    </section>

    <div class="section-heading">
        <h2>My Membership</h2>'''

if html_marker not in content:
    raise SystemExit("HTML insertion point not found. No changes made.")

content = content.replace(html_marker, html, 1)
path.write_text(content, encoding="utf-8")

print("SUCCESS: Recommendation cards added to member portal.")
print("Backup created:", backup)
