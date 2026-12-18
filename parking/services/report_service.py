from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from ..models import AccessCredential, Administrator, ParkingSession, Payment, Permit, Violation, Zone
from ..repositories import Repository
from .auth_service import require_role
from .errors import ValidationError


@dataclass
class Report:
    start: date
    end: date
    violations: int
    violations_by_type: dict[str, int]
    permits_issued: int
    fines_paid: int
    revenue: float
    daily_peak_occupancy: list[tuple[date, dict[str, int]]]   # day -> {zone_id: peak vehicles}
    zone_ids: list[str]


class ReportService:
    """FR-15 / UC-18: occupancy, permit, violation and revenue report for a chosen date range."""

    def __init__(self, credentials: Repository[AccessCredential], violations: Repository[Violation],
                 payments: Repository[Payment], sessions: Repository[ParkingSession], zones: Repository[Zone]):
        self._credentials = credentials
        self._violations = violations
        self._payments = payments
        self._sessions = sessions
        self._zones = zones

    def generate(self, admin: Administrator, start: date, end: date) -> Report:
        require_role(admin, "ADMIN")
        if end < start:
            raise ValidationError("The end date must be after the start date")
        if (end - start).days > 366:
            raise ValidationError("Choose a range of at most one year")

        def in_range(dt: datetime | None) -> bool:
            return dt is not None and start <= dt.date() <= end

        violations = [v for v in self._violations.all() if in_range(v.time)]
        permits = [c for c in self._credentials.all() if isinstance(c, Permit) and in_range(c.issued_at)]
        payments = [p for p in self._payments.all() if in_range(p.paid_at)]
        zone_ids = sorted(z.zone_id for z in self._zones.all())
        return Report(
            start, end, len(violations), dict(Counter(v.type.value for v in violations)), len(permits),
            sum(len(p.fine_ids) for p in payments), sum(p.amount for p in payments),
            [(day, self._peaks(day, zone_ids)) for day in self._days(start, end)], zone_ids)

    def _peaks(self, day: date, zone_ids: list[str]) -> dict[str, int]:
        """Highest number of vehicles inside each zone at the same time during the day."""
        day_start = datetime.combine(day, time.min)
        day_end = day_start + timedelta(days=1)
        peaks = {}
        for zone_id in zone_ids:
            events = []
            for s in self._sessions.all():
                if s.zone_id != zone_id:
                    continue
                exit_time = s.exit_time or datetime.max
                if s.entry_time < day_end and exit_time > day_start:
                    events.append((max(s.entry_time, day_start), 1))
                    events.append((min(exit_time, day_end), -1))
            current = peak = 0
            for _, change in sorted(events, key=lambda e: (e[0], e[1])):
                current += change
                peak = max(peak, current)
            peaks[zone_id] = peak
        return peaks

    @staticmethod
    def _days(start: date, end: date):
        day = start
        while day <= end:
            yield day
            day += timedelta(days=1)
