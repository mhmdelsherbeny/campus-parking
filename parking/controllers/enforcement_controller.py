from __future__ import annotations

from flask import redirect, render_template, request, url_for

from ..models import ViolationType
from .base import BaseController


class EnforcementController(BaseController):
    """Security Staff screens (OfficerView / EnforcementController of SD-04): UC-12 Record Violation,
    UC-11 Override Barrier, and the alerts of UC-24."""
    name = "enforcement"
    url_prefix = "/officer"

    def register_routes(self) -> None:
        self.route("/", self.dashboard, roles=("OFFICER",))
        self.route("/violations", self.record_violation, methods=("POST",), roles=("OFFICER",))
        self.route("/override", self.override, methods=("POST",), roles=("OFFICER",))

    def dashboard(self):
        officer = self.current_user()
        ctx = self.ctx
        return render_template(
            "officer/dashboard.html", officer=officer, zones=ctx.access.zones(), gates=ctx.access.gates(),
            alerts=ctx.notifications.for_user(officer.id, "ALERT")[:10], sessions=ctx.access.open_sessions(),
            decisions=ctx.access.recent_decisions(10), violations=ctx.enforcement.by_officer(officer.id)[:10],
            overrides=ctx.access.overrides()[:5], now=ctx.clock.now(),
            types=[ViolationType.WRONG_ZONE, ViolationType.NO_VALID_PERMIT], form=request.args)

    def record_violation(self):
        f = request.form
        ok = self.attempt(lambda: self.ctx.enforcement.record(
            self.current_user(), f.get("plate", ""), f.get("zone_id", ""), ViolationType(f.get("type")),
            f.get("notes", "")), "Violation {result.id} saved; fine {result.fine.fine_id} of "
                                 "{result.fine.amount:.0f} EGP issued.")
        if ok:
            return redirect(url_for("enforcement.dashboard"))
        return redirect(url_for("enforcement.dashboard", plate=f.get("plate", ""), zone_id=f.get("zone_id", ""),
                                notes=f.get("notes", "")))

    def override(self):
        f = request.form
        self.attempt(lambda: self.ctx.access.override(self.current_user(), f.get("gate_id", ""), f.get("reason", "")),
                     "Barrier opened. Override {result.id} logged.")
        return redirect(url_for("enforcement.dashboard"))
