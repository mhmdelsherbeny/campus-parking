"""Interfaces to the external systems of Phase 1, Section 3, with simulated implementations.

Each interface is small (Interface Segregation) and the services depend only on it
(Dependency Inversion): the real university systems can be plugged in without changing a service.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from abc import ABC, abstractmethod


# ---- University Database (UC-20 Verify University Status) ------------------------
class UniversityDatabase(ABC):
    @abstractmethod
    def verify_status(self, university_id: str) -> str:
        """Return 'ACTIVE' or 'INACTIVE'. Raise ConnectionError if unreachable."""


class SimulatedUniversityDatabase(UniversityDatabase):
    def __init__(self, records: dict[str, str] | None = None):
        self.records = dict(records or {})
        self.reachable = True

    def verify_status(self, university_id: str) -> str:
        if not self.reachable:
            raise ConnectionError("University Database unreachable")
        return self.records.get(university_id, "INACTIVE")


# ---- Payment gateway (FR-13) ------------------------------------------------------
class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, amount: float, card_number: str) -> tuple[bool, str, str]:
        """Return (approved, transaction_id, message)."""


class SimulatedPaymentGateway(PaymentGateway):
    """Approves every card except test card numbers ending in 0002 (decline), like real test gateways.
    `decline_all` lets a test force a decline (AT-19 a)."""

    def __init__(self):
        self.decline_all = False
        self._count = 0

    def charge(self, amount: float, card_number: str) -> tuple[bool, str, str]:
        digits = "".join(c for c in card_number if c.isdigit())
        if self.decline_all or len(digits) < 12 or digits.endswith("0002"):
            return False, "", "Card declined by the payment gateway"
        self._count += 1
        return True, f"TXN{self._count:06d}", "Approved"


# ---- Email/SMS service (notifications) -----------------------------------------
class MessageSender(ABC):
    @abstractmethod
    def deliver(self, recipient: str, channel: str, message: str) -> bool: ...


class SimulatedMessageSender(MessageSender):
    """Pretends to send emails/SMS; the Notification records act as the outbox."""

    def __init__(self):
        self.available = True

    def deliver(self, recipient: str, channel: str, message: str) -> bool:
        return self.available


# ---- Passwords (NFR-03: salted hashes) -----------------------------------------
class PasswordHasher:
    ITERATIONS = 60_000

    def hash(self, password: str) -> str:
        salt = os.urandom(16).hex()
        return f"{salt}${self._digest(password, salt)}"

    def verify(self, password: str, stored: str) -> bool:
        salt, digest = stored.split("$", 1)
        return hmac.compare_digest(self._digest(password, salt), digest)

    def _digest(self, password: str, salt: str) -> str:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), self.ITERATIONS).hex()
