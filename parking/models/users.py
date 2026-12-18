"""User hierarchy (Generalization): User <- UniversityMember <- Student / FacultyStaff / VIPHolder,
User <- SecurityOfficer, User <- Administrator.

getRole() and getPermitType() are overridden by every subclass (Polymorphism).
Operations that need other objects (zones, tariffs, gates) return new domain objects;
the services save them.
"""
from __future__ import annotations

from abc import abstractmethod
from datetime import datetime

from .entity import DomainError, Entity, new_id
from .enums import PermitType, ViolationType
from .vehicle import Vehicle, same_plate

MAX_VEHICLES = 2  # BR-01


class User(Entity):
    def __init__(self, name: str, email: str, phone: str, password_hash: str, user_id: str | None = None):
        self._user_id = user_id or new_id("U")
        self._name = name
        self._email = email.strip().lower()
        self._phone = phone
        self._password_hash = password_hash

    @property
    def id(self) -> str:
        return self._user_id

    user_id = id

    @property
    def name(self) -> str:
        return self._name

    @property
    def email(self) -> str:
        return self._email

    @property
    def phone(self) -> str:
        return self._phone

    @property
    def password_hash(self) -> str:
        return self._password_hash

    def login(self, password: str, hasher) -> bool:
        return hasher.verify(password, self._password_hash)

    def update_contact(self, email: str, phone: str) -> None:
        self._email, self._phone = email.strip().lower(), phone.strip()

    @abstractmethod
    def get_role(self) -> str: ...

    @property
    def role(self) -> str:
        return self.get_role()

    # ---- persistence ----
    def _base_dict(self) -> dict:
        return {"user_id": self._user_id, "role": self.get_role(), "name": self._name, "email": self._email,
                "phone": self._phone, "password_hash": self._password_hash}

    def to_dict(self) -> dict:
        return self._base_dict()

    @classmethod
    def from_dict(cls, d: dict) -> "User":
        return ROLE_CLASSES[d["role"]]._load(d)

    @classmethod
    def _load(cls, d: dict) -> "User":
        raise NotImplementedError


class UniversityMember(User):
    """A student, staff member or VIP who can own vehicles and hold a permit."""

    def __init__(self, name, email, phone, password_hash, university_id: str,
                 vehicles: list[Vehicle] | None = None, user_id=None):
        super().__init__(name, email, phone, password_hash, user_id)
        self._university_id = university_id
        self._vehicles: list[Vehicle] = list(vehicles or [])

    @property
    def university_id(self) -> str:
        return self._university_id

    def register_vehicle(self, plate: str, make: str, model: str, color: str) -> Vehicle:
        if len(self._vehicles) >= MAX_VEHICLES:
            raise DomainError(f"Rejected: maximum of {MAX_VEHICLES} vehicles")
        vehicle = Vehicle(plate, make, model, color)
        if any(same_plate(v.plate, vehicle.plate) for v in self._vehicles):
            raise DomainError("Plate already registered")
        self._vehicles.append(vehicle)
        return vehicle

    def remove_vehicle(self, plate: str) -> bool:
        before = len(self._vehicles)
        self._vehicles = [v for v in self._vehicles if not same_plate(v.plate, plate)]
        return len(self._vehicles) < before

    def get_vehicles(self) -> list[Vehicle]:
        return list(self._vehicles)

    def find_vehicle(self, plate: str) -> Vehicle | None:
        return next((v for v in self._vehicles if same_plate(v.plate, plate)), None)

    def apply_for_permit(self, document_path: str, semester_start, semester_end, submitted_at=None,
                         renewal_of: str | None = None):
        from .application import PermitApplication
        if not self._vehicles:
            raise DomainError("Register a vehicle first")
        return PermitApplication(self.id, self.get_permit_type(), document_path, semester_start, semester_end,
                                 submitted_at=submitted_at, renewal_of=renewal_of)

    @abstractmethod
    def get_permit_type(self) -> PermitType: ...

    def to_dict(self) -> dict:
        return {**self._base_dict(), "university_id": self._university_id,
                "vehicles": [v.to_dict() for v in self._vehicles], **self._extra()}

    def _extra(self) -> dict:
        return {}

    @classmethod
    def _common(cls, d: dict) -> dict:
        return dict(name=d["name"], email=d["email"], phone=d["phone"], password_hash=d["password_hash"],
                    university_id=d["university_id"], vehicles=[Vehicle.from_dict(v) for v in d["vehicles"]],
                    user_id=d["user_id"])


class Student(UniversityMember):
    def __init__(self, *args, faculty: str = "", academic_year: int = 1, **kwargs):
        super().__init__(*args, **kwargs)
        self._faculty, self._academic_year = faculty, academic_year

    def get_permit_type(self) -> PermitType:
        return PermitType.STUDENT

    def get_role(self) -> str:
        return "STUDENT"

    def _extra(self) -> dict:
        return {"faculty": self._faculty, "academic_year": self._academic_year}

    @classmethod
    def _load(cls, d):
        return cls(**cls._common(d), faculty=d.get("faculty", ""), academic_year=d.get("academic_year", 1))


class FacultyStaff(UniversityMember):
    def __init__(self, *args, department: str = "", job_title: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._department, self._job_title = department, job_title

    def get_permit_type(self) -> PermitType:
        return PermitType.STAFF

    def get_role(self) -> str:
        return "STAFF"

    def _extra(self) -> dict:
        return {"department": self._department, "job_title": self._job_title}

    @classmethod
    def _load(cls, d):
        return cls(**cls._common(d), department=d.get("department", ""), job_title=d.get("job_title", ""))


class VIPHolder(UniversityMember):
    def __init__(self, *args, position: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._position = position

    def get_permit_type(self) -> PermitType:
        return PermitType.VIP

    def get_role(self) -> str:
        return "VIP"

    def _extra(self) -> dict:
        return {"position": self._position}

    @classmethod
    def _load(cls, d):
        return cls(**cls._common(d), position=d.get("position", ""))


class SecurityOfficer(User):
    def __init__(self, name, email, phone, password_hash, badge_number: str = "", shift: str = "", user_id=None):
        super().__init__(name, email, phone, password_hash, user_id)
        self._badge_number, self._shift = badge_number, shift

    @property
    def badge_number(self) -> str:
        return self._badge_number

    def record_violation(self, plate: str, zone, vtype: ViolationType, now: datetime, notes: str = ""):
        from .enforcement import Violation
        return Violation(vtype, plate, zone.zone_id, now, notes, officer_id=self.id)

    def override_barrier(self, gate, reason: str, now: datetime):
        from .gate import OverrideLog
        if not reason.strip():
            raise DomainError("A reason is required for every override (BR-11)")
        gate.open_barrier()
        return OverrideLog(self.id, gate.gate_id, now, reason.strip())

    def get_role(self) -> str:
        return "OFFICER"

    def to_dict(self) -> dict:
        return {**self._base_dict(), "badge_number": self._badge_number, "shift": self._shift}

    @classmethod
    def _load(cls, d):
        return cls(d["name"], d["email"], d["phone"], d["password_hash"], d.get("badge_number", ""),
                   d.get("shift", ""), d["user_id"])


class Administrator(User):
    def __init__(self, name, email, phone, password_hash, admin_level: int = 1, user_id=None):
        super().__init__(name, email, phone, password_hash, user_id)
        self._admin_level = admin_level

    def review_application(self, app, approve: bool, reason: str, covered_plates: list[str], now=None):
        """Approve -> returns the new Permit (None for a renewal); reject -> returns None (UC-05)."""
        if approve:
            return app.approve(self.id, covered_plates, now)
        app.reject(self.id, reason)
        return None

    def revoke_permit(self, permit, reason: str) -> None:
        permit.revoke(reason)

    def resolve_dispute(self, fine, cancel_fine: bool) -> None:
        fine.resolve_dispute(cancel_fine)

    def configure_zone(self, zone, capacity: int, types: list[PermitType], visitor_zone: bool) -> None:
        zone.configure(capacity, types, visitor_zone)

    def set_tariff(self, vtype: ViolationType, amount: float, effective_from):
        from .enforcement import Tariff
        return Tariff(vtype, amount, effective_from)

    def get_role(self) -> str:
        return "ADMIN"

    def to_dict(self) -> dict:
        return {**self._base_dict(), "admin_level": self._admin_level}

    @classmethod
    def _load(cls, d):
        return cls(d["name"], d["email"], d["phone"], d["password_hash"], d.get("admin_level", 1), d["user_id"])


ROLE_CLASSES: dict[str, type[User]] = {
    "STUDENT": Student, "STAFF": FacultyStaff, "VIP": VIPHolder,
    "OFFICER": SecurityOfficer, "ADMIN": Administrator,
}
