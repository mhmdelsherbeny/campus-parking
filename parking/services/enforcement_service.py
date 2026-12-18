from __future__ import annotations

from datetime import datetime

from ..models import (AccessCredential, FineStatus, ParkingSession, SecurityOfficer, Tariff,
                      UniversityMember, User, Violation, ViolationType, VisitorPass, Zone, normalize_plate,
                      same_plate)
from ..repositories import Repository
from .auth_service import require_role
from .clock import Clock
from .errors import NotFoundError, ValidationError
from .notification_service import NotificationService
from .rules import BusinessRules


class EnforcementService:
    """The EnforcementController logic of SD-04 / AD-03.

    FR-10 violations (manual UC-12 and automatic overstay UC-13) and FR-11 fines from the active tariff (UC-25).
    """

    def __init__(self, violations: Repository[Violation], tariffs: Repository[Tariff], users: Repository[User],
                 credentials: Repository[AccessCredential], zones: Repository[Zone],
                 sessions: Repository[ParkingSession], notifications: NotificationService, rules: BusinessRules,
                 clock: Clock):
        self._violations = violations
        self._tariffs = tariffs
        self._users = users
        self._credentials = credentials
        self._zones = zones
        self._sessions = sessions
        self._notifications = notifications
        self._rules = rules
        self._clock = clock

    # ---- tariff -------------------------------------------------------------------
    def find_active_tariff(self, vtype: ViolationType, at: datetime | None = None) -> Tariff:
        at = at or self._clock.now()
        active = [t for t in self._tariffs.all() if t.violation_type == vtype and t.is_active(at)]
        if not active:
            raise ValidationError(f"No tariff is configured for {vtype.value}")
        return max(active, key=lambda t: t.effective_from)

    # ---- UC-12 Record Violation ---------------------------------------------------
    def expected_violation(self, plate: str, zone_id: str) -> ViolationType | None:
        """What the records say about a vehicle parked in a zone: None = it is allowed there (step 4)."""
        zone = self._get_zone(zone_id)
        now = self._clock.now()
        valid = [c for c in self._credentials.all() if c.covers(plate) and (c.is_valid(now) or
                 (isinstance(c, VisitorPass) and c.status.value == "INSIDE"))]
        if not valid:
            return ViolationType.NO_VALID_PERMIT
        if any(c.allows_zone(zone) for c in valid):
            return None
        return ViolationType.WRONG_ZONE

    def record(self, officer: SecurityOfficer, plate: str, zone_id: str, vtype: ViolationType,
               notes: str = "") -> Violation:
        require_role(officer, "OFFICER")
        plate = normalize_plate(plate)
        if not plate:
            raise ValidationError("Enter the plate number")
        if vtype == ViolationType.OVERSTAY:
            raise ValidationError("Overstays are detected automatically by the system")
        zone = self._get_zone(zone_id)
        expected = self.expected_violation(plate, zone.zone_id)
        if expected is None:
            raise ValidationError(f"Records show {plate} is allowed to park in {zone.zone_id}; correct the type "
                                  f"or cancel")
        if expected != vtype:
            raise ValidationError(f"Records show this is a {expected.value.replace('_', ' ').lower()} case; "
                                  f"correct the type or cancel")
        violation = officer.record_violation(plate, zone, vtype, self._clock.now(), notes)
        return self._save_with_fine(violation)

    # ---- UC-13 Detect Overstays (BR-12) ----------------------------------------------
    def detect_overstays(self) -> list[Violation]:
        now = self._clock.now()
        created = []
        for session in self._sessions.find(lambda s: s.is_open and not s.overstay_recorded):
            credential = self._credentials.get(session.credential_id)
            if isinstance(credential, VisitorPass):
                over = credential.is_overstay(now, self._rules.overstay_grace)
            else:
                over = session.is_overstay(now, self._rules.max_stay, self._rules.overstay_grace)
            if not over:
                continue
            violation = Violation(ViolationType.OVERSTAY, session.plate, session.zone_id, now,
                                  notes=f"Entered {session.entry_time:%Y-%m-%d %H:%M}; detected by the system")
            session.overstay_recorded = True
            self._sessions.update(session)
            try:
                created.append(self._save_with_fine(violation))
            except ValidationError:
                continue
        return created

    # ---- UC-25 Issue Fine + UC-26 notify ----------------------------------------------
    def _save_with_fine(self, violation: Violation) -> Violation:
        if self._is_duplicate(violation):
            raise ValidationError("Duplicate: this plate already has the same violation in this zone today")
        owner, contact = self.find_owner(violation.plate)
        violation.owner_user_id = owner.id if owner else None
        violation.owner_contact = contact
        fine = violation.issue_fine(self.find_active_tariff(violation.type, violation.time))
        self._violations.add(violation)

        message = (f"Fine {fine.fine_id}: {fine.amount:.0f} EGP for {violation.type.value.replace('_', ' ').lower()}"
                   f" ({violation.plate}, zone {violation.zone_id}). Due {fine.due_date}. "
                   f"Pay or dispute within 7 days on the parking website (violation {violation.id}).")
        if owner:
            self._notifications.notify_user(owner, message)
        elif contact:
            self._notifications.notify_contact(contact, message)
        else:  # 3a: unregistered vehicle, flagged for the administrator
            self._notifications.notify_admins(f"Unregistered vehicle {violation.plate} fined ({violation.id}).")
        return violation

    def find_owner(self, plate: str) -> tuple[UniversityMember | None, str | None]:
        member = self._users.first(lambda u: isinstance(u, UniversityMember) and u.find_vehicle(plate) is not None)
        if member:
            return member, None
        passes = [c for c in self._credentials.all() if isinstance(c, VisitorPass) and c.covers(plate)]
        if passes:
            return None, max(passes, key=lambda p: p.issued_at).contact
        return None, None

    def _is_duplicate(self, v: Violation) -> bool:
        return self._violations.first(
            lambda o: same_plate(o.plate, v.plate) and o.type == v.type and o.zone_id == v.zone_id
            and o.time.date() == v.time.date() and o.fine and o.fine.status != FineStatus.CANCELLED) is not None

    def _get_zone(self, zone_id: str) -> Zone:
        zone = self._zones.get((zone_id or "").upper())
        if zone is None:
            raise NotFoundError("Zone not found")
        return zone

    # ---- queries ------------------------------------------------------------------
    def get(self, violation_id: str) -> Violation:
        violation = self._violations.get(violation_id)
        if violation is None:
            raise NotFoundError("Violation not found")
        return violation

    def all(self) -> list[Violation]:
        return sorted(self._violations.all(), key=lambda v: v.time, reverse=True)

    def by_officer(self, officer_id: str) -> list[Violation]:
        return [v for v in self.all() if v.officer_id == officer_id]

