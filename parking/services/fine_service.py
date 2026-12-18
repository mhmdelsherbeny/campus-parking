from __future__ import annotations

from ..models import (AccessCredential, Administrator, DomainError, FineStatus, Payment, Permit, PermitStatus,
                      UniversityMember, User, Violation)
from ..repositories import Repository
from .auth_service import require_role
from .clock import Clock
from .errors import NotFoundError, PaymentFailed, PermissionDenied, ValidationError
from .external import PaymentGateway
from .notification_service import NotificationService


class FineService:
    """The PaymentController logic of SD-05 / AD-04.

    FR-12 disputes (UC-15, UC-16, BR-09) and FR-13 payment with suspension and restore (UC-14, UC-27, BR-10).
    """

    def __init__(self, violations: Repository[Violation], payments: Repository[Payment],
                 credentials: Repository[AccessCredential], users: Repository[User], gateway: PaymentGateway,
                 notifications: NotificationService, clock: Clock):
        self._violations = violations
        self._payments = payments
        self._credentials = credentials
        self._users = users
        self._gateway = gateway
        self._notifications = notifications
        self._clock = clock

    # ---- queries -----------------------------------------------------------------
    def fines_of(self, member: User) -> list[Violation]:
        return sorted(self._violations.find(lambda v: v.owner_user_id == member.id), key=lambda v: v.time,
                      reverse=True)

    def open_disputes(self) -> list[Violation]:
        return sorted(self._violations.find(lambda v: v.fine and v.fine.status == FineStatus.ON_HOLD),
                      key=lambda v: v.fine.dispute.submitted_at)

    def get(self, violation_id: str) -> Violation:
        violation = self._violations.get(violation_id)
        if violation is None or violation.fine is None:
            raise NotFoundError("Fine not found")
        return violation

    def payments(self) -> list[Payment]:
        return sorted(self._payments.all(), key=lambda p: p.paid_at, reverse=True)

    # ---- UC-15 Dispute Fine --------------------------------------------------------
    def dispute(self, member: UniversityMember, violation_id: str, reason: str) -> Violation:
        require_role(member, "STUDENT", "STAFF", "VIP")
        violation = self._own(member, violation_id)
        try:
            violation.fine.open_dispute(reason, self._clock.now())
        except DomainError as e:
            raise ValidationError(str(e)) from e
        self._violations.update(violation)
        self._notifications.notify_admins(f"Fine {violation.fine.fine_id} is disputed by {member.name}.")
        return violation

    # ---- UC-16 Resolve Dispute -----------------------------------------------------
    def resolve_dispute(self, admin: Administrator, violation_id: str, cancel_fine: bool) -> Violation:
        require_role(admin, "ADMIN")
        violation = self.get(violation_id)
        try:
            admin.resolve_dispute(violation.fine, cancel_fine)
        except DomainError as e:
            raise ValidationError(str(e)) from e
        self._violations.update(violation)
        owner = self._users.get(violation.owner_user_id) if violation.owner_user_id else None
        result = "accepted: the fine is cancelled" if cancel_fine else "rejected: please pay the fine"
        if owner:
            self._notifications.notify_user(owner, f"Your dispute of fine {violation.fine.fine_id} was {result}.")
        if cancel_fine and owner:
            self._restore_if_clear(owner)
        return violation

    # ---- UC-14 Pay Fine ---------------------------------------------------------------
    def pay(self, violation_ids: list[str], card_number: str, member: UniversityMember | None = None) -> Payment:
        if not violation_ids:
            raise ValidationError("Select at least one fine")
        violations = [self.get(v) for v in violation_ids]
        for v in violations:
            if member is not None and v.owner_user_id != member.id:
                raise PermissionDenied("You can only pay your own fines")
            if v.fine.status == FineStatus.ON_HOLD:
                raise ValidationError(f"Fine {v.fine.fine_id} is under dispute and cannot be paid")
            if v.fine.status != FineStatus.UNPAID:
                raise ValidationError(f"Fine {v.fine.fine_id} is {v.fine.status.value.lower()}")

        payer = member.email if member else (violations[0].owner_contact or violations[0].plate)
        payment = Payment(sum(v.fine.amount for v in violations), [v.fine.fine_id for v in violations], payer)
        if not payment.process(self._gateway, card_number, self._clock.now()):
            raise PaymentFailed("Payment declined; the fine stays unpaid. Check the card and try again.")

        for v in violations:
            v.fine.pay(payment)
            self._violations.update(v)
        self._payments.add(payment)

        receipt = payment.generate_receipt()
        owner = member or (self._users.get(violations[0].owner_user_id) if violations[0].owner_user_id else None)
        if owner:
            self._notifications.notify_user(owner, receipt)
            self._restore_if_clear(owner)
        elif violations[0].owner_contact:
            self._notifications.notify_contact(violations[0].owner_contact, receipt)
        return payment

    # ---- BR-10 -----------------------------------------------------------------------
    def suspend_for_overdue_fines(self) -> list[Permit]:
        """Daily job: a fine unpaid and undisputed after 14 days suspends the owner's active permit."""
        today = self._clock.today()
        suspended = []
        owners = {v.owner_user_id for v in self._violations.all()
                  if v.owner_user_id and v.fine and v.fine.is_overdue(today)}
        for owner_id in owners:
            for permit in self._permits_of(owner_id, PermitStatus.ACTIVE):
                permit.suspend()
                self._credentials.update(permit)
                suspended.append(permit)
                self._notifications.notify_user(self._users.get(owner_id),
                                                f"Your permit {permit.id} is suspended because a fine is overdue. "
                                                f"Pay it to restore the permit.")
        return suspended

    def _restore_if_clear(self, owner: User) -> None:
        """UC-27: restore a suspended permit when no overdue fine remains."""
        today = self._clock.today()
        if any(v.fine.is_overdue(today) for v in self.fines_of(owner) if v.fine):
            return
        for permit in self._permits_of(owner.id, PermitStatus.SUSPENDED):
            permit.restore()
            self._credentials.update(permit)
            self._notifications.notify_user(owner, f"Your permit {permit.id} is active again.")

    def _permits_of(self, member_id: str, status: PermitStatus) -> list[Permit]:
        return self._credentials.find(lambda c: isinstance(c, Permit) and c.member_id == member_id
                                      and c.status == status)

    def _own(self, member: User, violation_id: str) -> Violation:
        violation = self.get(violation_id)
        if violation.owner_user_id != member.id:
            raise NotFoundError("Fine not found")
        return violation
