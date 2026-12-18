from __future__ import annotations

import os
import uuid

from flask import redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from .base import BaseController

MEMBER_ROLES = ("STUDENT", "STAFF", "VIP")


class MemberController(BaseController):
    """University member screens: dashboard, UC-02 Manage Vehicles, UC-03 Apply for Permit, UC-04 Renew Permit
    (the PermitView / PermitController of SD-01)."""
    name = "member"
    url_prefix = "/member"

    def register_routes(self) -> None:
        self.route("/", self.dashboard, roles=MEMBER_ROLES)
        self.route("/vehicles", self.add_vehicle, methods=("POST",), roles=MEMBER_ROLES)
        self.route("/vehicles/<plate>/edit", self.edit_vehicle, methods=("POST",), roles=MEMBER_ROLES)
        self.route("/vehicles/<plate>/remove", self.remove_vehicle, methods=("POST",), roles=MEMBER_ROLES)
        self.route("/apply", self.apply, methods=("GET", "POST"), roles=MEMBER_ROLES)
        self.route("/renew", self.renew, methods=("POST",), roles=MEMBER_ROLES)

    def dashboard(self):
        member = self.current_user()
        ctx = self.ctx
        permit = ctx.permits.permit_of(member.id)
        zones = [z for z in ctx.access.zones() if permit and permit.allows_zone(z)]
        return render_template(
            "member/dashboard.html", member=member, permit=permit, zones=zones,
            applications=ctx.permits.applications_of(member.id), fines=ctx.fines.fines_of(member),
            inside=ctx.access.vehicle_inside(member), messages=ctx.notifications.for_user(member.id)[:8],
            today=ctx.clock.today(), renewal_days=ctx.rules.renewal_window_days)

    def add_vehicle(self):
        f = request.form
        self.attempt(lambda: self.ctx.vehicles.add(self.current_user(), f.get("plate", ""), f.get("make", ""),
                                                   f.get("model", ""), f.get("color", "")),
                     "Vehicle {result.plate} saved.")
        return redirect(url_for("member.dashboard"))

    def edit_vehicle(self, plate):
        f = request.form
        self.attempt(lambda: self.ctx.vehicles.edit(self.current_user(), plate, f.get("make", ""),
                                                    f.get("model", ""), f.get("color", "")), "Vehicle updated.")
        return redirect(url_for("member.dashboard"))

    def remove_vehicle(self, plate):
        self.attempt(lambda: self.ctx.vehicles.remove(self.current_user(), plate), f"Vehicle {plate} removed.")
        return redirect(url_for("member.dashboard"))

    def apply(self):
        member = self.current_user()
        if request.method == "POST":
            upload = request.files.get("document")
            name = secure_filename(upload.filename) if upload and upload.filename else ""
            content = upload.read() if upload else b""
            rel_path = f"uploads/{uuid.uuid4().hex[:8]}_{name}"
            ok = self.attempt(lambda: self.ctx.permits.apply(member, request.form.get("semester", "current"),
                                                             name, len(content), rel_path),
                              "Application {result.id} submitted. It is now pending review.")
            if ok:
                self._store_document(rel_path, content)
                return redirect(url_for("member.dashboard"))
        return render_template("member/apply.html", member=member, semesters=self.ctx.permits.semesters(),
                               permit_type=member.get_permit_type().value)

    def renew(self):
        self.attempt(lambda: self.ctx.permits.request_renewal(self.current_user()),
                     "Renewal request {result.id} submitted for {result.semester_start} - {result.semester_end}.")
        return redirect(url_for("member.dashboard"))

    def _store_document(self, rel_path: str, content: bytes) -> None:
        if not self.ctx.upload_dir:
            return
        full = os.path.join(os.path.dirname(self.ctx.upload_dir), rel_path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f:
            f.write(content)
