"""
Billing — pricing page + manual payment verification flow.

There's no live payment gateway wired in here. The flow is: show a
scannable UPI-style QR for the plan's price, the person pays in their own
UPI app, then submits the transaction reference back into DEPLiB. That
lands as a pending SubscriptionRequest which only an admin can approve —
see app/blueprints/admin.py.
"""
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app, Response
from flask_login import login_required, current_user

from app.extensions import db
from app.models import SubscriptionRequest
from app.services import qr_service

bp = Blueprint("billing", __name__, url_prefix="/billing")


@bp.route("/pricing")
def pricing():
    plans = current_app.config["PLANS"]
    my_pending = None
    if current_user.is_authenticated:
        my_pending = SubscriptionRequest.query.filter_by(
            user_id=current_user.id, status="pending"
        ).first()
    return render_template("pricing.html", plans=plans, my_pending=my_pending)


@bp.route("/upgrade/<plan_key>")
@login_required
def upgrade(plan_key):
    plans = current_app.config["PLANS"]
    if plan_key not in plans or plan_key == "free":
        flash("Not a valid paid plan.", "error")
        return redirect(url_for("billing.pricing"))

    if current_user.plan == plan_key:
        flash(f"You're already on the {plans[plan_key]['label']} plan.", "info")
        return redirect(url_for("billing.pricing"))

    existing = SubscriptionRequest.query.filter_by(
        user_id=current_user.id, plan_requested=plan_key, status="pending"
    ).first()

    plan = plans[plan_key]
    return render_template("upgrade.html", plan_key=plan_key, plan=plan, existing=existing)


@bp.route("/upgrade/<plan_key>/qr.png")
@login_required
def qr_image(plan_key):
    plans = current_app.config["PLANS"]
    if plan_key not in plans or plan_key == "free":
        return Response(status=404)

    plan = plans[plan_key]
    note = f"DEPLiB-{plan['label']}-user{current_user.id}"
    uri = qr_service.build_upi_uri(
        current_app.config["PAYMENT_UPI_ID"],
        current_app.config["PAYMENT_PAYEE_NAME"],
        plan["price_inr"],
        note,
    )
    png_bytes = qr_service.generate_qr_png(uri)
    return Response(png_bytes, mimetype="image/png")


@bp.route("/upgrade/<plan_key>/submit", methods=["POST"])
@login_required
def submit_request(plan_key):
    plans = current_app.config["PLANS"]
    if plan_key not in plans or plan_key == "free":
        flash("Not a valid paid plan.", "error")
        return redirect(url_for("billing.pricing"))

    already_pending = SubscriptionRequest.query.filter_by(
        user_id=current_user.id, plan_requested=plan_key, status="pending"
    ).first()
    if already_pending:
        flash("You already have a pending request for this plan — sit tight for admin approval.", "info")
        return redirect(url_for("billing.pricing"))

    reference_note = request.form.get("reference_note", "").strip()[:255]

    if not reference_note:
        flash("Please enter your UPI transaction reference.", "error")
        return redirect(url_for("billing.upgrade", plan_key=plan_key))
    req = SubscriptionRequest(
        user_id=current_user.id,
        plan_requested=plan_key,
        reference_note=reference_note or None,
        status="pending",
    )
    db.session.add(req)
    db.session.commit()

    flash(
        f"Upgrade request submitted for the {plans[plan_key]['label']} plan — "
        "an admin will verify your payment and approve it shortly.",
        "success",
    )
    return redirect(url_for("billing.pricing"))


@bp.route("/requests/<int:request_id>/cancel", methods=["POST"])
@login_required
def cancel_request(request_id):
    req = SubscriptionRequest.query.get_or_404(request_id)
    if req.user_id != current_user.id:
        flash("You don't have access to that.", "error")
        return redirect(url_for("billing.pricing"))
    if req.status == "pending":
        db.session.delete(req)
        db.session.commit()
        flash("Upgrade request cancelled.", "info")
    return redirect(url_for("billing.pricing"))
