from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to continue."
login_manager.login_message_category = "info"
login_manager.session_protection = "strong"

#  to prorect ussesr form acessing private feature
from flask import redirect, url_for, flash

@login_manager.unauthorized_handler
def unauthorized():
    flash("Please log in to continue.", "warning")
    return redirect(url_for("auth.login"))
