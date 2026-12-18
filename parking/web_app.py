"""Flask application factory: connects the controllers, the views (Jinja templates) and the AppContext."""
from __future__ import annotations

import os
import secrets

from flask import Flask, g, render_template

from .app_context import AppContext
from .controllers import CONTROLLERS
from .controllers.base import load_user
from .models import DomainError

VIEWS = os.path.join(os.path.dirname(__file__), "views")


def create_app(ctx: AppContext, secret_key: str | None = None) -> Flask:
    app = Flask(__name__, template_folder=os.path.join(VIEWS, "templates"),
                static_folder=os.path.join(VIEWS, "static"))
    app.secret_key = secret_key or secrets.token_hex(16)
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024   # uploads; the service enforces the 5 MB rule
    app.extensions["parking_ctx"] = ctx

    for controller_class in CONTROLLERS:
        app.register_blueprint(controller_class(ctx).bp)

    @app.before_request
    def before_request():
        ctx.scheduler.tick()       # the Scheduler actor (daily job + overstay check)
        load_user(ctx)

    @app.context_processor
    def globals_for_views():
        clock = ctx.clock
        return {"current_user": g.get("user"), "now": clock.now(),
                "clock_simulated": getattr(clock, "simulated", False)}

    @app.errorhandler(DomainError)
    def domain_error(e):
        return render_template("error.html", message=str(e)), 404

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", message="Page not found"), 404

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("error.html", message="The file is too large (maximum 5 MB)"), 413

    return app
