"""Transparent rule-based two-way Smart Exchange Matching engine for BookLoop."""

import re

from modules.database_management import connect_db


CONDITION_RANK = {
    "New": 5,
    "Like New": 4,
    "Very Good": 3,
    "Good": 2,
    "Acceptable": 1,
}

STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "on", "to", "for", "with", "by", "from", "edition", "vol"
}


def _norm_text(value):
    if not value:
        return ""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(value).lower())
    return " ".join(cleaned.split())


def _norm_isbn(value):
    if not value:
        return ""
    return re.sub(r"[^0-9xX]", "", str(value)).upper()


def _significant_tokens(value):
    tokens = [t for t in _norm_text(value).split() if len(t) > 1 and t not in STOPWORDS]
    return set(tokens)


def _condition_meets_preference(offered_condition, preferred_condition):
    if not preferred_condition:
        return True
    return CONDITION_RANK.get(offered_condition, 0) >= CONDITION_RANK.get(preferred_condition, 0)


def _score_offer_against_wishlist(listing, want):
    """Evaluate how strongly an offered listing satisfies a member's wishlist item using explicit rules."""
    reasons = []
    score = 0

    offer_isbn = _norm_isbn(listing["isbn"])
    want_isbn = _norm_isbn(want["wanted_isbn"])
    offer_title = _norm_text(listing["title"])
    want_title = _norm_text(want["wanted_title"])
    offer_author = _norm_text(listing["author"])
    want_author = _norm_text(want["wanted_author"])
    offer_cat = _norm_text(listing["category"])
    want_cat = _norm_text(want["wanted_category"])

    exact_book_match = False
    if offer_isbn and want_isbn and offer_isbn == want_isbn:
        score += 55
        exact_book_match = True
        reasons.append(f"ISBN {listing['isbn']} matches wanted ISBN")
    elif offer_title and want_title:
        if offer_title == want_title:
            score += 50
            exact_book_match = True
            reasons.append(f"exact title match for wanted book '{want['wanted_title']}'")
        else:
            offer_tokens = _significant_tokens(listing["title"])
            want_tokens = _significant_tokens(want["wanted_title"])
            overlap = offer_tokens & want_tokens
            if overlap and len(overlap) >= min(len(offer_tokens), len(want_tokens)) and len(want_tokens) > 0:
                score += 36
                reasons.append(f"title closely matches wanted '{want['wanted_title']}'")

    if offer_author and want_author:
        if offer_author == want_author or offer_author in want_author or want_author in offer_author:
            score += 18 if exact_book_match else 22
            reasons.append(f"author matches ({listing['author']})")

    if offer_cat and want_cat and (offer_cat == want_cat or offer_cat in want_cat or want_cat in offer_cat):
        score += 12
        if not exact_book_match:
            reasons.append(f"category matches wanted topic ({listing['category']})")

    if not score:
        return 0, []

    if want["preferred_condition"]:
        if _condition_meets_preference(listing["condition"], want["preferred_condition"]):
            score += 8
            reasons.append(f"condition '{listing['condition']}' meets preference '{want['preferred_condition']}+'")
        else:
            score = max(1, score - 6)

    return score, reasons


def _best_one_way_interest(target_member_name, offered_listings, target_wants, target_listings):
    """
    Determine the strongest factual match from one member's active offers
    to another member's explicit wishlist or category preferences.
    """
    best = None

    # 1. Explicit wishlist matching (highest evidence)
    for offer in offered_listings:
        for want in target_wants:
            score, reasons = _score_offer_against_wishlist(offer, want)
            if score > 0 and (best is None or score > best["score"]):
                best = {
                    "score": score,
                    "offer": offer,
                    "basis": "wishlist",
                    "wanted_title": want["wanted_title"],
                    "reasons": reasons,
                }

    if best is not None:
        return best

    # 2. Fallback: shared category/author interest inferred only from target's active exchange listings
    target_categories = {_norm_text(item["category"]): item["category"] for item in target_listings if item["category"]}
    target_authors = {_norm_text(item["author"]): item["author"] for item in target_listings if item["author"]}

    for offer in offered_listings:
        cat_key = _norm_text(offer["category"])
        author_key = _norm_text(offer["author"])
        score = 0
        reasons = []
        if cat_key and cat_key in target_categories:
            score += 16
            reasons.append(f"same category '{offer['category']}' as {target_member_name}'s exchange listings")
        if author_key and author_key in target_authors:
            score += 20
            reasons.append(f"same author '{offer['author']}'")
        if score > 0 and (best is None or score > best["score"]):
            best = {
                "score": score,
                "offer": offer,
                "basis": "preference",
                "wanted_title": None,
                "reasons": reasons,
            }

    return best


def get_smart_exchange_matches(member_id, limit=25):
    """
    Find verified two-way BookLoop exchange opportunities for `member_id`.
    Only matches Active exchange-eligible listings and real database wishlist records.
    """
    conn = connect_db()
    try:
        member_row = conn.execute(
            "SELECT member_id, name FROM members WHERE member_id = ?",
            (member_id,),
        ).fetchone()
        if member_row is None:
            return []

        active_offers = conn.execute(
            """
            SELECT l.*, m.name AS owner_name
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            WHERE l.status = 'Active'
              AND l.listing_type IN ('Exchange', 'Both')
            ORDER BY l.created_at DESC
            """
        ).fetchall()

        active_wants = conn.execute(
            """
            SELECT *
            FROM bookloop_wishlist
            WHERE status = 'Active'
            ORDER BY created_at DESC
            """
        ).fetchall()

        offers_by_member = {}
        for row in active_offers:
            item = dict(row)
            offers_by_member.setdefault(item["owner_member_id"], []).append(item)

        wants_by_member = {}
        for row in active_wants:
            item = dict(row)
            wants_by_member.setdefault(item["member_id"], []).append(item)

        my_offers = offers_by_member.get(member_id, [])
        my_wants = wants_by_member.get(member_id, [])

        if not my_offers:
            return []

        matches = []
        for other_id, other_offers in offers_by_member.items():
            if other_id == member_id or not other_offers:
                continue

            other_name = other_offers[0]["owner_name"]
            other_wants = wants_by_member.get(other_id, [])

            # Direction 1: What other member offers that fits what I want / prefer
            for_me = _best_one_way_interest(
                member_row["name"], other_offers, my_wants, my_offers
            )
            # Direction 2: What I offer that fits what the other member wants / prefers
            for_other = _best_one_way_interest(
                other_name, my_offers, other_wants, other_offers
            )

            if for_me is None or for_other is None:
                continue

            # Ensure the match isn't offering/receiving the exact same title trivially when categories differ
            two_way_strength = for_me["score"] + for_other["score"]
            if for_me["basis"] == "wishlist" and for_other["basis"] == "wishlist":
                match_tier = "Strong Two-Way Wishlist Match"
            elif for_me["basis"] == "wishlist" or for_other["basis"] == "wishlist":
                match_tier = "Wishlist + Category Match"
            else:
                match_tier = "Shared Interest Exchange Match"

            matched_listing = for_me["offer"]
            my_listing = for_other["offer"]

            # Avoid trivial same-book swaps when matched only via category/author preference
            same_title = _norm_text(matched_listing["title"]) == _norm_text(my_listing["title"])
            same_isbn = (
                _norm_isbn(matched_listing["isbn"])
                and _norm_isbn(matched_listing["isbn"]) == _norm_isbn(my_listing["isbn"])
            )
            if (same_title or same_isbn) and (
                for_me["basis"] != "wishlist" or for_other["basis"] != "wishlist"
            ):
                continue

            explanation_parts = [
                f"{other_name} offers '{matched_listing['title']}' ({', '.join(for_me['reasons'])})",
                f"and your active listing '{my_listing['title']}' fits {other_name} ({', '.join(for_other['reasons'])}).",
            ]

            matches.append({
                "partner_member_id": other_id,
                "partner_name": other_name,
                "matched_listing": matched_listing,
                "your_offered_listing": my_listing,
                "match_tier": match_tier,
                "rule_points": two_way_strength,
                "explanation": " ".join(explanation_parts),
                "listing_status": matched_listing["status"],
            })

        matches.sort(key=lambda m: m["rule_points"], reverse=True)
        return matches[:limit]
    finally:
        conn.close()



def get_smart_marketplace_recommendations(member_id, limit=8):
    """
    Build transparent rule-based recommendations across active marketplace books
    (Wanted-list matches and active Purchase options) with factual explanations.
    """
    conn = connect_db()
    try:
        wants = conn.execute(
            """
            SELECT * FROM bookloop_wishlist
            WHERE member_id = ? AND status = 'Active'
            ORDER BY created_at DESC
            """,
            (member_id,),
        ).fetchall()

        active_others = conn.execute(
            """
            SELECT l.*, m.name AS owner_name
            FROM bookloop_listings l
            JOIN members m ON m.member_id = l.owner_member_id
            WHERE l.status = 'Active'
              AND l.owner_member_id != ?
            ORDER BY l.created_at DESC
            """,
            (member_id,),
        ).fetchall()

        want_cats = {_norm_text(w["wanted_category"]) for w in wants if w["wanted_category"]}
        # Also include categories from the member's own active listings/interests
        own_cats = {
            _norm_text(r["category"])
            for r in conn.execute(
                "SELECT category FROM bookloop_listings WHERE owner_member_id = ? AND status != 'Removed'",
                (member_id,),
            ).fetchall()
            if r["category"]
        }
        preferred_cats = want_cats | own_cats

        recommended_books = []
        purchase_picks = []
        for row in active_others:
            item = dict(row)
            best_score = 0
            reasons = []

            for want in wants:
                sc, rsn = _score_offer_against_wishlist(item, want)
                if sc > best_score:
                    best_score = sc
                    reasons = list(rsn)

            if not reasons and _norm_text(item["category"]) in preferred_cats:
                best_score = 15
                reasons = [f"matches your interest category '{item['category']}'"]

            if not reasons:
                reasons = [f"recently listed in {item['category']} ({item['condition']})"]

            entry = {
                "listing": item,
                "score": best_score,
                "explanation": "; ".join(reasons).capitalize() + ".",
            }
            if best_score > 0:
                recommended_books.append(entry)
            if item["listing_type"] in ("Sale", "Both"):
                purchase_picks.append(entry)

        recommended_books.sort(key=lambda x: (-x["score"], x["listing"]["created_at"]), reverse=False)
        purchase_picks.sort(key=lambda x: (-x["score"], x["listing"]["price"]))

        # If member has no specific wishlist/category hits yet, present newest active books honestly labeled
        if not recommended_books:
            recommended_books = [
                {
                    "listing": dict(r),
                    "score": 0,
                    "explanation": f"Active {r['category']} listing in {r['condition']} condition (no wishlist criteria matched yet).",
                }
                for r in active_others[:limit]
            ]

        return {
            "recommended_books": recommended_books[:limit],
            "purchase_books": purchase_picks[:limit],
        }
    finally:
        conn.close()
