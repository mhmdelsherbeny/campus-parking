from __future__ import annotations

import re
from datetime import date

from ..models import AccessCredential, DomainError, PassStatus, VisitorPass, Vehicle, same_plate
from ..repositories import Repository
from .clock import Clock
from .errors import NotFoundError, ValidationError
from .notification_service import NotificationService

PHONE = re.compile(r"^\+?[0-9]{8,15}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class VisitorService:
    """FR-06 / UC-07 Request Visitor Pass: no login, QR pass for one entry and exit within 24 h (BR-05)."""

    def __init__(self, credentials: Repository[AccessCredential], notifications: NotificationService, clock: Clock):
        self._credentials = credentials
        self._notifications = notifications
        self._clock = clock

    def request(self, visitor_name: str, contact: str, plate: str, visit_date: date | None) -> tuple[VisitorPass, bool]:
        """Returns (pass, is_new). An existing valid pass for the same plate and date is returned instead (4a)."""
        errors = []
        if not visitor_name or not visitor_name.strip():
            errors.append("name is required")
        contact = (contact or "").strip().replace(" ", "")
        if not (PHONE.match(contact) or EMAIL.match(contact)):
            errors.append("contact must be a phone number or an email")
        try:
            Vehicle(plate, "-", "-", "-")
        except DomainError:
            errors.append("plate number is invalid")
        if visit_date is None:
            errors.append("visit date is required")
        if errors:
            raise ValidationError("Please fix: " + "; ".join(errors))
        if visit_date < self._clock.today():
            raise ValidationError("The visit date is in the past")

        existing = self._credentials.first(
            lambda c: isinstance(c, VisitorPass) and same_plate(c.plate, plate) and c.visit_date == visit_date
            and c.status in (PassStatus.VALID, PassStatus.INSIDE))
        if existing:
            return existing, False

        visitor_pass = VisitorPass(visitor_name, contact, plate, visit_date, issued_at=self._clock.now())
        self._credentials.add(visitor_pass)
        self._notifications.notify_contact(
            contact, f"Your campus visitor pass {visitor_pass.id} for {visitor_pass.plate} on {visit_date}: "
                     f"QR {visitor_pass.qr_code}. One entry and one exit, visitor zones only.")
        return visitor_pass, True

    def get(self, pass_id: str) -> VisitorPass:
        visitor_pass = self._credentials.get(pass_id)
        if not isinstance(visitor_pass, VisitorPass):
            raise NotFoundError("Visitor pass not found")
        return visitor_pass

    def all_passes(self) -> list[VisitorPass]:
        return sorted(self._credentials.find(lambda c: isinstance(c, VisitorPass)), key=lambda p: p.issued_at,
                      reverse=True)
