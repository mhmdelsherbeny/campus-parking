"""Violation, Fine, Dispute, Payment and Tariff.

Composition: a Fine cannot exist without its Violation, and a Dispute cannot
exist without its Fine, so both are stored inside the Violation record.
Fine state changes follow ST-02.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .entity import DomainError, Entity, iso, new_id, to_date, to_dt
from .enums import FineStatus, ViolationType

DUE_DAYS = 14          # BR-10
DISPUTE_DAYS = 7       # BR-09


class Tariff(Entity):
    """Configurable fine amount per violation type (FR-14, BR-08). A new tariff never changes old fines."""

    def __init__(self, violation_type: ViolationType, amount: float, effective_from: datetime,
                 tariff_id: str | None = None):
        if amount <= 0:
            raise DomainError("Amount must be positive")
        self._tariff_id = tariff_id or new_id("T")
        self.violation_type = violation_type
        self._amount = float(amount)
        self.effective_from = effective_from

    @property
    def id(self) -> str:
        return self._tariff_id

    def get_amount(self) -> float:
        return self._amount

    def is_active(self, on: datetime) -> bool:
        return self.effective_from <= on

    def to_dict(self) -> dict:
        return {"tariff_id": self.id, "violation_type": self.violation_type.value, "amount": self._amount,
                "effective_from": iso(self.effective_from)}

    @classmethod
    def from_dict(cls, d: dict) -> "Tariff":
        return cls(ViolationType(d["violation_type"]), d["amount"], to_dt(d["effective_from"]), d["tariff_id"])


class Dispute:
    """A driver's objection to a fine (FR-12, BR-09)."""

    def __init__(self, reason: str, submitted_at: datetime, outcome: str = "", dispute_id: str | None = None):
        if not reason.strip():
            raise DomainError("A dispute needs a reason")
        self.dispute_id = dispute_id or new_id("DSP")
        self.reason = reason.strip()
        self.submitted_at = submitted_at
        self.outcome = outcome

    @staticmethod
    def is_within_window(fine_issued_at: datetime, now: datetime) -> bool:
        return (now.date() - fine_issued_at.date()).days <= DISPUTE_DAYS

    def decide(self, cancel_fine: bool) -> None:
        if self.outcome:
            raise DomainError("This dispute is already decided")
        self.outcome = "UPHELD_CANCELLED" if cancel_fine else "REJECTED"

    def to_dict(self) -> dict:
        return {"dispute_id": self.dispute_id, "reason": self.reason, "submitted_at": iso(self.submitted_at),
                "outcome": self.outcome}

    @classmethod
    def from_dict(cls, d: dict) -> "Dispute":
        return cls(d["reason"], to_dt(d["submitted_at"]), d["outcome"], d["dispute_id"])


class Fine:
    """Amount charged for a violation (FR-11, BR-08, BR-10)."""

    def __init__(self, amount: float, issued_at: datetime, due_date: date | None = None,
                 status: FineStatus = FineStatus.UNPAID, dispute: Dispute | None = None,
                 payment_id: str | None = None, tariff_id: str | None = None, fine_id: str | None = None):
        self.fine_id = fine_id or new_id("F")
        self.amount = amount
        self.issued_at = issued_at
        self.due_date = due_date or (issued_at.date() + timedelta(days=DUE_DAYS))
        self._status = status
        self.dispute = dispute
        self.payment_id = payment_id
        self.tariff_id = tariff_id

    @property
    def status(self) -> FineStatus:
        return self._status

    # ---- ST-02 transitions ----
    def pay(self, payment: "Payment") -> None:
        if self._status == FineStatus.ON_HOLD:
            raise DomainError("This fine is under dispute and cannot be paid")
        self._require(FineStatus.UNPAID)
        self._status, self.payment_id = FineStatus.PAID, payment.payment_id

    def open_dispute(self, reason: str, now: datetime) -> Dispute:
        self._require(FineStatus.UNPAID)
        if not Dispute.is_within_window(self.issued_at, now):
            raise DomainError("Dispute period ended")
        self.dispute = Dispute(reason, now)
        self.put_on_hold()
        return self.dispute

    def put_on_hold(self) -> None:
        self._require(FineStatus.UNPAID)
        self._status = FineStatus.ON_HOLD

    def resolve_dispute(self, cancel_fine: bool) -> None:
        self._require(FineStatus.ON_HOLD)
        self.dispute.decide(cancel_fine)
        self.cancel() if cancel_fine else self.reinstate()

    def cancel(self) -> None:
        self._require(FineStatus.ON_HOLD)
        self._status = FineStatus.CANCELLED

    def reinstate(self) -> None:
        self._require(FineStatus.ON_HOLD)
        self._status = FineStatus.UNPAID

    def is_overdue(self, today: date) -> bool:
        """BR-10: unpaid and undisputed after the 14-day due date."""
        return self._status == FineStatus.UNPAID and today > self.due_date

    def _require(self, *allowed: FineStatus) -> None:
        if self._status not in allowed:
            raise DomainError(f"Fine is {self._status.value}; this action is not allowed")

    def to_dict(self) -> dict:
        return {"fine_id": self.fine_id, "amount": self.amount, "issued_at": iso(self.issued_at),
                "due_date": iso(self.due_date), "status": self._status.value,
                "dispute": self.dispute.to_dict() if self.dispute else None, "payment_id": self.payment_id,
                "tariff_id": self.tariff_id}

    @classmethod
    def from_dict(cls, d: dict) -> "Fine":
        return cls(d["amount"], to_dt(d["issued_at"]), to_date(d["due_date"]), FineStatus(d["status"]),
                   Dispute.from_dict(d["dispute"]) if d["dispute"] else None, d["payment_id"], d["tariff_id"],
                   d["fine_id"])


class Violation(Entity):
    """A breach of a parking rule, recorded by Security Staff or detected as an overstay (FR-10)."""

    def __init__(self, vtype: ViolationType, plate: str, zone_id: str, time: datetime, notes: str = "",
                 officer_id: str | None = None, owner_user_id: str | None = None, owner_contact: str | None = None,
                 fine: Fine | None = None, violation_id: str | None = None):
        self._violation_id = violation_id or new_id("V")
        self._type = vtype
        self.plate = plate
        self.zone_id = zone_id
        self.time = time
        self.notes = notes
        self.officer_id = officer_id            # None = detected automatically by the scheduler
        self.owner_user_id = owner_user_id      # registered member, if any
        self.owner_contact = owner_contact      # visitor pass contact, if any
        self.fine = fine

    @property
    def id(self) -> str:
        return self._violation_id

    violation_id = id

    def get_type(self) -> ViolationType:
        return self._type

    type = property(get_type)

    @property
    def unregistered(self) -> bool:
        return not self.owner_user_id and not self.owner_contact

    def issue_fine(self, tariff: Tariff) -> Fine:
        if self.fine is not None:
            raise DomainError("This violation already has a fine")
        if tariff.violation_type != self._type:
            raise DomainError("Tariff does not match the violation type")
        self.fine = Fine(tariff.get_amount(), self.time, tariff_id=tariff.id)
        return self.fine

    def to_dict(self) -> dict:
        return {"violation_id": self.id, "type": self._type.value, "plate": self.plate, "zone_id": self.zone_id,
                "time": iso(self.time), "notes": self.notes, "officer_id": self.officer_id,
                "owner_user_id": self.owner_user_id, "owner_contact": self.owner_contact,
                "fine": self.fine.to_dict() if self.fine else None}

    @classmethod
    def from_dict(cls, d: dict) -> "Violation":
        return cls(ViolationType(d["type"]), d["plate"], d["zone_id"], to_dt(d["time"]), d["notes"],
                   d["officer_id"], d["owner_user_id"], d["owner_contact"],
                   Fine.from_dict(d["fine"]) if d["fine"] else None, d["violation_id"])


class Payment(Entity):
    """A payment made through the simulated gateway (FR-13). One payment may settle several fines."""

    def __init__(self, amount: float, fine_ids: list[str], payer: str, paid_at: datetime | None = None,
                 transaction_id: str = "", payment_id: str | None = None):
        self._payment_id = payment_id or new_id("PAY")
        self.amount = amount
        self.fine_ids = list(fine_ids)
        self.payer = payer
        self.paid_at = paid_at
        self.transaction_id = transaction_id

    @property
    def id(self) -> str:
        return self._payment_id

    payment_id = id

    def process(self, gateway, card_number: str, now: datetime) -> bool:
        approved, transaction_id, _message = gateway.charge(self.amount, card_number)
        if approved:
            self.transaction_id, self.paid_at = transaction_id, now
        return approved

    def generate_receipt(self) -> str:
        fines = ", ".join(self.fine_ids)
        return (f"Receipt {self.payment_id} | transaction {self.transaction_id} | "
                f"{self.amount:.2f} EGP | fines {fines} | {self.paid_at:%Y-%m-%d %H:%M}")

    def to_dict(self) -> dict:
        return {"payment_id": self.id, "amount": self.amount, "fine_ids": self.fine_ids, "payer": self.payer,
                "paid_at": iso(self.paid_at), "transaction_id": self.transaction_id}

    @classmethod
    def from_dict(cls, d: dict) -> "Payment":
        return cls(d["amount"], d["fine_ids"], d["payer"], to_dt(d["paid_at"]), d["transaction_id"], d["payment_id"])
