"""AccessCredential <- Permit, VisitorPass.

The gate checks any credential the same way: is_valid(now), allows_zone(zone), covers(plate)
(Polymorphism). Each subclass applies its own rules (BR-01, BR-02 vs BR-05).
State changes follow ST-01 (Permit) and ST-03 (VisitorPass).
"""
from __future__ import annotations

import secrets
from abc import abstractmethod
from datetime import date, datetime, time, timedelta

from .entity import DomainError, Entity, iso, new_id, to_date, to_dt
from .enums import PassStatus, PermitStatus, PermitType
from .vehicle import normalize_plate, same_plate


class AccessCredential(Entity):
    def __init__(self, credential_id: str, issued_at: datetime | None):
        self._credential_id = credential_id
        self._issued_at = issued_at or datetime.now()

    @property
    def id(self) -> str:
        return self._credential_id

    credential_id = id

    @property
    def issued_at(self) -> datetime:
        return self._issued_at

    @abstractmethod
    def is_valid(self, now: datetime) -> bool: ...

    @abstractmethod
    def allows_zone(self, zone) -> bool: ...

    @abstractmethod
    def covers(self, plate: str) -> bool: ...

    @abstractmethod
    def denial_reason(self, now: datetime) -> str:
        """Why is_valid() is False, in words the gate shows."""

    @property
    @abstractmethod
    def kind(self) -> str: ...

    @classmethod
    def from_dict(cls, d: dict) -> "AccessCredential":
        return VisitorPass.from_dict(d) if d["kind"] == "PASS" else Permit.from_dict(d)


class Permit(AccessCredential):
    """Semester permit covering the member's registered vehicles (BR-01, BR-02)."""

    def __init__(self, member_id: str, permit_type: PermitType, start_date: date, end_date: date,
                 plates: list[str], status: PermitStatus = PermitStatus.ACTIVE, credential_id: str | None = None,
                 issued_at: datetime | None = None, revoke_reason: str = "", reminder_sent: bool = False):
        super().__init__(credential_id or new_id("PRM"), issued_at)
        self.member_id = member_id
        self._type = permit_type
        self._start_date, self._end_date = start_date, end_date
        self._plates = [normalize_plate(p) for p in plates]
        self._status = status
        self.revoke_reason = revoke_reason
        self.reminder_sent = reminder_sent

    kind = "PERMIT"

    @property
    def type(self) -> PermitType:
        return self._type

    @property
    def start_date(self) -> date:
        return self._start_date

    @property
    def end_date(self) -> date:
        return self._end_date

    @property
    def status(self) -> PermitStatus:
        return self._status

    @property
    def plates(self) -> list[str]:
        return list(self._plates)

    def set_plates(self, plates: list[str]) -> None:
        """Kept in sync with the member's vehicles: the permit covers all of them (BR-01)."""
        self._plates = [normalize_plate(p) for p in plates]

    # ---- AccessCredential ----
    def is_valid(self, now: datetime) -> bool:
        return self._status == PermitStatus.ACTIVE and self._start_date <= now.date() <= self._end_date

    def allows_zone(self, zone) -> bool:
        return zone.allows(self._type)

    def covers(self, plate: str) -> bool:
        return any(same_plate(p, plate) for p in self._plates)

    def denial_reason(self, now: datetime) -> str:
        if self._status != PermitStatus.ACTIVE:
            return f"permit {self._status.value.lower()}"
        if now.date() < self._start_date:
            return "permit not started yet"
        if now.date() > self._end_date:
            return "permit expired"
        return ""

    # ---- ST-01 transitions ----
    def suspend(self) -> None:
        self._require(PermitStatus.ACTIVE)
        self._status = PermitStatus.SUSPENDED

    def restore(self) -> None:
        self._require(PermitStatus.SUSPENDED)
        self._status = PermitStatus.ACTIVE

    def revoke(self, reason: str) -> None:
        self._require(PermitStatus.ACTIVE, PermitStatus.SUSPENDED)
        if not reason.strip():
            raise DomainError("A revocation reason is required")
        self._status, self.revoke_reason = PermitStatus.REVOKED, reason.strip()

    def expire(self) -> None:
        self._require(PermitStatus.ACTIVE, PermitStatus.SUSPENDED)
        self._status = PermitStatus.EXPIRED

    def renew(self, new_start: date, new_end: date) -> None:
        self._require(PermitStatus.EXPIRED, PermitStatus.ACTIVE)
        self._start_date, self._end_date = new_start, new_end
        self._status, self.reminder_sent = PermitStatus.ACTIVE, False

    def is_past_end(self, today: date) -> bool:
        return today > self._end_date

    def _require(self, *allowed: PermitStatus) -> None:
        if self._status not in allowed:
            raise DomainError(f"Permit is {self._status.value}; this action is not allowed")

    def to_dict(self) -> dict:
        return {"kind": "PERMIT", "credential_id": self.id, "issued_at": iso(self._issued_at),
                "member_id": self.member_id, "type": self._type.value, "start_date": iso(self._start_date),
                "end_date": iso(self._end_date), "plates": self._plates, "status": self._status.value,
                "revoke_reason": self.revoke_reason, "reminder_sent": self.reminder_sent}

    @classmethod
    def from_dict(cls, d: dict) -> "Permit":
        return cls(d["member_id"], PermitType(d["type"]), to_date(d["start_date"]), to_date(d["end_date"]),
                   d["plates"], PermitStatus(d["status"]), d["credential_id"], to_dt(d["issued_at"]),
                   d.get("revoke_reason", ""), d.get("reminder_sent", False))


class VisitorPass(AccessCredential):
    """One-entry QR pass for a visitor without an account (BR-05): one entry and one exit,
    valid for at most 24 hours from the start of the visit date, visitor zones only."""

    VALIDITY = timedelta(hours=24)

    def __init__(self, visitor_name: str, contact: str, plate: str, visit_date: date,
                 status: PassStatus = PassStatus.VALID, qr_code: str | None = None,
                 credential_id: str | None = None, issued_at: datetime | None = None):
        super().__init__(credential_id or new_id("VP"), issued_at)
        self._visitor_name = visitor_name.strip()
        self._contact = contact.strip()
        self._plate = normalize_plate(plate)
        self._visit_date = visit_date
        self._valid_until = datetime.combine(visit_date, time.min) + self.VALIDITY
        self._status = status
        self._qr_code = qr_code or self.generate_qr()

    kind = "PASS"

    @property
    def visitor_name(self) -> str:
        return self._visitor_name

    @property
    def contact(self) -> str:
        return self._contact

    @property
    def plate(self) -> str:
        return self._plate

    @property
    def visit_date(self) -> date:
        return self._visit_date

    @property
    def valid_until(self) -> datetime:
        return self._valid_until

    @property
    def qr_code(self) -> str:
        return self._qr_code

    @property
    def status(self) -> PassStatus:
        return self._status

    def generate_qr(self) -> str:
        return f"VP:{secrets.token_hex(6).upper()}"

    # ---- AccessCredential ----
    def is_valid(self, now: datetime) -> bool:
        return (self._status == PassStatus.VALID
                and datetime.combine(self._visit_date, time.min) <= now <= self._valid_until)

    def allows_zone(self, zone) -> bool:
        return zone.visitor_zone

    def covers(self, plate: str) -> bool:
        return same_plate(self._plate, plate)

    def denial_reason(self, now: datetime) -> str:
        if self._status == PassStatus.USED:
            return "visitor pass already used"
        if self._status == PassStatus.INSIDE:
            return "vehicle already inside"
        if self._status == PassStatus.EXPIRED or now > self._valid_until:
            return "visitor pass expired"
        if now.date() < self._visit_date:
            return "visitor pass is for a later date"
        return ""

    def is_overstay(self, now: datetime, grace: timedelta) -> bool:
        return self._status == PassStatus.INSIDE and now > self._valid_until + grace

    # ---- ST-03 transitions ----
    def mark_inside(self) -> None:
        self._require(PassStatus.VALID)
        self._status = PassStatus.INSIDE

    def mark_used(self) -> None:
        self._require(PassStatus.INSIDE)
        self._status = PassStatus.USED

    def expire(self) -> None:
        self._require(PassStatus.VALID)
        self._status = PassStatus.EXPIRED

    def _require(self, *allowed: PassStatus) -> None:
        if self._status not in allowed:
            raise DomainError(f"Visitor pass is {self._status.value}; this action is not allowed")

    def to_dict(self) -> dict:
        return {"kind": "PASS", "credential_id": self.id, "issued_at": iso(self._issued_at),
                "visitor_name": self._visitor_name, "contact": self._contact, "plate": self._plate,
                "visit_date": iso(self._visit_date), "status": self._status.value, "qr_code": self._qr_code}

    @classmethod
    def from_dict(cls, d: dict) -> "VisitorPass":
        return cls(d["visitor_name"], d["contact"], d["plate"], to_date(d["visit_date"]), PassStatus(d["status"]),
                   d["qr_code"], d["credential_id"], to_dt(d["issued_at"]))
