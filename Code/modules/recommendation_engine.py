import math
import re
from collections import Counter, defaultdict
from datetime import datetime

from modules.database_management import _read_library_settings

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "guide",
    "how", "in", "into", "is", "it", "of", "on", "or", "the", "to", "with",
    "your", "you", "new", "complete", "book", "books", "modern", "introduction",
}

DEFAULT_WEIGHTS = (0.60, 0.25, 0.15)


def _tokenize(text):
    if not text:
        return []
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [tok for tok in tokens if len(tok) > 1 and tok not in STOPWORDS]


def _book_tokens(book):
    """Extract weighted metadata tokens from title, author, category, subjects, tags, description."""
    weighted = []
    weighted.extend(_tokenize(book.get("title", "")) * 2)
    weighted.extend(_tokenize(book.get("subjects", "")) * 3)
    weighted.extend(_tokenize(book.get("tags", "")) * 3)
    weighted.extend(_tokenize(book.get("category", "")) * 2)
    weighted.extend(_tokenize(book.get("author", "")) * 2)
    weighted.extend(_tokenize(book.get("description", "")))
    return weighted


def _parse_iso_datetime(value):
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def _recency_weight(timestamp_str, now_dt, half_life_days=30.0):
    dt = _parse_iso_datetime(timestamp_str)
    if dt is None:
        return 0.5
    age_days = max((now_dt - dt).total_seconds() / 86400.0, 0.0)
    decay = 0.5 ** (age_days / half_life_days)
    return max(min(decay, 1.0), 0.15)


def _load_ranking_weights(connection):
    settings = _read_library_settings(connection)
    try:
        w_personal = float(settings.get("rec_weight_personal", DEFAULT_WEIGHTS[0]))
        w_related = float(settings.get("rec_weight_related", DEFAULT_WEIGHTS[1]))
        w_discovery = float(settings.get("rec_weight_discovery", DEFAULT_WEIGHTS[2]))
        total = w_personal + w_related + w_discovery
        if total <= 0 or min(w_personal, w_related, w_discovery) < 0:
            return DEFAULT_WEIGHTS
        return (w_personal / total, w_related / total, w_discovery / total)
    except (ValueError, TypeError):
        return DEFAULT_WEIGHTS


def _build_tfidf_vectors(books):
    """Build normalized TF-IDF vectors for all books in the collection."""
    doc_freq = Counter()
    book_tf = {}

    for book in books:
        tokens = _book_tokens(book)
        counts = Counter(tokens)
        book_tf[book["book_id"]] = counts
        for term in counts.keys():
            doc_freq[term] += 1

    num_docs = max(len(books), 1)
    vectors = {}
    for book_id, counts in book_tf.items():
        vec = {}
        norm_sq = 0.0
        for term, tf in counts.items():
            idf = math.log((num_docs + 1) / (doc_freq[term] + 1)) + 1.0
            weight = tf * idf
            vec[term] = weight
            norm_sq += weight * weight
        norm = math.sqrt(norm_sq) or 1.0
        vectors[book_id] = {t: w / norm for t, w in vec.items()}
    return vectors


def _cosine_sim(vec_a, vec_b):
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    return sum(val * vec_b[term] for term, val in vec_a.items() if term in vec_b)


def build_member_interest_profile(connection, member_id, books_by_id, now_dt=None):
    """Build a dynamic, recency-weighted interest profile strictly for one member."""

    now_dt = now_dt or datetime.now()

    tx_rows = connection.execute(
        """
        SELECT book_id, issue_date, status
        FROM transactions
        WHERE member_id = ?
        """,
        (member_id,),
    ).fetchall()

    res_rows = connection.execute(
        """
        SELECT book_id, reservation_date, status
        FROM reservations
        WHERE member_id = ?
        """,
        (member_id,),
    ).fetchall()

    activity_rows = connection.execute(
        """
        SELECT activity_type, book_id, search_query, category, created_at
        FROM member_activity
        WHERE member_id = ?
        ORDER BY activity_id DESC
        """,
        (member_id,),
    ).fetchall()

    dismissed_rows = connection.execute(
        """
        SELECT book_id, dismiss_count
        FROM recommendation_dismissals
        WHERE member_id = ?
        """,
        (member_id,),
    ).fetchall()

    category_scores = defaultdict(float)
    borrowed_category_scores = defaultdict(float)
    browsed_category_scores = defaultdict(float)
    author_scores = defaultdict(float)
    keyword_scores = defaultdict(float)

    borrowed_books = []
    borrowed_book_ids = set()
    active_reserved_book_ids = set()
    viewed_books = {}
    recent_searches = []
    dismissed_book_ids = {
        row["book_id"] for row in dismissed_rows if (row["dismiss_count"] or 0) >= 1
    }

    # 1. Borrowing history (strongest signal: 4.0 * recency)
    for row in tx_rows:
        bid = row["book_id"]
        borrowed_book_ids.add(bid)
        book = books_by_id.get(bid)
        if not book:
            continue
        w = 4.0 * _recency_weight(row["issue_date"], now_dt)
        borrowed_books.append((book, w))
        cat = (book.get("category") or "").strip()
        auth = (book.get("author") or "").strip()
        if cat:
            category_scores[cat] += w
            borrowed_category_scores[cat] += w
        if auth:
            author_scores[auth] += w
        for tok in _tokenize(
            f"{book.get('title', '')} {book.get('subjects', '')} {book.get('tags', '')}"
        ):
            keyword_scores[tok] += w * 0.5

    # 2. Reservations (medium-strong signal: 2.5 * recency; Waiting/Ready excluded from recs)
    for row in res_rows:
        bid = row["book_id"]
        if row["status"] in ("Waiting", "Ready"):
            active_reserved_book_ids.add(bid)
        if row["status"] == "Cancelled":
            continue
        book = books_by_id.get(bid)
        if not book:
            continue
        w = 2.5 * _recency_weight(row["reservation_date"], now_dt)
        cat = (book.get("category") or "").strip()
        auth = (book.get("author") or "").strip()
        if cat:
            category_scores[cat] += w
        if auth:
            author_scores[auth] += w

    # 3. Private browsing & search history (never treated as borrowed!)
    view_counts = Counter()
    for row in activity_rows:
        atype = row["activity_type"]
        recency = _recency_weight(row["created_at"], now_dt)

        if atype == "book_view" and row["book_id"]:
            bid = row["book_id"]
            view_counts[bid] += 1
            # Diminishing return after 3 views; still lower than borrowing (4.0)
            view_weight = (1.0 if view_counts[bid] <= 3 else 0.35) * recency
            viewed_books[bid] = viewed_books.get(bid, 0.0) + view_weight
            book = books_by_id.get(bid)
            if book:
                cat = (book.get("category") or "").strip()
                auth = (book.get("author") or "").strip()
                if cat:
                    category_scores[cat] += view_weight
                    browsed_category_scores[cat] += view_weight
                if auth:
                    author_scores[auth] += view_weight * 0.75
                for tok in _tokenize(
                    f"{book.get('title', '')} {book.get('subjects', '')} {book.get('tags', '')}"
                ):
                    keyword_scores[tok] += view_weight * 0.4

        elif atype == "search" and row["search_query"]:
            query = row["search_query"].strip()
            search_weight = 1.5 * recency
            if len(recent_searches) < 10:
                recent_searches.append((query, search_weight))
            for tok in _tokenize(query):
                keyword_scores[tok] += search_weight
            # Match search against categories
            q_lower = query.lower()
            for cat in {
                (b.get("category") or "").strip()
                for b in books_by_id.values()
                if (b.get("category") or "").strip()
            }:
                if q_lower in cat.lower() or any(
                    tok in cat.lower() for tok in _tokenize(query)
                ):
                    category_scores[cat] += search_weight * 0.8
                    browsed_category_scores[cat] += search_weight * 0.8

    has_borrowing = bool(borrowed_books)
    has_browsing = bool(viewed_books or recent_searches)

    return {
        "member_id": member_id,
        "category_scores": dict(category_scores),
        "borrowed_category_scores": dict(borrowed_category_scores),
        "browsed_category_scores": dict(browsed_category_scores),
        "author_scores": dict(author_scores),
        "keyword_scores": dict(keyword_scores),
        "borrowed_books": borrowed_books,
        "borrowed_book_ids": borrowed_book_ids,
        "active_reserved_book_ids": active_reserved_book_ids,
        "viewed_books": viewed_books,
        "recent_searches": recent_searches,
        "dismissed_book_ids": dismissed_book_ids,
        "has_borrowing_history": has_borrowing,
        "has_browsing_history": has_browsing,
        "is_cold_start": not (has_borrowing or has_browsing or category_scores),
    }


def _compute_collaborative_scores(connection, member_id, borrowed_book_ids):
    """Identify similar readers only when sufficient shared borrowing exists."""
    if not borrowed_book_ids:
        return {}, {}

    rows = connection.execute(
        """
        SELECT DISTINCT t.member_id, t.book_id, b.category
        FROM transactions t
        JOIN books b ON b.book_id = t.book_id
        WHERE t.member_id != ?
        """,
        (member_id,),
    ).fetchall()

    peer_books = defaultdict(set)
    peer_categories = defaultdict(Counter)
    for row in rows:
        peer_books[row["member_id"]].add(row["book_id"])
        if row["category"]:
            peer_categories[row["member_id"]][row["category"]] += 1

    book_cf_scores = defaultdict(float)
    book_cf_context = {}

    for peer_id, their_books in peer_books.items():
        if len(their_books) < 2:
            continue
        overlap = borrowed_book_ids & their_books
        if not overlap:
            continue
        union_size = len(borrowed_book_ids | their_books)
        jaccard = len(overlap) / union_size
        # Require either >=2 shared books or meaningful Jaccard overlap (>=0.25)
        if len(overlap) < 2 and jaccard < 0.25:
            continue

        for bid in their_books - borrowed_book_ids:
            book_cf_scores[bid] += jaccard * len(overlap)
            if bid not in book_cf_context and peer_categories[peer_id]:
                top_cat = peer_categories[peer_id].most_common(1)[0][0]
                book_cf_context[bid] = top_cat

    max_cf = max(book_cf_scores.values(), default=0.0)
    if max_cf > 0:
        for bid in book_cf_scores:
            book_cf_scores[bid] = book_cf_scores[bid] / max_cf

    return dict(book_cf_scores), book_cf_context


def _select_diverse(items, limit=4, max_per_category=2, used_ids=None):
    """Select top items while limiting single-category dominance and deduplicating."""
    used_ids = used_ids if used_ids is not None else set()
    selected = []
    cat_counts = Counter()

    for item in items:
        if item["book_id"] in used_ids:
            continue
        cat = item.get("category") or "Uncategorized"
        if cat_counts[cat] >= max_per_category:
            continue
        selected.append(item)
        used_ids.add(item["book_id"])
        cat_counts[cat] += 1
        if len(selected) >= limit:
            break

    return selected


def _make_card(book, score, reason, label, matched_signal=None):
    cover = (book.get("cover_image") or book.get("cover_url") or "").strip()
    return {
        "book_id": book["book_id"],
        "title": book["title"],
        "author": book["author"],
        "category": book.get("category") or "Uncategorized",
        "available_copies": book["available_copies"],
        "total_copies": book["total_copies"],
        "cover_url": cover,
        "cover_image": cover,
        "description": book.get("description") or "",
        "recommendation_reason": reason,
        "relevance_score": round(score, 2),
        "relevance_label": label,
        "matched_signal": matched_signal,
    }


def generate_member_recommendations(connection, member_id, now_dt=None):
    """Compute hybrid multi-section recommendations for a member."""

    now_dt = now_dt or datetime.now()
    w_personal, w_related, w_discovery = _load_ranking_weights(connection)

    all_books_rows = connection.execute(
        """
        SELECT
            b.*,
            COUNT(t.transaction_id) AS popularity
        FROM books b
        LEFT JOIN transactions t ON b.book_id = t.book_id
        GROUP BY b.book_id
        """
    ).fetchall()

    books = [dict(row) for row in all_books_rows]
    books_by_id = {b["book_id"]: b for b in books}

    profile = build_member_interest_profile(connection, member_id, books_by_id, now_dt)
    tfidf_vectors = _build_tfidf_vectors(books)
    cf_scores, cf_context = _compute_collaborative_scores(
        connection, member_id, profile["borrowed_book_ids"]
    )

    excluded_ids = (
        profile["borrowed_book_ids"]
        | profile["active_reserved_book_ids"]
        | profile["dismissed_book_ids"]
    )

    max_cat = max(profile["category_scores"].values(), default=0.0) or 1.0
    max_auth = max(profile["author_scores"].values(), default=0.0) or 1.0
    max_kw = max(profile["keyword_scores"].values(), default=0.0) or 1.0
    max_pop = max((math.log1p(b["popularity"]) for b in books), default=0.0) or 1.0

    candidates = [b for b in books if b["book_id"] not in excluded_ids]

    scored_entries = []
    for book in candidates:
        bid = book["book_id"]
        cat = (book.get("category") or "").strip()
        auth = (book.get("author") or "").strip()
        book_vec = tfidf_vectors.get(bid, {})
        book_text_lower = (
            f"{book.get('title', '')} {book.get('author', '')} "
            f"{cat} {book.get('subjects', '')} {book.get('tags', '')} "
            f"{book.get('description', '')}"
        ).lower()
        book_toks = set(_tokenize(book_text_lower))

        # 1. Personal interest score
        cat_aff = profile["category_scores"].get(cat, 0.0) / max_cat
        auth_aff = profile["author_scores"].get(auth, 0.0) / max_auth

        matched_search_query = None
        best_search_match = 0.0
        for query, s_weight in profile["recent_searches"]:
            q_toks = set(_tokenize(query))
            if query.lower() in book_text_lower or (q_toks and q_toks & book_toks):
                overlap_ratio = (
                    len(q_toks & book_toks) / len(q_toks) if q_toks else 1.0
                )
                score_q = min(1.0, overlap_ratio * (s_weight / 1.5))
                if score_q > best_search_match:
                    best_search_match = score_q
                    matched_search_query = query

        kw_aff = 0.0
        if profile["keyword_scores"] and book_toks:
            kw_sum = sum(profile["keyword_scores"].get(t, 0.0) for t in book_toks)
            kw_aff = min(kw_sum / (max_kw * 2.5), 1.0)

        direct_view_aff = min(profile["viewed_books"].get(bid, 0.0) / 2.0, 0.5)
        personal_score = min(
            1.0,
            0.45 * cat_aff + 0.25 * auth_aff + 0.20 * kw_aff + 0.10 * direct_view_aff,
        )

        # 2. Related-topic & content-based score
        best_borrow_sim = 0.0
        best_borrow_book = None
        for b_book, _ in profile["borrowed_books"]:
            sim = _cosine_sim(book_vec, tfidf_vectors.get(b_book["book_id"], {}))
            if sim > best_borrow_sim:
                best_borrow_sim = sim
                best_borrow_book = b_book

        best_view_sim = 0.0
        best_view_book = None
        for v_bid in profile["viewed_books"]:
            if v_bid == bid or v_bid not in tfidf_vectors:
                continue
            sim = _cosine_sim(book_vec, tfidf_vectors[v_bid])
            if sim > best_view_sim:
                best_view_sim = sim
                best_view_book = books_by_id.get(v_bid)

        cf_score = cf_scores.get(bid, 0.0)
        related_score = min(
            1.0, max(best_borrow_sim, best_view_sim * 0.85, cf_score * 0.95)
        )

        # 3. Discovery & diversity score
        pop_norm = math.log1p(book["popularity"]) / max_pop
        novelty = 1.0 if cat not in profile["borrowed_category_scores"] else 0.30
        discovery_score = 0.65 * novelty + 0.35 * pop_norm

        hybrid_score = (
            w_personal * personal_score
            + w_related * related_score
            + w_discovery * discovery_score
        )
        # Small availability preference for immediate borrowing
        if book["available_copies"] > 0:
            hybrid_score += 0.05

        scored_entries.append(
            {
                "book": book,
                "hybrid_score": hybrid_score,
                "personal_score": personal_score,
                "related_score": related_score,
                "discovery_score": discovery_score,
                "pop_norm": pop_norm,
                "matched_search_query": matched_search_query,
                "best_search_match": best_search_match,
                "best_borrow_sim": best_borrow_sim,
                "best_borrow_book": best_borrow_book,
                "best_view_sim": best_view_sim,
                "best_view_book": best_view_book,
                "cf_score": cf_score,
                "cf_category": cf_context.get(bid),
                "cat_browsed_score": profile["browsed_category_scores"].get(cat, 0.0),
                "cat_borrowed_score": profile["borrowed_category_scores"].get(cat, 0.0),
                "direct_view_score": profile["viewed_books"].get(bid, 0.0),
            }
        )

    used_ids = set()
    avail_entries = [e for e in scored_entries if e["book"]["available_copies"] > 0]
    avail_entries.sort(
        key=lambda e: (
            -e["hybrid_score"],
            -e["book"]["popularity"],
            -e["book"]["available_copies"],
            e["book"]["title"].lower(),
        )
    )

    # --------------------------------------------------
    # SECTION 1 (Pass 1: reserve top 2 overall picks)
    # --------------------------------------------------
    rec_for_you_candidates = []
    for e in avail_entries:
        b = e["book"]
        cat = b.get("category") or "this category"
        if profile["is_cold_start"]:
            reason = (
                "Popular among library members."
                if b["popularity"] > 0
                else "Explore something new."
            )
            label = "Reader Favorite" if b["popularity"] > 0 else "New Discovery"
        elif e["matched_search_query"]:
            reason = f"You recently searched for '{e['matched_search_query']}'."
            label = "Strong Match"
        elif e["best_borrow_book"] and e["best_borrow_sim"] >= 0.15:
            reason = (
                f"Similar to '{e['best_borrow_book']['title']}' that you previously borrowed."
            )
            label = "Strong Match"
        elif e["cat_browsed_score"] > 0:
            reason = f"Recommended because you frequently explore {cat} books."
            label = "Strong Match"
        elif e["cat_borrowed_score"] > 0:
            reason = f"Based on your borrowing history in {cat}."
            label = "Strong Match"
        elif e["cf_score"] > 0 and e["cf_category"]:
            reason = f"Readers interested in {e['cf_category']} also explore this book."
            label = "Reader Favorite"
        else:
            reason = (
                "Popular among library members."
                if b["popularity"] > 0
                else "Explore something new."
            )
            label = "Reader Favorite" if b["popularity"] > 0 else "New Discovery"

        rec_for_you_candidates.append(_make_card(b, e["hybrid_score"], reason, label))

    initial_rec_limit = 4 if profile["is_cold_start"] else 2
    section_recommended = _select_diverse(
        rec_for_you_candidates, limit=initial_rec_limit, max_per_category=2, used_ids=used_ids
    )

    # --------------------------------------------------
    # SECTION 2: Based on Your Browsing History
    # --------------------------------------------------
    section_browsing = []
    if profile["has_browsing_history"]:
        browsing_candidates = []
        for e in avail_entries:
            b = e["book"]
            cat = b.get("category") or "this topic"
            signal_strength = (
                e["best_search_match"] * 1.4
                + e["cat_browsed_score"] * 0.4
                + e["best_view_sim"] * 0.8
                + e["direct_view_score"] * 0.3
            )
            if signal_strength <= 0:
                continue

            if e["matched_search_query"]:
                reason = f"You recently searched for '{e['matched_search_query']}'."
            elif e["cat_browsed_score"] > 0:
                reason = f"Recommended because you frequently explore {cat} books."
            elif e["best_view_book"]:
                reason = f"Related to '{e['best_view_book']['title']}' that you viewed."
            else:
                reason = f"Matches your recent browsing in {cat}."

            browsing_candidates.append(
                _make_card(b, signal_strength, reason, "Browsing Match")
            )

        browsing_candidates.sort(
            key=lambda c: (-c["relevance_score"], c["title"].lower())
        )
        section_browsing = _select_diverse(
            browsing_candidates, limit=3, max_per_category=2, used_ids=used_ids
        )

    # --------------------------------------------------
    # SECTION 3: Similar to Books You Borrowed
    # --------------------------------------------------
    section_similar_borrowed = []
    if profile["has_borrowing_history"]:
        similar_candidates = []
        for e in avail_entries:
            if e["best_borrow_sim"] <= 0.05 or not e["best_borrow_book"]:
                continue
            b = e["book"]
            ref = e["best_borrow_book"]
            cat = b.get("category") or "related topics"
            reason = f"Similar to '{ref['title']}' in {cat} that you previously borrowed."
            similar_candidates.append(
                _make_card(b, e["best_borrow_sim"], reason, "Similar Read")
            )

        similar_candidates.sort(
            key=lambda c: (-c["relevance_score"], c["title"].lower())
        )
        section_similar_borrowed = _select_diverse(
            similar_candidates, limit=3, max_per_category=2, used_ids=used_ids
        )

    # --------------------------------------------------
    # SECTION 4: Popular Among Similar Readers (CF)
    # --------------------------------------------------
    section_similar_readers = []
    if cf_scores:
        cf_candidates = []
        for e in avail_entries:
            if e["cf_score"] <= 0:
                continue
            b = e["book"]
            ctx = e["cf_category"] or (b.get("category") or "similar topics")
            reason = f"Readers interested in {ctx} also explore this book."
            cf_candidates.append(
                _make_card(b, e["cf_score"], reason, "Reader Favorite")
            )

        cf_candidates.sort(key=lambda c: (-c["relevance_score"], c["title"].lower()))
        section_similar_readers = _select_diverse(
            cf_candidates, limit=3, max_per_category=2, used_ids=used_ids
        )

    # --------------------------------------------------
    # SECTION 1 (Pass 2: top up Recommended for You to 4)
    # --------------------------------------------------
    if len(section_recommended) < 4:
        rec_cat_counts = Counter(c["category"] for c in section_recommended)
        for card in rec_for_you_candidates:
            if card["book_id"] in used_ids:
                continue
            if rec_cat_counts[card["category"]] >= 2:
                continue
            section_recommended.append(card)
            used_ids.add(card["book_id"])
            rec_cat_counts[card["category"]] += 1
            if len(section_recommended) >= 4:
                break

    # --------------------------------------------------
    # SECTION 5: Explore Related Topics
    # --------------------------------------------------
    section_related_topics = []
    if profile["category_scores"]:
        top_interest_cat = max(
            profile["category_scores"].items(), key=lambda item: item[1]
        )[0]
        related_candidates = []
        for e in avail_entries:
            b = e["book"]
            cat = b.get("category") or "Uncategorized"
            if cat == top_interest_cat and e["related_score"] <= 0:
                continue
            rel_val = max(e["related_score"], e["personal_score"] * 0.7)
            if rel_val <= 0.05:
                continue
            reason = (
                f"Explore a topic related to your interest in {top_interest_cat}."
                if cat != top_interest_cat
                else f"Connected to your interest in {top_interest_cat}."
            )
            related_candidates.append(
                _make_card(b, rel_val, reason, "Related Topic")
            )

        related_candidates.sort(
            key=lambda c: (-c["relevance_score"], c["title"].lower())
        )
        section_related_topics = _select_diverse(
            related_candidates, limit=4, max_per_category=2, used_ids=used_ids
        )

    # --------------------------------------------------
    # SECTION 6: Discover Something New (includes unavailable for reservation)
    # --------------------------------------------------
    discovery_pool = sorted(
        scored_entries,
        key=lambda e: (
            e["book"].get("category") in profile["borrowed_category_scores"],
            -e["discovery_score"],
            -(1 if e["book"]["available_copies"] > 0 else 0),
            -e["book"]["popularity"],
            e["book"]["title"].lower(),
        ),
    )
    discovery_candidates = []
    for e in discovery_pool:
        b = e["book"]
        if b["popularity"] > 0 and profile["is_cold_start"]:
            reason = "Popular among library members."
        elif profile["category_scores"]:
            top_cat = max(profile["category_scores"].items(), key=lambda x: x[1])[0]
            if (b.get("category") or "") != top_cat:
                reason = f"Explore something new in {b.get('category') or 'our collection'}."
            else:
                reason = "Explore something new."
        else:
            reason = "Explore something new."

        discovery_candidates.append(
            _make_card(b, e["discovery_score"], reason, "New Discovery")
        )

    section_discover_new = _select_diverse(
        discovery_candidates, limit=4, max_per_category=1, used_ids=used_ids
    )

    sections = {
        "recommended_for_you": section_recommended,
        "browsing_based": section_browsing,
        "similar_to_borrowed": section_similar_borrowed,
        "similar_readers": section_similar_readers,
        "related_topics": section_related_topics,
        "discover_new": section_discover_new,
    }

    # Backwards-compatible flat list (top 6 from recommended_for_you + other sections)
    flat_recommendations = list(section_recommended)
    for key in (
        "browsing_based",
        "similar_to_borrowed",
        "similar_readers",
        "related_topics",
        "discover_new",
    ):
        for card in sections[key]:
            if len(flat_recommendations) >= 6:
                break
            flat_recommendations.append(card)
        if len(flat_recommendations) >= 6:
            break

    return {
        "recommendations": flat_recommendations[:6],
        "sections": sections,
        "interest_profile": {
            "is_cold_start": profile["is_cold_start"],
            "has_browsing_history": profile["has_browsing_history"],
            "has_borrowing_history": profile["has_borrowing_history"],
            "top_categories": sorted(
                profile["category_scores"].items(), key=lambda x: -x[1]
            )[:5],
            "recent_searches": [q for q, _ in profile["recent_searches"][:5]],
            "weights": {
                "personal": round(w_personal, 2),
                "related": round(w_related, 2),
                "discovery": round(w_discovery, 2),
            },
        },
    }
