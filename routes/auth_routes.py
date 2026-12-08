"""
routes/auth_routes.py — Login and logout routes.
"""

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from services.auth_service import authenticate_user

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Render the login page and process credential submissions."""
    if g.get("current_user") is not None:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        email = request.form.get("identifier", "")
        password = request.form.get("password", "")

        user = authenticate_user(email, password)
        if user is None:
            flash("Invalid email or password.", "danger")
            return render_template("login.html", identifier=email), 401

        session.clear()
        session["user_id"] = user.id
        flash(f"Welcome back, {user.name}.", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("login.html", identifier="")


@auth_bp.route("/logout", methods=["POST", "GET"])
def logout():
    """Clear the active user session and return to the login screen."""
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
