from __future__ import annotations

import os

from ..models import (AccessCredential, Administrator, ApplicationStatus, DomainError, Permit, PermitApplication,
                      PermitStatus, UniversityMember, User)
from ..repositories import Repository
from .auth_service import require_role
from .clock import Clock
from .errors import NotFoundError, ValidationError
from .external import UniversityDatabase
from .notification_service import NotificationService
from .rules import BusinessRules, SemesterCalendar

HOLDING = (PermitStatus.ACTIVE, PermitStatus.SUSPENDED)


class PermitService:
    """FR-03, FR-04, FR-05: application, review, digital permit, revocation and renewal (UC-03..UC-06, UC-21)."""

    def __init__(self, users: Repository[User], applications: Repository[PermitApplication],
                 credentials: Repository[AccessCredential], university_db: UniversityDatabase,
                 notifications: NotificationService, calendar: SemesterCalendar, rules: BusinessRules, clock: Clock):
        self._users = users
        self._applications = applications
        self._credentials = credentials
        self._university_db = university_db
        self._notifications = notifications
        self._calendar = calendar
        self._rules = rules
        self._clock = clock

    # ---- queries -----------------------------------------------------------------
    def permit_of(self, member_id: str) -> Permit | None:
        """The member's current permit: active or suspended first, otherwise the most recent one."""
        permits = self._credentials.find(lambda c: isinstance(c, Permit) and c.member_id == member_id)
        holding = [p for p in permits if p.status in HOLDING]
        if holding:
            return holding[0]
        return max(permits, key=lambda p: p.issued_at, default=None)

    def all_permits(self) -> list[Permit]:
        return sorted(self._credentials.find(lambda c: isinstance(c, Permit)), key=lambda p: p.issued_at, reverse=True)

    def applications_of(self, member_id: str) -> list[PermitApplication]:
        return sorted(self._applications.find(lambda a: a.member_id == member_id), key=lambda a: a.submitted_at,
                      reverse=True)

    def pending_applications(self) -> list[PermitApplication]:
        """UC-05 step 2: oldest first."""
        return sorted(self._applications.find(lambda a: a.status == ApplicationStatus.PENDING),
                      key=lambda a: a.submitted_at)

    def get_application(self, app_id: str) -> PermitApplication:
        app = self._applications.get(app_id)
        if app is None:
            raise NotFoundError("Application not found")
        return app

    def semesters(self):
        today = self._clock.today()
        return {"current": self._calendar.current(today), "next": self._calendar.next(today)}

    # ---- UC-03 Apply for Permit ----------------------------------------------------
    def apply(self, member: UniversityMember, semester: str, document_name: str, document_size: int,
              document_path: str) -> PermitApplication:
        require_role(member, "STUDENT", "STAFF", "VIP")
        self._check_no_open_permit(member)
        if not member.get_vehicles():
            raise ValidationError("Register a vehicle first (Manage Vehicles)")
        self._check_document(document_name, document_size)
        term = self.semesters().get(semester)
        if term is None:
            raise ValidationError("Choose the current or the next semester")

        verification_needed = False
        try:
            if self._university_db.verify_status(member.university_id) != "ACTIVE":
                raise ValidationError("Application rejected: you are not an active member of the university")
        except ConnectionError:
            verification_needed = True  # 5b: the administrator checks the status manually

        app = member.apply_for_permit(document_path, term.start, term.end, self._clock.now())
        app.verification_needed = verification_needed
        self._applications.add(app)
        self._notifications.notify_admins(f"New permit application {app.id} from {member.name} is waiting.")
        return app

    # ---- FR-05 renewal --------------------------------------------------------------
    def request_renewal(self, member: UniversityMember) -> PermitApplication:
        require_role(member, "STUDENT", "STAFF", "VIP")
        permit = self.permit_of(member.id)
        today = self._clock.today()
        if permit is None or permit.status in (PermitStatus.REVOKED,):
            raise ValidationError("You have no permit to renew; apply for a new one")
        if permit.status == PermitStatus.SUSPENDED:
            raise ValidationError("Your permit is suspended; pay the overdue fines first")
        if permit.status == PermitStatus.ACTIVE and (permit.end_date - today).days > self._rules.renewal_window_days:
            raise ValidationError(f"Renewal opens {self._rules.renewal_window_days} days before your permit ends")
        if self._pending_of(member.id):
            raise ValidationError("You already have a pending application")
        term = self._calendar.next(permit.end_date)       # the semester after the permit's own
        if term.end < today:
            term = self._calendar.current(today)
        app = member.apply_for_permit("(renewal - no new document)", term.start, term.end, self._clock.now(),
                                      renewal_of=permit.id)
        self._applications.add(app)
        self._notifications.notify_admins(f"Renewal request {app.id} from {member.name} is waiting.")
        return app

    # ---- UC-05 Review Permit Application --------------------------------------------
    def review(self, admin: Administrator, app_id: str, approve: bool, reason: str = "") -> Permit | None:
        require_role(admin, "ADMIN")
        app = self.get_application(app_id)
        member = self._users.get(app.member_id)
        plates = [v.plate for v in member.get_vehicles()]
        if approve and not app.renewal_of:
            existing = self.permit_of(member.id)
            if existing and existing.status in HOLDING:
                raise ValidationError(f"Applicant already has permit {existing.id} (BR-01)")
        try:
            permit = admin.review_application(app, approve, reason, plates, self._clock.now())
        except DomainError as e:
            raise ValidationError(str(e)) from e

        if approve and app.renewal_of:
            permit = self._credentials.get(app.renewal_of)
            permit.renew(app.semester_start, app.semester_end)
            permit.set_plates(plates)
            self._credentials.update(permit)
            app.permit_id = permit.id
        elif approve:
            self._credentials.add(permit)
        self._applications.update(app)

        if approve:
            self._notifications.notify_user(member, f"Your permit {permit.id} ({permit.type.value}) is approved, "
                                                    f"valid {permit.start_date} to {permit.end_date}.")
        else:
            self._notifications.notify_user(member, f"Your permit application {app.id} was rejected: "
                                                    f"{app.rejection_reason}")
        return permit

    # ---- UC-06 Revoke Permit -----------------------------------------------------------
    def revoke(self, admin: Administrator, permit_id: str, reason: str) -> Permit:
        require_role(admin, "ADMIN")
        permit = self._credentials.get(permit_id)
        if not isinstance(permit, Permit):
            raise NotFoundError("Permit not found")
        try:
            admin.revoke_permit(permit, reason)
        except DomainError as e:
            raise ValidationError(str(e)) from e
        self._credentials.update(permit)
        self._notifications.notify_user(self._users.get(permit.member_id),
                                        f"Your permit {permit.id} was revoked: {permit.revoke_reason}")
        return permit

    # ---- helpers ----------------------------------------------------------------------
    def _pending_of(self, member_id: str) -> PermitApplication | None:
        return self._applications.first(lambda a: a.member_id == member_id and a.status == ApplicationStatus.PENDING)

    def _check_no_open_permit(self, member: UniversityMember) -> None:
        permit = self.permit_of(member.id)
        if permit and permit.status in HOLDING:
            raise ValidationError(f"You already have permit {permit.id} ({permit.status.value})")
        if self._pending_of(member.id):
            raise ValidationError("You already have a pending application")

    def _check_document(self, name: str, size: int) -> None:
        ext = os.path.splitext(name or "")[1].lower()
        if ext not in self._rules.document_types:
            raise ValidationError("Upload the registration document as PDF, JPG or PNG")
        if size <= 0 or size > self._rules.max_document_bytes:
            raise ValidationError("The document must be smaller than 5 MB")
