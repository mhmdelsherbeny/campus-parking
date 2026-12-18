"""Enumerations from the Phase 2 Class Diagram (Section 11.5)."""
from enum import Enum


class PermitType(str, Enum):
    STUDENT = "STUDENT"
    STAFF = "STAFF"
    VIP = "VIP"


class PermitStatus(str, Enum):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class ApplicationStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class PassStatus(str, Enum):
    VALID = "VALID"
    INSIDE = "INSIDE"
    USED = "USED"
    EXPIRED = "EXPIRED"


class FineStatus(str, Enum):
    UNPAID = "UNPAID"
    ON_HOLD = "ON_HOLD"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class ViolationType(str, Enum):
    OVERSTAY = "OVERSTAY"
    WRONG_ZONE = "WRONG_ZONE"
    NO_VALID_PERMIT = "NO_VALID_PERMIT"


class Direction(str, Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"


class DecisionType(str, Enum):
    OPEN = "OPEN"
    DENY = "DENY"
