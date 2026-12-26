import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
CODE_DIR = ROOT_DIR / "Code"
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

os.environ["DISABLE_SCHEDULER"] = "true"

import modules.database_management as dm  # noqa: E402
from modules.authentication_management import (  # noqa: E402
    register_member_user,
    setup_first_admin,
)
import app as flask_app  # noqa: E402


@pytest.fixture()
def rec_env(tmp_path, monkeypatch):
    db_file = tmp_path / "test_rec.db"
    monkeypatch.setattr(dm, "DB_FOLDER", str(tmp_path))
    monkeypatch.setattr(dm, "DB_PATH", str(db_file))
    assert dm.initialize_database() is True
    assert setup_first_admin("admin", "AdminPass123")[0]

    today = datetime.now().date()
    catalog = [
        ("PY01", "Python Crash Course", "Eric Matthes", "Programming", 3, "Beginner python programming hands on projects", "python,coding", "python,basics", ""),
        ("PY02", "Fluent Python", "Luciano Ramalho", "Programming", 2, "Deep dive into python data model and concurrency", "python,software", "python,advanced", ""),
        ("PY03", "Python Data Science Handbook", "Jake VanderPlas", "Data Science", 2, "Python tools for machine learning and analytics", "python,data science,machine learning", "python,ml", ""),
        ("ML01", "Hands-On Machine Learning", "Aurelien Geron", "Data Science", 2, "Machine learning with scikit-learn and neural networks", "machine learning,ai", "ml,python", ""),
        ("ML02", "Deep Learning Foundations", "Ian Goodfellow", "Data Science", 1, "Neural networks and deep learning theory", "machine learning,deep learning", "ai,dl", ""),
        ("FI01", "Pride and Prejudice", "Jane Austen", "Fiction", 2, "Classic romantic novel of manners", "fiction,classic", "literature,novel", ""),
        ("FI02", "Sense and Sensibility", "Jane Austen", "Fiction", 2, "Classic Georgian era novel", "fiction,classic", "literature,austen", ""),
        ("FI03", "1984", "George Orwell", "Fiction", 2, "Dystopian political fiction", "fiction,dystopia", "novel,orwell", ""),
        ("SC01", "Cosmos", "Carl Sagan", "Science", 2, "Astronomy and the universe", "science,astronomy", "space,physics", ""),
        ("HI01", "Sapiens", "Yuval Harari", "History", 2, "Brief history of humankind", "history,civilization", "humanity,culture", ""),
        ("HB01", "The Food Lab", "Kenji Lopez-Alt", "Hobbies", 2, "Science of home cooking", "cooking,hobbies", "food,recipes", ""),
    ]

    for bid, title, author, cat, copies, desc, subj, tags, cover in catalog:
        assert dm.add_book_to_db(
            {
                "book_id": bid,
                "title": title,
                "author": author,
                "category": cat,
                "total_copies": str(copies),
                "description": desc,
                "subjects": subj,
                "tags": tags,
                "cover_url": cover,
            }
        )

    for mid, name in [
        ("M_TECH", "Tech Reader"),
        ("M_FICTION", "Fiction Reader"),
        ("M_PEER", "Peer Tech Reader"),
        ("M_NEW", "Brand New Member"),
    ]:
        assert dm.add_member_to_db(
            {
                "member_id": mid,
                "name": name,
                "email": f"{mid.lower()}@example.com",
                "category": "Student",
                "registration_date": today.isoformat(),
                "validity": "180",
                "expiry_date": (today + timedelta(days=180)).isoformat(),
                "status": "Active",
            }
        )
        assert register_member_user(mid, "MemberPass123")[0]

    flask_app.app.config["TESTING"] = True
    return today


def _all_section_book_ids(portal_data):
    ids = []
    for sec_books in portal_data["recommendation_sections"].values():
        for b in sec_books:
            ids.append(b["book_id"])
    return ids


def test_cold_start_and_empty_browsing_history(rec_env):
    data = dm.get_member_portal_data("M_NEW")
    assert data["interest_profile"]["is_cold_start"] is True
    assert data["interest_profile"]["has_browsing_history"] is False
    assert data["interest_profile"]["has_borrowing_history"] is False

    sections = data["recommendation_sections"]
    assert len(sections["recommended_for_you"]) > 0
    assert sections["browsing_based"] == []
    assert sections["similar_to_borrowed"] == []
    assert sections["similar_readers"] == []

    # Diversity: no category dominates Recommended for You
    cats = [b["category"] for b in sections["recommended_for_you"]]
    assert len(set(cats)) >= 2

    # Honest explanations, never generic placeholder
    for card in sections["recommended_for_you"]:
        assert "suggested pick from our collection" not in card["recommendation_reason"].lower()
        assert card["recommendation_reason"] in (
            "Popular among library members.",
            "Explore something new.",
        )


def test_personalized_differs_between_members_and_privacy(rec_env):
    due = (rec_env + timedelta(days=10)).isoformat()
    # Tech member borrows PY01 and searches machine learning
    dm.issue_book_to_db("PY01", "M_TECH", due)
    dm.record_member_activity("M_TECH", "search", search_query="machine learning")
    dm.record_member_activity("M_TECH", "book_view", book_id="ML01")

    # Fiction member borrows FI01 and views FI03
    dm.issue_book_to_db("FI01", "M_FICTION", due)
    dm.record_member_activity("M_FICTION", "book_view", book_id="FI03")

    tech_data = dm.get_member_portal_data("M_TECH")
    fic_data = dm.get_member_portal_data("M_FICTION")
    new_data = dm.get_member_portal_data("M_NEW")

    tech_top = [b["book_id"] for b in tech_data["recommendation_sections"]["recommended_for_you"]]
    fic_top = [b["book_id"] for b in fic_data["recommendation_sections"]["recommended_for_you"]]
    assert tech_top != fic_top
    assert any(bid in ("PY02", "PY03", "ML01") for bid in tech_top)
    assert any(bid in ("FI02", "FI03") for bid in fic_top)

    # Privacy: M_NEW must never see M_TECH's search/browsing history
    assert new_data["interest_profile"]["recent_searches"] == []
    assert new_data["recommendation_sections"]["browsing_based"] == []


def test_browsing_not_treated_as_borrowed_and_explanations(rec_env):
    dm.record_member_activity("M_NEW", "book_view", book_id="PY01")
    dm.record_member_activity("M_NEW", "search", search_query="Python")
    dm.record_member_activity("M_NEW", "search", search_query="Python")

    data = dm.get_member_portal_data("M_NEW")
    assert data["interest_profile"]["has_browsing_history"] is True
    assert data["interest_profile"]["has_borrowing_history"] is False
    # Viewing a book MUST NOT populate Similar to Books You Borrowed
    assert data["recommendation_sections"]["similar_to_borrowed"] == []
    assert len(data["recommendation_sections"]["browsing_based"]) > 0

    browsing_reasons = " ".join(
        b["recommendation_reason"].lower()
        for b in data["recommendation_sections"]["browsing_based"]
    )
    assert "python" in browsing_reasons or "explore" in browsing_reasons


def test_borrowing_outweighs_single_view_and_recency(rec_env):
    due = (rec_env + timedelta(days=10)).isoformat()
    # Borrowed Programming book (stronger than 1 Fiction view)
    dm.issue_book_to_db("PY01", "M_TECH", due)
    dm.record_member_activity("M_TECH", "book_view", book_id="FI01")

    data = dm.get_member_portal_data("M_TECH")
    top_cats = dict(data["interest_profile"]["top_categories"])
    assert top_cats["Programming"] > top_cats["Fiction"]
    assert len(data["recommendation_sections"]["similar_to_borrowed"]) > 0
    # Borrowed book itself excluded from recommendations
    assert "PY01" not in _all_section_book_ids(data)


def test_collaborative_filtering_threshold_and_activation(rec_env):
    due = (rec_env + timedelta(days=10)).isoformat()
    dm.issue_book_to_db("PY01", "M_TECH", due)
    dm.issue_book_to_db("ML01", "M_TECH", due)

    # Insufficient CF data initially
    before = dm.get_member_portal_data("M_TECH")
    assert before["recommendation_sections"]["similar_readers"] == []

    # Peer borrows PY01, ML01, and SC01 -> sufficient overlap triggers CF
    dm.issue_book_to_db("PY01", "M_PEER", due)
    dm.issue_book_to_db("ML01", "M_PEER", due)
    dm.issue_book_to_db("SC01", "M_PEER", due)

    after = dm.get_member_portal_data("M_TECH")
    cf_ids = [b["book_id"] for b in after["recommendation_sections"]["similar_readers"]]
    # SC01 or another peer-borrowed title appears if not already placed in earlier sections
    all_ids = _all_section_book_ids(after)
    assert "SC01" in all_ids
    if cf_ids:
        assert "also explore this book" in after["recommendation_sections"]["similar_readers"][0]["recommendation_reason"].lower()


def test_no_duplicates_availability_and_dismissal(rec_env):
    due = (rec_env + timedelta(days=10)).isoformat()
    # Make ML02 unavailable (0 available copies) by issuing its single copy to M_FICTION
    dm.issue_book_to_db("ML02", "M_FICTION", due)
    dm.issue_book_to_db("PY01", "M_TECH", due)
    dm.record_member_activity("M_TECH", "search", search_query="Data Science")

    data = dm.get_member_portal_data("M_TECH")
    all_ids = _all_section_book_ids(data)
    # Cross-section duplicate prevention
    assert len(all_ids) == len(set(all_ids))

    # Immediate sections only contain available_copies > 0
    for key in (
        "recommended_for_you",
        "browsing_based",
        "similar_to_borrowed",
        "similar_readers",
        "related_topics",
    ):
        for card in data["recommendation_sections"][key]:
            assert card["available_copies"] > 0

    # Unavailable book ML02 can appear in Discover Something New when in discovery pool
    # Dismissing a card hides it from all recommendation sections
    target_to_dismiss = data["recommendation_sections"]["recommended_for_you"][0]["book_id"]
    assert dm.record_recommendation_dismissal("M_TECH", target_to_dismiss) is True

    after_dismiss = dm.get_member_portal_data("M_TECH")
    assert target_to_dismiss not in _all_section_book_ids(after_dismiss)


def test_flask_member_portal_and_activity_routes(rec_env):
    client = flask_app.app.test_client()
    login_page = client.get("/login")
    csrf = re.search(
        r'name="csrf_token"\s+value="([^"]+)"', login_page.get_data(as_text=True)
    ).group(1)
    client.post(
        "/login",
        data={"csrf_token": csrf, "username": "M_NEW", "password": "MemberPass123"},
        follow_redirects=True,
    )

    # Search and view book detail as Member
    client.get("/books?keyword=Python")
    client.get("/book/PY01")

    portal = client.get("/member-portal")
    assert portal.status_code == 200
    html = portal.get_data(as_text=True)
    for heading in (
        "Recommended for You",
        "Based on Your Browsing History",
        "Similar to Books You Borrowed",
        "Popular Among Similar Readers",
        "Explore Related Topics",
        "Discover Something New",
    ):
        assert heading in html

    # Dismiss a card via POST
    portal_csrf = re.search(
        r'action="/recommendations/dismiss".*?name="csrf_token"\s+value="([^"]+)"',
        html,
        re.S,
    )
    book_match = re.search(
        r'action="/recommendations/dismiss".*?name="book_id"\s+value="([^"]+)"',
        html,
        re.S,
    )
    assert portal_csrf and book_match
    dismissed_id = book_match.group(1)
    resp = client.post(
        "/recommendations/dismiss",
        data={"csrf_token": portal_csrf.group(1), "book_id": dismissed_id},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert dismissed_id not in _all_section_book_ids(dm.get_member_portal_data("M_NEW"))
