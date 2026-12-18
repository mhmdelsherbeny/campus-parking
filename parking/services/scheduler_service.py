from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from ..models import AccessCredential, PassStatus, Permit, PermitStatus, User, VisitorPass
from ..repositories import Repository
from .clock import Clock
from .enforcement_service import EnforcementService
from .fine_service import FineService
from .notification_service import NotificationService
from .rules import BusinessRules


@dataclass
class JobLog:
    ran_at: datetime
    suspended: list[str] = field(default_factory=list)
    expired: list[str] = field(default_factory=list)
    reminders: list[str] = field(default_factory=list)
    passes_expired: list[str] = field(default_factory=list)

    def summary(self) -> str:
        return (f"{self.ran_at:%Y-%m-%d %H:%M}: {len(self.suspended)} suspended, {len(self.expired)} expired, "
                f"{len(self.reminders)} reminders, {len(self.passes_expired)} visitor passes expired")


class SchedulerService:
    """The Scheduler actor: AD-05 daily permit and fine job (UC-19, FR-05, BR-02, BR-10)
    and the overstay check every 5 minutes (UC-13, BR-12).

    tick() is called before every web request, so the jobs run on time without a separate process.
    Every job is idempotent: running it twice changes nothing.
    """

    def __init__(self, credentials: Repository[AccessCredential], users: Repository[User],
                 fines: FineService, enforcement: EnforcementService, notifications: NotificationService,
                 rules: BusinessRules, clock: Clock):
        self._credentials = credentials
        self._users = users
        self._fines = fines
        self._enforcement = enforcement
        self._notifications = notifications
        self._rules = rules
        self._clock = clock
        self._last_daily: date | None = None
        self._last_overstay: datetime | None = None
        self.last_log: JobLog | None = None

    def tick(self) -> None:
        now = self._clock.now()
        if self._last_daily != now.date():
            self.run_daily_job()
        if self._last_overstay is None or now - self._last_overstay >= self._rules.overstay_check_every \
                or now < self._last_overstay:
            self.run_overstay_check()

    def run_overstay_check(self):
        self._last_overstay = self._clock.now()
        return self._enforcement.detect_overstays()

    def run_daily_job(self) -> JobLog:
        now = self._clock.now()
        today = now.date()
        log = JobLog(now)
        # fork: three parallel branches in AD-05
        log.suspended = [p.id for p in self._fines.suspend_for_overdue_fines()]
        for permit in self._permits(PermitStatus.ACTIVE, PermitStatus.SUSPENDED):
            if permit.is_past_end(today):
                permit.expire()
                self._credentials.update(permit)
                log.expired.append(permit.id)
                self._notify(permit, f"Your permit {permit.id} has expired. You can request a renewal.")
        for permit in self._permits(PermitStatus.ACTIVE):
            reminder_day = permit.end_date - timedelta(days=self._rules.reminder_days_before_expiry)
            if not permit.reminder_sent and reminder_day <= today <= permit.end_date:
                permit.reminder_sent = True
                self._credentials.update(permit)
                log.reminders.append(permit.id)
                self._notify(permit, f"Reminder: your permit {permit.id} ends on {permit.end_date}. "
                                     f"Request a renewal online.")
        for visitor_pass in self._credentials.find(lambda c: isinstance(c, VisitorPass)
                                                   and c.status == PassStatus.VALID and now > c.valid_until):
            visitor_pass.expire()
            self._credentials.update(visitor_pass)
            log.passes_expired.append(visitor_pass.id)
        self._notifications.retry_failed()
        self._last_daily = today
        self.last_log = log
        return log

    def _permits(self, *statuses: PermitStatus) -> list[Permit]:
        return self._credentials.find(lambda c: isinstance(c, Permit) and c.status in statuses)

    def _notify(self, permit: Permit, message: str) -> None:
        member = self._users.get(permit.member_id)
        if member:
            self._notifications.notify_user(member, message)
