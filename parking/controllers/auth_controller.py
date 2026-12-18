from __future__ import annotations

from flask import redirect, render_template, request, session, url_for, flash

from ..app_context import DEMO_ACCOUNTS
from ..models import DomainError
from .base import BaseController

HOME_BY_ROLE = {"STUDENT": "member.dashboard", "STAFF": "member.dashboard", "VIP": "member.dashboard",
                "OFFICER": "enforcement.dashboard", "ADMIN": "admin.dashboard"}


class AuthController(BaseController):
    """UC-01 Log In (FR-01)."""
    name = "auth"

    def register_routes(self) -> None:
        self.route("/", self.home)
        self.route("/login", self.login, methods=("GET", "POST"))
        self.route("/logout", self.logout, methods=("POST", "GET"))

    def home(self):
        user = self.current_user()
        if user:
            return redirect(url_for(HOME_BY_ROLE[user.get_role()]))
        return render_template("home.html", zones=self.ctx.access.zones())

    def login(self):
        if request.method == "POST":
            try:
                user = self.ctx.auth.login(request.form.get("email", ""), request.form.get("password", ""))
            except DomainError as e:
                flash(str(e), "error")
                return render_template("login.html", accounts=DEMO_ACCOUNTS, email=request.form.get("email", "")), 401
            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome, {user.name}.", "ok")
            target = request.args.get("next")
            return redirect(target if target and target.startswith("/") else url_for(HOME_BY_ROLE[user.get_role()]))
        return render_template("login.html", accounts=DEMO_ACCOUNTS, email="")

    def logout(self):
        session.clear()
        flash("You are logged out.", "ok")
        return redirect(url_for("auth.home"))
