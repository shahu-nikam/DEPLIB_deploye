import os
from flask import Flask, app, render_template
from flask_login import current_user

from config import Config
from app.extensions import db, login_manager


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["LOG_FOLDER"], exist_ok=True)

    db_uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if db_uri.startswith("sqlite:///"):
        db_path = db_uri.replace("sqlite:///", "")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    app.jinja_env.globals["endpoint_exists"] = lambda name: name in app.view_functions

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    from app.blueprints.auth import bp as auth_bp
    from app.blueprints.dashboard import bp as dashboard_bp
    from app.blueprints.billing import bp as billing_bp
    from app.blueprints.admin import bp as admin_bp
    from app.blueprints.proxy import bp as proxy_bp
    from app.blueprints.help import bp as help_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(proxy_bp)
    app.register_blueprint(help_bp)

    @app.context_processor
    def inject_admin_badge():
        from app.models import SubscriptionRequest, SubAdmin
        result = {"pending_requests_count": 0, "is_sub_admin": False}
        if current_user.is_authenticated:
            if current_user.is_admin:
                count = SubscriptionRequest.query.filter_by(status="pending").count()
                result["pending_requests_count"] = count
            elif SubAdmin.query.filter_by(user_id=current_user.id, is_active=True).first():
                result["is_sub_admin"] = True
        return result

    @app.route("/")
    def landing():
        if current_user.is_authenticated:
            from flask import redirect, url_for
            if current_user.is_admin:
                return redirect(url_for("admin.index"))
            return redirect(url_for("dashboard.index"))
        return render_template("landing.html")

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, message="You don't have access to that."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="That page doesn't exist."), 404
    @app.errorhandler(500)
    def internal_error(e):
        db.session.rollback()
        return render_template(
            "error.html",
            code=500,
            message="Something went wrong. Please try again later."
        ), 500
    with app.app_context():
        db.create_all()
        _seed_admin_account(app)
        from app.services import ml_engine
        ml_engine.load_or_train(app)

    from app.services.auto_shutdown import start_background_monitor
    if not app.config.get("TESTING"):
        start_background_monitor(app)

    return app


def create_admin_app(config_class=Config):
    """
    A second, admin-only Flask app — meant to run as its own process on its
    own port (see run_admin.py), with its own separate login page
    (/admin/login), completely apart from the main user-facing app.

    It shares the SAME database (SQLALCHEMY_DATABASE_URI in config.py is
    unchanged) so admins/sub-admins here see live data from the main app.
    It does NOT register dashboard_bp or proxy_bp (regular users can't use
    this process to reach their dashboard or deployed apps), and it does
    NOT start the background auto-shutdown monitor or the ML engine —
    those already run in the main process (run.py); starting them again
    here would just duplicate work against the same SQLite file and risk
    write conflicts.

    auth_bp is still registered (needed for "Sign out"), and billing_bp is
    still registered (needed for the plan-chip link that sub-admins see
    in the nav) — without them, base.html's url_for() calls would raise
    a BuildError and the page would fail to render, which looks exactly
    like "panel me kuch dikhta nahi".
    """
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Browsers scope cookies by DOMAIN, not port — so without this, logging
    # in here (port 5001) and on the main app (port 5000, same "localhost"
    # domain) would share the exact same session cookie, making the two
    # logins overwrite each other. A distinct cookie name keeps them fully
    # independent: you can be logged into the main app as a regular user
    # AND logged into this admin app as admin/sub-admin at the same time,
    # in the same browser.
    app.config["SESSION_COOKIE_NAME"] = "deplib_admin_session"

    db.init_app(app)
    login_manager.init_app(app)
    app.jinja_env.globals["endpoint_exists"] = lambda name: name in app.view_functions

    from app.models import User

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    from app.blueprints.auth import bp as auth_bp
    from app.blueprints.billing import bp as billing_bp
    from app.blueprints.admin import bp as admin_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(billing_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_admin_badge():
        from app.models import SubscriptionRequest, SubAdmin
        result = {"pending_requests_count": 0, "is_sub_admin": False}
        if current_user.is_authenticated:
            if current_user.is_admin:
                count = SubscriptionRequest.query.filter_by(status="pending").count()
                result["pending_requests_count"] = count
            elif SubAdmin.query.filter_by(user_id=current_user.id, is_active=True).first():
                result["is_sub_admin"] = True
        return result

    @app.route("/")
    def landing():
        from flask import redirect, url_for
        if current_user.is_authenticated:
            return redirect(url_for("admin.index"))
        return redirect(url_for("admin.admin_login"))

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, message="You don't have access to that."), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="That page doesn't exist."), 404

    # Tables already exist (created by the main process) — this is just a
    # safety net for the case where the admin process is started first.
    with app.app_context():
        db.create_all()

    return app


def _seed_admin_account(app):
    """
    Ensures exactly one fixed admin account exists, using the credentials in
    config (ADMIN_USERNAME / ADMIN_EMAIL / ADMIN_PASSWORD). Runs once per
    startup — if the account already exists this is a no-op, so it's safe to
    call on every boot.
    """
    from app.models import User

    username = app.config["ADMIN_USERNAME"]
    email = app.config["ADMIN_EMAIL"].lower()
    password = app.config["ADMIN_PASSWORD"]

    existing = User.query.filter(
        (User.username == username) | (User.email == email)
    ).first()
    if existing:
        if not existing.is_admin:
            existing.is_admin = True
            db.session.commit()
        _enforce_single_admin(app, keep_id=existing.id)
        return

    admin = User(username=username, email=email, is_admin=True)
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()

    _enforce_single_admin(app, keep_id=admin.id)


def _enforce_single_admin(app, keep_id):
    """
    Belt-and-suspenders: if SINGLE_ADMIN_MODE is on, make sure no other user
    row is left with is_admin=True from earlier testing/config — only the
    seeded admin account keeps admin rights.
    """
    if not app.config.get("SINGLE_ADMIN_MODE", True):
        return
    from app.models import User
    stray_admins = User.query.filter(User.is_admin.is_(True), User.id != keep_id).all()
    if stray_admins:
        for u in stray_admins:
            u.is_admin = False
        db.session.commit()