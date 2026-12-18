"""Base controller: shared helpers for every controller (MVC: the C).

Controllers only translate HTTP requests into service calls and choose the view;
they hold no business rules.
"""
from __future__ import annotations

from datetime import date
from functools import wraps
from typing import Any, Callable, NamedTuple

from flask import Blueprint, flash, g, redirect, request, session, url_for

from ..app_context import AppContext
from ..models import DomainError, User


class Outcome(NamedTuple):
    ok: bool
    value: Any

    def __bool__(self) -> bool:
        return self.ok


class BaseController:
    name: str = ""
    url_prefix: str = ""

    def __init__(self, ctx: AppContext):
        self.ctx = ctx
        self.bp = Blueprint(self.name, __name__, url_prefix=self.url_prefix or None)
        self.register_routes()

    def register_routes(self) -> None:
        raise NotImplementedError

    def route(self, rule: str, handler: Callable, methods=("GET",), roles: tuple[str, ...] | None = None):
        """Register a route; `roles` restricts it to logged-in users with one of these roles (FR-01)."""
        view = self._guard(handler, roles) if roles is not None else handler
        self.bp.add_url_rule(rule, handler.__name__, view, methods=list(methods))

    @staticmethod
    def current_user() -> User | None:
        return g.get("user")

    def _guard(self, handler, roles):
        @wraps(handler)
        def wrapper(*args, **kwargs):
            user = self.current_user()
            if user is None:
                flash("Please log in first.", "error")
                return redirect(url_for("auth.login", next=request.path))
            if roles and user.get_role() not in roles:
                flash("Access denied: your role cannot use this page.", "error")
                return redirect(url_for("auth.home")), 403
            return handler(*args, **kwargs)
        return wrapper

    @staticmethod
    def attempt(action: Callable, success: str | None = None) -> Outcome:
        """Run a service call; a business error becomes a red message instead of a crash."""
        try:
            result = action()
        except DomainError as e:
            flash(str(e), "error")
            return Outcome(False, None)
        if success:
            flash(success.format(result=result) if "{result" in success else success, "ok")
        return Outcome(True, result)

    @staticmethod
    def back(default: str):
        return redirect(request.form.get("next") or request.referrer or default)

    @staticmethod
    def form_date(field: str) -> date | None:
        value = request.form.get(field) or request.args.get(field)
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            return None


def load_user(ctx: AppContext) -> None:
    user_id = session.get("user_id")
    g.user = ctx.store.users.get(user_id) if user_id else None
