"""
Admin panel.

Super admin (is_admin=True on User) can:
  - Verify / reject payments
  - Create sub-admins with specific permissions
  - View database (users, deployments)
  - Force-stop deployments
  - Manage help tickets

Sub-admins (SubAdmin table) can only access sections
matching their granted permissions:
  payment    → see pending/approved payment requests
  database   → view users & deployment data
  deployment → force-stop running deployments
  users      → view user list
  support    → view & reply to help tickets

Sub-admins log in through the normal user login, then
/admin auto-routes them to their limited panel.
"""
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, render_template, redirect, url_for, flash,
    current_app, abort, request, g, Response
)
from flask_login import current_user, login_user

from app.extensions import db
from app.models import User, Project, Deployment, SubscriptionRequest, SubAdmin, HelpTicket, HelpTicketMessage
from app.services import monitor, port_manager

bp = Blueprint("admin", __name__, url_prefix="/admin")

ALL_PERMISSIONS = ["payment", "database", "deployment", "users", "support"]
PERMISSION_LABELS = {
    "payment":    ("💳", "Payment verification", "Can see and approve/reject plan upgrade requests."),
    "database":   ("🗄️", "Database access",       "Can view all users, projects and deployment records."),
    "deployment": ("🚀", "Deployment control",    "Can force-stop any running deployment."),
    "users":      ("👥", "User management",       "Can view the full user list and plan info."),
    "support":    ("📨", "Support tickets",       "Can view and reply to user help tickets."),
}


# ── Helpers ────────────────────────────────────────────────────
def _get_sub_admin():
    """Return SubAdmin record for current_user if one exists, else None."""
    if not current_user.is_authenticated:
        return None
    return SubAdmin.query.filter_by(user_id=current_user.id, is_active=True).first()


def admin_required(view):
    """
    Allows entry to the admin panel for:
      1. Super admins (User.is_admin == True)
      2. Active sub-admins (SubAdmin record exists)
    Stores the sub_admin record in flask.g for permission checks downstream.
    """
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("admin.admin_login", next=request.path))
        if current_user.is_admin:
            g.sub_admin = None  # super admin — unrestricted
            return view(*args, **kwargs)
        sa = _get_sub_admin()
        if sa:
            g.sub_admin = sa
            return view(*args, **kwargs)
        abort(403)
    return wrapped


def permission_required(perm):
    """Sub-admin must have `perm`; super admins always pass."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("admin.admin_login"))
            if current_user.is_admin:
                return view(*args, **kwargs)
            sa = _get_sub_admin()
            if sa and sa.has_permission(perm):
                return view(*args, **kwargs)
            flash(f"You don't have the '{perm}' permission to do that.", "error")
            return redirect(url_for("admin.index"))
        return wrapped
    return decorator


# ── Auth ───────────────────────────────────────────────────────
@bp.route("/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated and (current_user.is_admin or _get_sub_admin()):
        return redirect(url_for("admin.index"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter(
            (User.email == identifier) | (User.username == identifier)
        ).first()

        is_super = user and user.check_password(password) and user.is_admin
        is_sub = (user and user.check_password(password) and
                  SubAdmin.query.filter_by(user_id=user.id, is_active=True).first())

        if not (is_super or is_sub):
            flash("Invalid admin credentials.", "error")
            return render_template("admin_login.html", identifier=identifier)

        login_user(user)
        flash(f"Welcome, {user.username}.", "success")
        next_url = request.args.get("next")

        if next_url and next_url.startswith("/"):
            return redirect(next_url)

        return redirect(url_for("admin.index"))

    return render_template("admin_login.html")


# ── Main dashboard ─────────────────────────────────────────────
@bp.route("/")
@admin_required
def index():
    sa = getattr(g, "sub_admin", None)
    is_super = current_user.is_admin

    pending = approved = users = running_deployments = sub_admins = tickets = None
    total_revenue_inr = 0
    plans = current_app.config["PLANS"]

    if is_super or (sa and sa.has_permission("payment")):
        pending = (SubscriptionRequest.query
                   .filter_by(status="pending")
                   .order_by(SubscriptionRequest.created_at.asc()).all())
        approved = (SubscriptionRequest.query
                    .filter_by(status="approved")
                    .order_by(SubscriptionRequest.reviewed_at.desc()).all())
        total_revenue_inr = sum(
            plans.get(r.plan_requested, {}).get("price_inr", 0) for r in (approved or [])
        )

    if is_super or (sa and sa.has_permission("users")):
        users = User.query.order_by(User.created_at.desc()).all()

    if is_super or (sa and sa.has_permission("deployment")):
        running_deployments = Deployment.query.filter(
            Deployment.status.in_(("running", "starting"))
        ).all()

    if is_super:
        sub_admins = SubAdmin.query.order_by(SubAdmin.created_at.desc()).all()
    if is_super or (sa and sa.has_permission("support")):
        tickets = HelpTicket.query.order_by(HelpTicket.created_at.desc()).limit(30).all()

    return render_template(
        "admin_index.html",
        pending=pending,
        approved=approved,
        users=users,
        running_deployments=running_deployments,
        sub_admins=sub_admins,
        tickets=tickets,
        plans=plans,
        total_revenue_inr=total_revenue_inr,
        is_super=is_super,
        sub_admin=sa,
        ALL_PERMISSIONS=ALL_PERMISSIONS,
        PERMISSION_LABELS=PERMISSION_LABELS,
    )


# ── Payment actions ─────────────────────────────────────────────
@bp.route("/requests/<int:request_id>/approve", methods=["POST"])
@permission_required("payment")
def approve_request(request_id):
    req = SubscriptionRequest.query.get_or_404(request_id)
    if req.status != "pending":
        flash("That request was already reviewed.", "info")
        return redirect(url_for("admin.index"))

    user = User.query.get(req.user_id)

    if not user:
        flash("The user associated with this request no longer exists.", "error")
        return redirect(url_for("admin.index"))

    user.plan = req.plan_requested
    user.plan_since = datetime.utcnow()

    duration_months = current_app.config["PLANS"][req.plan_requested].get("duration_months")
    user.plan_expires = (
        datetime.utcnow() + timedelta(days=30 * duration_months) if duration_months else None
    )

    req.status = "approved"
    req.reviewed_at = datetime.utcnow()
    req.reviewed_by = current_user.id
    db.session.commit()
    flash(f"Approved — {user.username} is now on {current_app.config['PLANS'][req.plan_requested]['label']}.", "success")
    return redirect(url_for("admin.index"))


@bp.route("/requests/<int:request_id>/reject", methods=["POST"])
@permission_required("payment")
def reject_request(request_id):
    req = SubscriptionRequest.query.get_or_404(request_id)
    if req.status != "pending":
        flash("That request was already reviewed.", "info")
        return redirect(url_for("admin.index"))

    req.status = "rejected"
    req.reviewed_at = datetime.utcnow()
    req.reviewed_by = current_user.id
    db.session.commit()
    flash("Request rejected.", "info")
    return redirect(url_for("admin.index"))


# ── Deployment actions ──────────────────────────────────────────
@bp.route("/deployments/<int:deployment_id>/force-stop", methods=["POST"])
@permission_required("deployment")
def force_stop(deployment_id):
    dep = Deployment.query.get_or_404(deployment_id)
    monitor.kill_process(dep.pid)
    if dep.assigned_port:
        port_manager.release_port(dep.assigned_port)
    dep.assigned_port = None
    dep.pid = None
    dep.status = "stopped"
    dep.stopped_at = datetime.utcnow()
    db.session.commit()
    flash(f"Force-stopped deployment #{dep.id}.", "info")
    return redirect(url_for("admin.index"))


# ── Sub-admin management (super admin only) ─────────────────────
@bp.route("/sub-admins/create", methods=["POST"])
@admin_required
def create_sub_admin():
    if not current_user.is_admin:
        flash("Only the super admin can create sub-admins.", "error")
        return redirect(url_for("admin.index"))

    username_or_email = request.form.get("identifier", "").strip().lower()
    selected_perms = request.form.getlist("permissions")  # list of perm strings
    note = request.form.get("note", "").strip()

    # Validate permissions
    valid_perms = [p for p in selected_perms if p in ALL_PERMISSIONS]
    if not valid_perms:
        flash("Select at least one permission.", "error")
        return redirect(url_for("admin.index"))

    user = User.query.filter(
        (User.email == username_or_email) | (User.username == username_or_email)
    ).first()

    if not user:
        flash(f"No user found for '{username_or_email}'.", "error")
        return redirect(url_for("admin.index"))
    if user.is_admin:
        flash("That user is already the super admin.", "error")
        return redirect(url_for("admin.index"))

    existing = SubAdmin.query.filter_by(user_id=user.id).first()
    if existing:
        # Update permissions instead of creating a duplicate
        existing.permissions = ",".join(valid_perms)
        existing.is_active = True
        existing.note = note
        db.session.commit()
        flash(f"Updated {user.username}'s sub-admin permissions: {', '.join(valid_perms)}.", "success")
    else:
        sa = SubAdmin(
            user_id=user.id,
            created_by=current_user.id,
            permissions=",".join(valid_perms),
            note=note,
        )
        db.session.add(sa)
        db.session.commit()
        flash(f"{user.username} is now a sub-admin with: {', '.join(valid_perms)}.", "success")

    return redirect(url_for("admin.index"))


@bp.route("/sub-admins/<int:sub_admin_id>/revoke", methods=["POST"])
@admin_required
def revoke_sub_admin(sub_admin_id):
    if not current_user.is_admin:
        flash("Only the super admin can revoke sub-admins.", "error")
        return redirect(url_for("admin.index"))

    sa = SubAdmin.query.get_or_404(sub_admin_id)
    sa.is_active = False
    db.session.commit()
    flash(f"Revoked sub-admin access for {sa.user.username}.", "info")
    return redirect(url_for("admin.index"))


@bp.route("/sub-admins/<int:sub_admin_id>/delete", methods=["POST"])
@admin_required
def delete_sub_admin(sub_admin_id):
    if not current_user.is_admin:
        abort(403)
    sa = SubAdmin.query.get_or_404(sub_admin_id)
    name = sa.user.username
    db.session.delete(sa)
    db.session.commit()
    flash(f"Removed sub-admin record for {name}.", "info")
    return redirect(url_for("admin.index"))


# ── Help tickets (super admin, or sub-admin with 'support' perm) ──
@bp.route("/tickets/<int:ticket_id>/resolve", methods=["POST"])
@permission_required("support")
def resolve_ticket(ticket_id):
    ticket = HelpTicket.query.get_or_404(ticket_id)
    ticket.status = "resolved"
    ticket.resolved_at = datetime.utcnow()
    db.session.commit()
    flash(f"Ticket #{ticket_id} marked resolved.", "success")
    return redirect(url_for("admin.index"))


@bp.route("/tickets/<int:ticket_id>/reply", methods=["POST"])
@permission_required("support")
def reply_ticket(ticket_id):
    ticket = HelpTicket.query.get_or_404(ticket_id)
    body = request.form.get("body", "").strip()
    if not body:
        flash("Reply can't be empty.", "error")
        return redirect(url_for("admin.index"))

    msg = HelpTicketMessage(
        ticket_id=ticket.id,
        sender_id=current_user.id,
        is_admin_reply=True,
        body=body,
    )
    db.session.add(msg)
    # A reply means someone's actively working the ticket.
    if ticket.status == "open":
        ticket.status = "in_progress"
    db.session.commit()

    flash(f"Reply sent for ticket #{ticket_id}.", "success")
    return redirect(url_for("admin.index"))


@bp.route("/tickets/<int:ticket_id>/download")
def download_ticket(ticket_id):
    """
    Download a ticket's full conversation as a plain-text file.
    Super admin only — sub-admins can view and reply to tickets in the
    panel, but only the super admin gets the downloadable record.
    """
    if not current_user.is_authenticated or not current_user.is_admin:
        abort(403)

    ticket = HelpTicket.query.get_or_404(ticket_id)

    lines = [
        f"Ticket #{ticket.id} — {ticket.subject}",
        f"From: {ticket.user.username} ({ticket.user.email})",
        f"Category: {ticket.category}    Status: {ticket.status}",
        f"Opened: {ticket.created_at.strftime('%Y-%m-%d %H:%M')}",
        "-" * 60,
        f"[{ticket.created_at.strftime('%Y-%m-%d %H:%M')}] {ticket.user.username}: {ticket.body}",
    ]
    for m in ticket.messages:
        sender_label = "Admin" if m.is_admin_reply else ticket.user.username
        lines.append(f"[{m.created_at.strftime('%Y-%m-%d %H:%M')}] {sender_label}: {m.body}")

    content = "\n".join(lines) + "\n"
    return Response(
        content,
        mimetype="text/plain",
        headers={"Content-Disposition": f"attachment; filename=ticket-{ticket.id}.txt"},
    )
