from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db


class User(db.Model, UserMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    plan = db.Column(db.String(20), default="free", nullable=False)  # free|pro|legend
    plan_since = db.Column(db.DateTime, default=datetime.utcnow)
    plan_expires = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    projects = db.relationship("Project", backref="owner", lazy=True, cascade="all, delete-orphan")
    subscription_requests = db.relationship(
        "SubscriptionRequest", backref="user", lazy=True, cascade="all, delete-orphan",
        foreign_keys="SubscriptionRequest.user_id",
    )

    def set_password(self, raw_password):
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    @property
    def plan_limits(self):
        from config import Config
        return Config.PLANS.get(self.plan, Config.PLANS["free"])

    def is_plan_expired(self):
        return bool(self.plan_expires) and datetime.utcnow() > self.plan_expires

    def enforce_plan_expiry(self):
        """Call before showing any plan-gated page. If a paid plan's
        duration has passed, drop the account back to Free so they have
        to renew — this is what keeps the subscription actually recurring
        instead of a one-time lifetime purchase."""
        if self.is_plan_expired():
            self.plan = "free"
            self.plan_expires = None
            db.session.commit()

    def running_deployment_count(self):
        
        return (
            Deployment.query
            .join(Project)
            .filter(
                Project.user_id == self.id,
                Deployment.status.in_(("running", "starting"))
            )
            .count()
        )


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    project_name = db.Column(db.String(120), nullable=False)
    project_path = db.Column(db.String(500), nullable=False)
    file_count = db.Column(db.Integer, default=0)
    size_kb = db.Column(db.Float, default=0.0)
    dependency_count = db.Column(db.Integer, default=0)
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)
    custom_domain = db.Column(db.String(255), unique=True, nullable=True)  # e.g. myapp.local, Pro/Legend only

    deployments = db.relationship("Deployment", backref="project", lazy=True, cascade="all, delete-orphan")

    @property
    def latest_deployment(self):
        if not self.deployments:
            return None
        return ( Deployment.query .filter_by(project_id=self.id) .order_by(Deployment.started_at.desc()) .first() )

class Deployment(db.Model):
    __tablename__ = "deployments"

    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False)
    assigned_port = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), default="stopped")  # stopped|starting|running|failed
    pid = db.Column(db.Integer, nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    stopped_at = db.Column(db.DateTime, nullable=True)
    last_activity = db.Column(db.DateTime, nullable=True)
    failure_reason = db.Column(db.String(500), nullable=True)

    predicted_startup_time = db.Column(db.Float, nullable=True)
    predicted_success_probability = db.Column(db.Float, nullable=True)

    logs = db.relationship("ActivityLog", backref="deployment", lazy=True, cascade="all, delete-orphan")
    restart_count = db.Column(db.Integer, default=0)
    ended_by = db.Column(db.String(20), nullable=True)

    def touch(self):
        """Mark the deployment as recently active (resets the idle clock)."""
        self.last_activity = datetime.utcnow()


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    deployment_id = db.Column(db.Integer, db.ForeignKey("deployments.id"), nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    action = db.Column(db.String(255), nullable=False)


class MLData(db.Model):
    __tablename__ = "ml_data"

    id = db.Column(db.Integer, primary_key=True)
    deployment_id = db.Column(db.Integer, db.ForeignKey("deployments.id"), nullable=True)
    project_size_kb = db.Column(db.Float)
    file_count = db.Column(db.Integer)
    dependency_count = db.Column(db.Integer)
    startup_time = db.Column(db.Float)
    cpu = db.Column(db.Float)
    memory = db.Column(db.Float)
    requests = db.Column(db.Integer, default=0)
    success = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime, nullable=True)


class SubscriptionRequest(db.Model):
    """
    A user's claim of having paid for a plan upgrade, pending manual admin
    verification (Module: Billing — QR payment + admin approval workflow).
    """
    __tablename__ = "subscription_requests"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    plan_requested = db.Column(db.String(20), nullable=False)  # pro|legend
    reference_note = db.Column(db.String(255), nullable=True)  # UTR / txn id / note from user
    status = db.Column(db.String(20), default="pending", nullable=False)  # pending|approved|rejected
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    admin_note = db.Column(db.String(255), nullable=True)


class SubAdmin(db.Model):
    """
    Sub-admins created by the super admin. Each sub-admin has specific
    permissions — they can only see/act on the sections they're granted.
    Permissions are stored as a comma-separated string:
      payment   → can see & verify payment requests
      database  → can view users & deployment data
      deployment → can force-stop running deployments
      users     → can view user list & plan info
    """
    __tablename__ = "sub_admins"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    permissions = db.Column(db.String(255), default="", nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    note = db.Column(db.String(255), nullable=True)

    user = db.relationship("User", foreign_keys=[user_id], backref="sub_admin_record")
    creator = db.relationship("User", foreign_keys=[created_by])

    @property
    def permission_list(self):
        return [p.strip() for p in self.permissions.split(",") if p.strip()]

    def has_permission(self, perm):
        return perm in self.permission_list


class HelpTicket(db.Model):
    """
    User-submitted support tickets from the Help section.
    """
    __tablename__ = "help_tickets"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    subject = db.Column(db.String(255), nullable=False)
    body = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), default="general")  # general|billing|deployment|account
    status = db.Column(db.String(20), default="open")  # open|in_progress|resolved|closed
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref="help_tickets")


class HelpTicketMessage(db.Model):
    """
    A single message in a ticket's conversation thread — either the
    user following up, or an admin/sub-admin reply. The ticket's own
    `subject` + `body` (above) are the opening message; every message
    after that lives here, in order, like a chat.
    """
    __tablename__ = "help_ticket_messages"

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("help_tickets.id"), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    is_admin_reply = db.Column(db.Boolean, default=False, nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    ticket = db.relationship(
        "HelpTicket",
        backref=db.backref(
            "messages", lazy=True, cascade="all, delete-orphan",
            order_by="HelpTicketMessage.created_at",
        ),
    )
    sender = db.relationship("User")
