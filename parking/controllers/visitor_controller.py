from __future__ import annotations

import segno
from flask import redirect, render_template, request, url_for

from .base import BaseController


class VisitorController(BaseController):
    """UC-07 Request Visitor Pass and UC-22 Generate QR Pass. No login (FR-01, FR-06)."""
    name = "visitor"
    url_prefix = "/visitor"

    def register_routes(self) -> None:
        self.route("/pass", self.request_pass, methods=("GET", "POST"))
        self.route("/pass/<pass_id>", self.show_pass)

    def request_pass(self):
        form = request.form
        if request.method == "POST":
            outcome = self.attempt(lambda: self.ctx.visitors.request(
                form.get("name", ""), form.get("contact", ""), form.get("plate", ""), self.form_date("visit_date")))
            if outcome:
                visitor_pass, is_new = outcome.value
                return redirect(url_for("visitor.show_pass", pass_id=visitor_pass.id, existing=0 if is_new else 1))
        return render_template("visitor/request.html", form=form, today=self.ctx.clock.today())

    def show_pass(self, pass_id):
        visitor_pass = self.ctx.visitors.get(pass_id)
        qr_image = segno.make(visitor_pass.qr_code, error="m").svg_data_uri(scale=8, dark="#1f2a44")
        return render_template("visitor/pass.html", vp=visitor_pass, qr_image=qr_image,
                               existing=request.args.get("existing") == "1")
