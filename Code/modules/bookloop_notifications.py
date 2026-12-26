"""BookLoop email notification triggers reusing Gmail SMTP and email_logs."""

from modules.bookloop_matching import get_smart_exchange_matches
from modules.database_management import connect_db, get_email_settings
from modules.email_notifications import (
    dispatch_notification,
    ist_today,
    render_email_template,
)


def _send_bookloop_email(
    *,
    member_id,
    notification_type,
    reference_id,
    subject,
    event_title,
    intro_message,
    badge_label,
    badge_bg,
    badge_fg,
    details,
    footer_note="",
    deduplicate=True,
):
    """Best-effort notification sender that never breaks caller DB transactions."""
    try:
        email_settings = get_email_settings()
        if email_settings.get("email_notifications_enabled", "true") != "true":
            return False, "Notifications disabled"
    except Exception:
        return False, "Settings lookup failed"

    conn = connect_db()
    try:
        member = conn.execute(
            "SELECT member_id, name, email FROM members WHERE member_id = ?",
            (member_id,),
        ).fetchone()
        if not member or not (member["email"] or "").strip():
            return False, "No recipient email"

        today_iso = ist_today().isoformat()
        detail_lines = "\n".join(f"- {k}: {v}" for k, v in details)
        text_body = (
            f"Hello {member['name']},\n\n"
            f"{intro_message}\n\n"
            f"{detail_lines}\n\n"
            + (f"{footer_note}\n\n" if footer_note else "")
            + "BookLoop - Smart Library"
        )
        html_body = render_email_template(
            "bookloop_notification.html",
            subject=subject,
            member_name=member["name"],
            event_title=event_title,
            intro_message=intro_message,
            badge_label=badge_label,
            badge_bg=badge_bg,
            badge_fg=badge_fg,
            details=details,
            footer_note=footer_note,
        )
        return dispatch_notification(
            conn,
            notification_type=notification_type,
            reference_id=reference_id,
            reminder_date=today_iso,
            recipient_email=member["email"],
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            member_id=member_id,
            deduplicate=deduplicate,
        )
    except Exception as exc:
        return False, f"Notification error: {exc}"
    finally:
        conn.close()


def notify_new_request(request_info):
    """Notify listing owner about a new purchase request or exchange proposal."""
    is_exchange = request_info.get("request_type") == "Exchange"
    notif_type = (
        "bookloop_exchange_proposal" if is_exchange else "bookloop_purchase_request"
    )
    title = request_info.get("listing_title", "BookLoop Listing")
    details = [
        ("Request ID", request_info.get("request_id")),
        ("Your Book", title),
        ("Request Type", request_info.get("request_type")),
    ]
    if is_exchange and request_info.get("offered_title"):
        details.append(("Book Offered in Exchange", request_info["offered_title"]))

    return _send_bookloop_email(
        member_id=request_info["owner_member_id"],
        notification_type=notif_type,
        reference_id=f"req_{request_info['request_id']}",
        subject=f"BookLoop: New {request_info.get('request_type')} Request for '{title}'",
        event_title=f"New {request_info.get('request_type')} Request Received",
        intro_message=f"Another library member has sent a {request_info.get('request_type').lower()} request for your book '{title}'.",
        badge_label=request_info.get("request_type"),
        badge_bg="#dbeafe",
        badge_fg="#1e40af",
        details=details,
        footer_note="Remember: BookLoop does not process online payments. Coordinate in-library or offline handover only after accepting a request.",
    )


def notify_request_decision(decision_info):
    """Notify requester when their request is Accepted or Rejected (plus competing rejected ones)."""
    decision = decision_info.get("decision")
    title = decision_info.get("listing_title", "BookLoop Listing")

    if decision == "Accepted":
        res = _send_bookloop_email(
            member_id=decision_info["requester_member_id"],
            notification_type="bookloop_request_accepted",
            reference_id=f"accept_{decision_info['request_id']}",
            subject=f"BookLoop: Your request for '{title}' was Accepted!",
            event_title="BookLoop Request Accepted",
            intro_message=f"Great news! Your {decision_info.get('request_type', '').lower()} request for '{title}' has been accepted.",
            badge_label="Accepted",
            badge_bg="#dcfce7",
            badge_fg="#166534",
            details=[
                ("Transaction ID", decision_info.get("transaction_id")),
                ("Book Title", title),
                ("Type", decision_info.get("request_type")),
                ("Next Step", "Arrange physical handover and confirm in My Transactions"),
            ],
            footer_note="Both members must confirm physical handover inside BookLoop before this transaction is marked Completed.",
        )
        # Notify competing requesters whose pending proposals were automatically declined
        for comp in decision_info.get("competing_rejected", []):
            _send_bookloop_email(
                member_id=comp["requester_member_id"],
                notification_type="bookloop_request_rejected",
                reference_id=f"reject_{comp['request_id']}",
                subject=f"BookLoop: Update on your request for '{title}'",
                event_title="BookLoop Request Closed",
                intro_message=f"Your pending request for '{title}' was declined because another request for this book was accepted.",
                badge_label="Declined",
                badge_bg="#fee2e2",
                badge_fg="#991b1b",
                details=[
                    ("Request ID", comp["request_id"]),
                    ("Book Title", title),
                ],
            )
        return res

    if decision == "Rejected":
        return _send_bookloop_email(
            member_id=decision_info["requester_member_id"],
            notification_type="bookloop_request_rejected",
            reference_id=f"reject_{decision_info['request_id']}",
            subject=f"BookLoop: Request declined for '{title}'",
            event_title="BookLoop Request Declined",
            intro_message=f"The owner declined your request for '{title}'. You can explore other listings in the BookLoop Marketplace.",
            badge_label="Declined",
            badge_bg="#fee2e2",
            badge_fg="#991b1b",
            details=[
                ("Request ID", decision_info.get("request_id")),
                ("Book Title", title),
            ],
        )
    return False, "No notification required"


def notify_handover_progress(conf_info):
    """Notify counterparty when one party confirms (Confirmation Required) or both complete."""
    status = conf_info.get("status")
    tx_id = conf_info.get("transaction_id")
    title = conf_info.get("listing_title", "BookLoop Book")
    seller_id = conf_info.get("seller_owner_id")
    buyer_id = conf_info.get("buyer_requester_id")

    if status == "Completed":
        details = [
            ("Transaction ID", tx_id),
            ("Book Title", title),
            ("Type", conf_info.get("transaction_type")),
            ("Final Status", "Completed"),
        ]
        res1 = _send_bookloop_email(
            member_id=seller_id,
            notification_type="bookloop_transaction_completed",
            reference_id=f"done_{tx_id}_{seller_id}",
            subject=f"BookLoop Completed: '{title}'",
            event_title="BookLoop Transaction Completed",
            intro_message=f"Both participants confirmed physical handover for '{title}'. Thank you for giving this book a second life!",
            badge_label="Completed",
            badge_bg="#dcfce7",
            badge_fg="#166534",
            details=details,
        )
        res2 = _send_bookloop_email(
            member_id=buyer_id,
            notification_type="bookloop_transaction_completed",
            reference_id=f"done_{tx_id}_{buyer_id}",
            subject=f"BookLoop Completed: '{title}'",
            event_title="BookLoop Transaction Completed",
            intro_message=f"Both participants confirmed physical handover for '{title}'. You can now leave feedback in My Transactions.",
            badge_label="Completed",
            badge_bg="#dcfce7",
            badge_fg="#166534",
            details=details,
        )
        return res1, res2

    # One party confirmed; notify the OTHER party that their confirmation is required
    confirmed_by = conf_info.get("confirmed_by")
    other_party = buyer_id if confirmed_by == seller_id else seller_id
    return _send_bookloop_email(
        member_id=other_party,
        notification_type="bookloop_confirmation_required",
        reference_id=f"confirm_req_{tx_id}_{other_party}",
        subject=f"Action Required: Confirm BookLoop Handover for '{title}'",
        event_title="Handover Confirmation Required",
        intro_message=f"The other participant has confirmed physical handover for '{title}'. Please confirm receipt/handover in My Transactions to complete the transaction.",
        badge_label="Confirmation Needed",
        badge_bg="#fef3c7",
        badge_fg="#92400e",
        details=[
            ("Transaction ID", tx_id),
            ("Book Title", title),
            ("Current Status", status),
        ],
    )


def notify_listing_withdrawn(status_info):
    """Notify members with pending requests if an owner withdraws their listing."""
    if status_info.get("new_status") != "Withdrawn":
        return []
    title = status_info.get("listing_title", "BookLoop Listing")
    results = []
    for req in status_info.get("affected_requesters", []):
        results.append(
            _send_bookloop_email(
                member_id=req["requester_member_id"],
                notification_type="bookloop_listing_withdrawn",
                reference_id=f"withdrawn_{req['request_id']}",
                subject=f"BookLoop Notice: '{title}' was withdrawn",
                event_title="Listing Withdrawn by Owner",
                intro_message=f"The owner withdrew '{title}' from BookLoop, so your pending request has been cancelled.",
                badge_label="Withdrawn",
                badge_bg="#e2e8f0",
                badge_fg="#475569",
                details=[
                    ("Listing ID", status_info.get("listing_id")),
                    ("Book Title", title),
                    ("Request ID", req["request_id"]),
                ],
            )
        )
    return results


def notify_new_smart_matches_for_member(member_id):
    """Send deduplicated alerts when rule-based two-way exchange matches exist for a member."""
    matches = get_smart_exchange_matches(member_id, limit=5)
    sent_results = []
    for match in matches:
        matched_listing = match["matched_listing"]
        your_listing = match["your_offered_listing"]
        partner_id = match["partner_member_id"]
        pair_key = "_".join(sorted([your_listing["listing_id"], matched_listing["listing_id"]]))
        sent_results.append(
            _send_bookloop_email(
                member_id=member_id,
                notification_type="bookloop_smart_match",
                reference_id=f"match_{member_id}_{pair_key}",
                subject=f"BookLoop Smart Match: '{matched_listing['title']}'",
                event_title="New Smart Exchange Match Found",
                intro_message=f"We found a compatible two-way exchange match with {match['partner_name']}.",
                badge_label=match["match_tier"],
                badge_bg="#ccfbf1",
                badge_fg="#115e59",
                details=[
                    ("Matched Book", f"{matched_listing['title']} ({matched_listing['condition']})"),
                    ("Your Exchange Book", your_listing["title"]),
                    ("Why It Matches", match["explanation"]),
                ],
            )
        )
        # Also alert the partner if strong two-way wishlist match
        if match["match_tier"] == "Strong Two-Way Wishlist Match":
            sent_results.append(
                _send_bookloop_email(
                    member_id=partner_id,
                    notification_type="bookloop_smart_match",
                    reference_id=f"match_{partner_id}_{pair_key}",
                    subject=f"BookLoop Smart Match: '{your_listing['title']}'",
                    event_title="New Smart Exchange Match Found",
                    intro_message="A compatible two-way exchange match is available for your BookLoop exchange listing.",
                    badge_label=match["match_tier"],
                    badge_bg="#ccfbf1",
                    badge_fg="#115e59",
                    details=[
                        ("Matched Book", f"{your_listing['title']} ({your_listing['condition']})"),
                        ("Your Exchange Book", matched_listing["title"]),
                        ("Compatibility", match["explanation"]),
                    ],
                )
            )
    return sent_results
