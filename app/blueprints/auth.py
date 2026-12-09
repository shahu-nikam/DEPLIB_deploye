import re
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user

from app.extensions import db
from app.models import User

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.index"))
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        error = None
        if len(username) < 3:
            error = "Username must be at least 3 characters."
        elif not EMAIL_RE.match(email):
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif User.query.filter_by(username=username).first():
            error = "That username is already taken."
        elif User.query.filter_by(email=email).first():
            error = "An account with that email already exists."

        if error:
            flash(error, "error")
            return render_template("auth.html", mode="register", username=username, email=email)

        user = User(username=username, email=email)
        user.set_password(password)

        # First account ever created runs the platform (single-operator setup).
        from flask import current_app
        if current_app.config.get("AUTO_PROMOTE_FIRST_USER_TO_ADMIN") and User.query.count() == 0:
            user.is_admin = True

        db.session.add(user)
        db.session.commit()

        login_user(user)
        if user.is_admin:
            flash("Account created — you're the first user, so you're the admin. Welcome to DEPLiB.", "success")
        else:
            flash("Account created — welcome to DEPLiB.", "success")
        return redirect(url_for("dashboard.index"))

    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        if current_user.is_admin:
            return redirect(url_for("admin.index"))
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":
        identifier = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter(
            (User.email == identifier) | (User.username == identifier)
        ).first()

        if user and user.check_password(password):
            login_user(user, remember=bool(request.form.get("remember")))
            flash(f"Welcome back, {user.username}.", "success")
            next_url = request.args.get("next")

            if next_url and next_url.startswith("/"):
                if user.is_admin:
                    return redirect(next_url)
                return redirect(next_url)

            if user.is_admin:
                return redirect(url_for("admin.index"))

            return redirect(url_for("dashboard.index"))

        flash("Incorrect email/username or password.", "error")
        return render_template("auth.html", mode="login", email=identifier)

    return render_template("auth.html", mode="login")


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Signed out.", "info")
    return redirect(url_for("landing"))
