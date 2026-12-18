"""Business rule values (Phase 1, Section 5.3) and the semester calendar.

Kept in one place so a change of policy is a change of data, not code (Open/Closed).
Fine amounts are not here: they live in Tariff objects that the administrator edits (FR-14).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class BusinessRules:
    max_vehicles: int = 2                                   # BR-01
    reminder_days_before_expiry: int = 14                   # BR-02
    max_stay: timedelta = timedelta(hours=12)               # BR-12
    overstay_grace: timedelta = timedelta(minutes=15)       # BR-08
    overstay_check_every: timedelta = timedelta(minutes=5)  # Phase 2 assumption
    document_types: tuple[str, ...] = (".pdf", ".jpg", ".jpeg", ".png")
    max_document_bytes: int = 5 * 1024 * 1024
    renewal_window_days: int = 14


@dataclass(frozen=True)
class Semester:
    name: str
    start: date
    end: date


class SemesterCalendar:
    """Spring 1 Feb - 31 May, Summer 1 Jun - 31 Aug, Fall 1 Sep - 31 Jan (BR-02: one permit per semester)."""

    def current(self, day: date) -> Semester:
        y = day.year
        if day.month == 1:
            return Semester(f"Fall {y - 1}", date(y - 1, 9, 1), date(y, 1, 31))
        if day.month <= 5:
            return Semester(f"Spring {y}", date(y, 2, 1), date(y, 5, 31))
        if day.month <= 8:
            return Semester(f"Summer {y}", date(y, 6, 1), date(y, 8, 31))
        return Semester(f"Fall {y}", date(y, 9, 1), date(y + 1, 1, 31))

    def next(self, day: date) -> Semester:
        return self.current(self.current(day).end + timedelta(days=1))
