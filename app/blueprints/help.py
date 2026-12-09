"""
Help & Support blueprint.

Handles:
- Help page (GET /help)
- Ticket submission (POST /help/ticket)
- Ticket replies (POST /help/ticket/<ticket_id>/reply)
- Subscription cancellation + refund request (POST /help/cancel)
"""

from flask import (
    Blueprint,
    render_template,
    redirect,
    url_for,
    flash,
    request,
    abort,
)
from flask_login import current_user, login_required

from app.extensions import db
from app.models import HelpTicket, HelpTicketMessage


bp = Blueprint("help", __name__, url_prefix="/help")


# ---------------------------------------------------------
# Help Page
# ---------------------------------------------------------

@bp.route("/")
@login_required
def index():
    ticket_submitted = request.args.get("submitted") == "1"

    my_tickets = (
        HelpTicket.query
        .filter_by(user_id=current_user.id)
        .order_by(HelpTicket.created_at.desc())
        .all()
    )

    return render_template(
        "help.html",
        ticket_submitted=ticket_submitted,
        my_tickets=my_tickets,
    )


# ---------------------------------------------------------
# Create Support Ticket
# ---------------------------------------------------------

@bp.route("/ticket", methods=["POST"])
@login_required
def submit_ticket():
    subject = request.form.get("subject", "").strip()
    body = request.form.get("body", "").strip()
    category = request.form.get("category", "general").strip()

    allowed_categories = {
        "general",
        "billing",
        "deployment",
        "account",
    }

    if category not in allowed_categories:
        category = "general"

    if not subject or not body:
        flash("Please fill in both subject and message.", "error")
        return redirect(url_for("help.index"))

    # Prevent excessively large ticket data
    subject = subject[:255]
    body = body[:10000]

    ticket = HelpTicket(
        user_id=current_user.id,
        subject=subject,
        body=body,
        category=category,
        status="open",
    )

    db.session.add(ticket)
    db.session.commit()

    flash(
        "Support ticket submitted! We'll get back to you within 24 hours.",
        "success",
    )

    return redirect(url_for("help.index") + "?submitted=1")


# ---------------------------------------------------------
# Reply To Existing Ticket
# ---------------------------------------------------------

@bp.route("/ticket/<int:ticket_id>/reply", methods=["POST"])
@login_required
def reply_ticket(ticket_id):
    ticket = HelpTicket.query.get_or_404(ticket_id)

    # Only the ticket owner can reply
    if ticket.user_id != current_user.id:
        abort(403)

    body = request.form.get("body", "").strip()

    if not body:
        flash("Message can't be empty.", "error")
        return redirect(
            url_for("help.index")
            + f"?submitted=0#ticket-{ticket_id}"
        )

    # Prevent excessively large messages
    body = body[:10000]

    message = HelpTicketMessage(
        ticket_id=ticket.id,
        sender_id=current_user.id,
        is_admin_reply=False,
        body=body,
    )

    db.session.add(message)

    # Re-open resolved/closed tickets when the user replies
    if ticket.status in ("resolved", "closed"):
        ticket.status = "open"
        ticket.resolved_at = None

    db.session.commit()

    flash("Message sent.", "success")

    return redirect(
        url_for("help.index")
        + f"?submitted=0#ticket-{ticket_id}"
    )


# ---------------------------------------------------------
# Cancellation / Refund Request
# ---------------------------------------------------------

@bp.route("/cancel", methods=["POST"])
@login_required
def cancel_subscription():

    if current_user.plan == "free":
        flash(
            "You're already on the Free plan — nothing to cancel.",
            "info",
        )
        return redirect(
            url_for("help.index") + "#billing-help"
        )

    # Prevent duplicate open cancellation requests
    existing = HelpTicket.query.filter(
        HelpTicket.user_id == current_user.id,
        HelpTicket.category == "billing",
        HelpTicket.status.in_(("open", "in_progress")),
        HelpTicket.subject.like("Cancellation & refund request%")
    ).first()

    if existing:
        flash(
            "You already have a cancellation request under review.",
            "info",
        )
        return redirect(
            url_for("help.index") + "#billing-help"
        )

    plan_name = current_user.plan.title()

    ticket = HelpTicket(
        user_id=current_user.id,
        subject=f"Cancellation & refund request — {plan_name} plan",
        body=(
            f"User {current_user.username} ({current_user.email}) "
            f"has requested cancellation of their {plan_name} plan "
            f"and a refund.\n\n"
            f"Plan active since: {current_user.plan_since}\n"
            f"Please verify eligibility and process the refund."
        ),
        category="billing",
        status="open",
    )

    db.session.add(ticket)
    db.session.commit()

    flash(
        "Cancellation request submitted. An admin will review "
        "and process your refund within 5–7 business days.",
        "success",
    )

    return redirect(
        url_for("help.index") + "?submitted=1"
    )