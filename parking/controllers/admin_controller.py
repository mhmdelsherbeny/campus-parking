from __future__ import annotations

import os
from datetime import timedelta

from flask import abort, redirect, render_template, request, send_file, url_for

from ..models import PermitType, ViolationType
from .base import BaseController


class AdminController(BaseController):
    """AdminView: UC-05 Review Permit Application, UC-06 Revoke Permit, UC-16 Resolve Dispute,
    UC-17 Configure Zones & Tariffs, UC-18 Generate Reports."""
    name = "admin"
    url_prefix = "/admin"

    def register_routes(self) -> None:
        r = ("ADMIN",)
        self.route("/", self.dashboard, roles=r)
        self.route("/applications/<app_id>", self.application, roles=r)
        self.route("/applications/<app_id>/decide", self.decide, methods=("POST",), roles=r)
        self.route("/applications/<app_id>/document", self.document, roles=r)
        self.route("/permits", self.permits, roles=r)
        self.route("/permits/<permit_id>/revoke", self.revoke, methods=("POST",), roles=r)
        self.route("/disputes", self.disputes, roles=r)
        self.route("/disputes/<violation_id>", self.resolve, methods=("POST",), roles=r)
        self.route("/config", self.config, roles=r)
        self.route("/config/zones", self.save_zone, methods=("POST",), roles=r)
        self.route("/config/tariffs", self.save_tariff, methods=("POST",), roles=r)
        self.route("/reports", self.reports, roles=r)

    def dashboard(self):
        ctx = self.ctx
        return render_template("admin/dashboard.html", pending=ctx.permits.pending_applications(),
                               disputes=ctx.fines.open_disputes(), zones=ctx.access.zones(),
                               violations=ctx.enforcement.all()[:8], users=ctx.store.users,
                               messages=ctx.notifications.for_user(self.current_user().id)[:6])

    def application(self, app_id):
        app = self.ctx.permits.get_application(app_id)
        member = self.ctx.store.users.get(app.member_id)
        status = "unknown (database unreachable)"
        try:
            status = self.ctx.university_db.verify_status(member.university_id)
        except ConnectionError:
            pass
        return render_template("admin/application.html", app=app, member=member, university_status=status,
                               existing=self.ctx.permits.permit_of(member.id))

    def decide(self, app_id):
        approve = request.form.get("decision") == "approve"
        ok = self.attempt(lambda: self.ctx.permits.review(self.current_user(), app_id, approve,
                                                          request.form.get("reason", "")),
                          "Application approved; digital permit issued." if approve else "Application rejected.")
        return redirect(url_for("admin.dashboard") if ok else url_for("admin.application", app_id=app_id))

    def document(self, app_id):
        app = self.ctx.permits.get_application(app_id)
        path = os.path.join(os.path.dirname(self.ctx.upload_dir), app.document_path) if self.ctx.upload_dir else ""
        if not path or not os.path.isfile(path):
            abort(404)
        return send_file(path)

    def permits(self):
        return render_template("admin/permits.html", permits=self.ctx.permits.all_permits(), users=self.ctx.store.users,
                               passes=self.ctx.visitors.all_passes()[:20])

    def revoke(self, permit_id):
        self.attempt(lambda: self.ctx.permits.revoke(self.current_user(), permit_id, request.form.get("reason", "")),
                     f"Permit {permit_id} revoked.")
        return redirect(url_for("admin.permits"))

    def disputes(self):
        return render_template("admin/disputes.html", disputes=self.ctx.fines.open_disputes(), users=self.ctx.store.users)

    def resolve(self, violation_id):
        cancel = request.form.get("decision") == "cancel"
        self.attempt(lambda: self.ctx.fines.resolve_dispute(self.current_user(), violation_id, cancel),
                     "Fine cancelled." if cancel else "Dispute rejected; the fine is unpaid again.")
        return redirect(url_for("admin.disputes"))

    def config(self):
        return render_template("admin/config.html", zones=self.ctx.access.zones(),
                               tariffs=self.ctx.config.current_tariffs(), types=list(PermitType),
                               vtypes=list(ViolationType), edit=request.args.get("edit"))

    def save_zone(self):
        f = request.form
        types = [PermitType(t) for t in f.getlist("types")]
        capacity = int(f.get("capacity") or 0) if (f.get("capacity") or "0").isdigit() else 0
        self.attempt(lambda: self.ctx.config.save_zone(self.current_user(), f.get("zone_id", ""), f.get("name", ""),
                                                       capacity, types, f.get("visitor_zone") == "on"),
                     "Zone {result.zone_id} saved.")
        return redirect(url_for("admin.config"))

    def save_tariff(self):
        f = request.form
        try:
            amount = float(f.get("amount", "0"))
        except ValueError:
            amount = 0
        self.attempt(lambda: self.ctx.config.set_tariff(self.current_user(), ViolationType(f.get("type")), amount),
                     "New tariff saved. It applies to fines issued from now on.")
        return redirect(url_for("admin.config"))

    def reports(self):
        today = self.ctx.clock.today()
        start = self.form_date("start") or today.replace(day=1)
        end = self.form_date("end") or today
        outcome = self.attempt(lambda: self.ctx.reports.generate(self.current_user(), start, end))
        return render_template("admin/report.html", report=outcome.value, start=start, end=end,
                               last_week=today - timedelta(days=6))
