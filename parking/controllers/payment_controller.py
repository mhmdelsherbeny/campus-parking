from __future__ import annotations

from flask import abort, flash, redirect, render_template, request, url_for

from ..models import DomainError, UniversityMember
from .base import BaseController

MEMBER_ROLES = ("STUDENT", "STAFF", "VIP")


class PaymentController(BaseController):
    """PaymentView / PaymentController of SD-05: UC-14 Pay Fine (members and visitors) and UC-15 Dispute Fine."""
    name = "payment"
    url_prefix = "/fines"

    def register_routes(self) -> None:
        self.route("/pay", self.pay, methods=("GET", "POST"), roles=MEMBER_ROLES)
        self.route("/<violation_id>/dispute", self.dispute, methods=("POST",), roles=MEMBER_ROLES)
        self.route("/<violation_id>/pay-link", self.pay_link, methods=("GET", "POST"))
        self.route("/receipt/<payment_id>", self.receipt)

    def pay(self):
        member = self.current_user()
        fines = self.ctx.fines.fines_of(member)
        if request.method == "POST":
            return self._charge(request.form.getlist("violation_ids"), member)
        selected = request.args.getlist("v")
        return render_template("fines/pay.html", fines=fines, selected=selected, public=False)

    def pay_link(self, violation_id):
        """The link in the fine notification, so a visitor can pay without an account (UC-14 precondition)."""
        violation = self.ctx.fines.get(violation_id)
        if violation.owner_user_id:
            user = self.current_user()
            if user is None or user.id != violation.owner_user_id:
                flash("Log in to pay this fine.", "error")
                return redirect(url_for("auth.login", next=url_for("payment.pay", v=violation_id)))
            return redirect(url_for("payment.pay", v=violation_id))
        if request.method == "POST":
            return self._charge([violation_id], None, url_for("payment.pay_link", violation_id=violation_id))
        return render_template("fines/pay.html", fines=[violation], selected=[violation_id], public=True)

    def _charge(self, violation_ids, member: UniversityMember | None, back_url: str | None = None):
        try:
            payment = self.ctx.fines.pay(violation_ids, request.form.get("card_number", ""), member)
        except DomainError as e:
            flash(str(e), "error")
            return redirect(back_url or url_for("payment.pay", v=violation_ids))
        flash("Payment approved.", "ok")
        return redirect(url_for("payment.receipt", payment_id=payment.id))

    def receipt(self, payment_id):
        payment = self.ctx.store.payments.get(payment_id)
        if payment is None:
            abort(404)
        return render_template("fines/receipt.html", payment=payment)

    def dispute(self, violation_id):
        self.attempt(lambda: self.ctx.fines.dispute(self.current_user(), violation_id, request.form.get("reason", "")),
                     "Dispute submitted. The fine is on hold until the administrator decides.")
        return redirect(url_for("member.dashboard"))
