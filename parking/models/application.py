from __future__ import annotations

from datetime import date, datetime

from .entity import DomainError, Entity, iso, new_id, to_date, to_dt
from .enums import ApplicationStatus, PermitType


class PermitApplication(Entity):
    """A member's request for a permit (new or renewal), reviewed by an administrator (FR-03)."""

    def __init__(self, member_id: str, permit_type: PermitType, document_path: str,
                 semester_start: date, semester_end: date, submitted_at: datetime | None = None,
                 status: ApplicationStatus = ApplicationStatus.PENDING, rejection_reason: str = "",
                 verification_needed: bool = False, renewal_of: str | None = None,
                 reviewed_by: str | None = None, permit_id: str | None = None, application_id: str | None = None):
        self._application_id = application_id or new_id("APP")
        self.member_id = member_id
        self.permit_type = permit_type
        self.document_path = document_path
        self.semester_start = semester_start
        self.semester_end = semester_end
        self.submitted_at = submitted_at or datetime.now()
        self._status = status
        self._rejection_reason = rejection_reason
        self.verification_needed = verification_needed
        self.renewal_of = renewal_of
        self.reviewed_by = reviewed_by
        self.permit_id = permit_id

    @property
    def id(self) -> str:
        return self._application_id

    application_id = id

    def get_status(self) -> ApplicationStatus:
        return self._status

    status = property(get_status)

    @property
    def rejection_reason(self) -> str:
        return self._rejection_reason

    def approve(self, admin_id: str, covered_plates: list[str], now: datetime | None = None):
        """Creates the digital permit (UC-21). For a renewal the service extends the old permit instead."""
        from .credentials import Permit
        self._require_pending()
        self._status, self.reviewed_by = ApplicationStatus.APPROVED, admin_id
        if self.renewal_of:
            return None
        permit = Permit(self.member_id, self.permit_type, self.semester_start, self.semester_end, covered_plates,
                        issued_at=now)
        self.permit_id = permit.id
        return permit

    def reject(self, admin_id: str, reason: str) -> None:
        self._require_pending()
        if not reason or not reason.strip():
            raise DomainError("A rejection reason is required")
        self._status, self._rejection_reason, self.reviewed_by = ApplicationStatus.REJECTED, reason.strip(), admin_id

    def _require_pending(self) -> None:
        if self._status != ApplicationStatus.PENDING:
            raise DomainError(f"Application is already {self._status.value}")

    def to_dict(self) -> dict:
        return {"application_id": self.id, "member_id": self.member_id, "permit_type": self.permit_type.value,
                "document_path": self.document_path, "semester_start": iso(self.semester_start),
                "semester_end": iso(self.semester_end), "submitted_at": iso(self.submitted_at),
                "status": self._status.value, "rejection_reason": self._rejection_reason,
                "verification_needed": self.verification_needed, "renewal_of": self.renewal_of,
                "reviewed_by": self.reviewed_by, "permit_id": self.permit_id}

    @classmethod
    def from_dict(cls, d: dict) -> "PermitApplication":
        return cls(d["member_id"], PermitType(d["permit_type"]), d["document_path"], to_date(d["semester_start"]),
                   to_date(d["semester_end"]), to_dt(d["submitted_at"]), ApplicationStatus(d["status"]),
                   d["rejection_reason"], d["verification_needed"], d["renewal_of"], d["reviewed_by"],
                   d["permit_id"], d["application_id"])
