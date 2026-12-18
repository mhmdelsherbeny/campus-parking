"""Composition root: the only place that chooses concrete classes and wires the dependencies (DIP)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta

from .models import (AccessCredential, AccessDecision, Administrator, FacultyStaff, Gate, Notification, OverrideLog,
                     ParkingSession, Payment, Permit, PermitApplication, PermitType, SecurityOfficer, Student, Tariff,
                     User, VIPHolder, Violation, ViolationType, Zone)
from .repositories import InMemoryRepository, JsonRepository, Repository
from .services import (AccessService, AuthService, BusinessRules, Clock, ConfigService, EnforcementService,
                       FineService, NotificationService, PasswordHasher, PermitService, ReportService,
                       SchedulerService, SemesterCalendar, SimulatedMessageSender, SimulatedPaymentGateway,
                       SimulatedUniversityDatabase, SystemClock, VehicleService, VisitorService)

UNIVERSITY_RECORDS = {"S1001": "ACTIVE", "S1002": "ACTIVE", "F2001": "ACTIVE", "V5001": "ACTIVE",
                      "S1999": "INACTIVE"}


@dataclass
class Store:
    users: Repository[User]
    applications: Repository[PermitApplication]
    credentials: Repository[AccessCredential]
    zones: Repository[Zone]
    gates: Repository[Gate]
    sessions: Repository[ParkingSession]
    decisions: Repository[AccessDecision]
    overrides: Repository[OverrideLog]
    violations: Repository[Violation]
    tariffs: Repository[Tariff]
    payments: Repository[Payment]
    notifications: Repository[Notification]


@dataclass
class AppContext:
    store: Store
    clock: Clock
    rules: BusinessRules
    calendar: SemesterCalendar
    university_db: SimulatedUniversityDatabase
    gateway: SimulatedPaymentGateway
    sender: SimulatedMessageSender
    auth: AuthService
    notifications: NotificationService
    vehicles: VehicleService
    permits: PermitService
    visitors: VisitorService
    access: AccessService
    enforcement: EnforcementService
    fines: FineService
    config: ConfigService
    reports: ReportService
    scheduler: SchedulerService
    upload_dir: str


def build_store(data_dir: str | None) -> Store:
    def repo(name, factory):
        if data_dir is None:
            return InMemoryRepository()
        return JsonRepository(os.path.join(data_dir, f"{name}.json"), factory)

    return Store(
        users=repo("users", User.from_dict),
        applications=repo("applications", PermitApplication.from_dict),
        credentials=repo("credentials", AccessCredential.from_dict),
        zones=repo("zones", Zone.from_dict),
        gates=repo("gates", Gate.from_dict),
        sessions=repo("sessions", ParkingSession.from_dict),
        decisions=repo("decisions", AccessDecision.from_dict),
        overrides=repo("overrides", OverrideLog.from_dict),
        violations=repo("violations", Violation.from_dict),
        tariffs=repo("tariffs", Tariff.from_dict),
        payments=repo("payments", Payment.from_dict),
        notifications=repo("notifications", Notification.from_dict),
    )


def build_context(data_dir: str | None = None, clock: Clock | None = None,
                  rules: BusinessRules | None = None) -> AppContext:
    """data_dir=None keeps everything in memory (used by the automated tests)."""
    s = build_store(data_dir)
    clock = clock or SystemClock()
    rules = rules or BusinessRules()
    calendar = SemesterCalendar()
    university_db = SimulatedUniversityDatabase(UNIVERSITY_RECORDS)
    gateway = SimulatedPaymentGateway()
    sender = SimulatedMessageSender()

    notifications = NotificationService(s.notifications, s.users, sender, clock)
    enforcement = EnforcementService(s.violations, s.tariffs, s.users, s.credentials, s.zones, s.sessions,
                                     notifications, rules, clock)
    fines = FineService(s.violations, s.payments, s.credentials, s.users, gateway, notifications, clock)
    return AppContext(
        store=s, clock=clock, rules=rules, calendar=calendar, university_db=university_db, gateway=gateway,
        sender=sender,
        auth=AuthService(s.users, PasswordHasher()),
        notifications=notifications,
        vehicles=VehicleService(s.users, s.credentials),
        permits=PermitService(s.users, s.applications, s.credentials, university_db, notifications, calendar,
                              rules, clock),
        visitors=VisitorService(s.credentials, notifications, clock),
        access=AccessService(s.users, s.credentials, s.zones, s.gates, s.sessions, s.decisions, s.overrides,
                             notifications, clock),
        enforcement=enforcement,
        fines=fines,
        config=ConfigService(s.zones, s.tariffs, clock),
        reports=ReportService(s.credentials, s.violations, s.payments, s.sessions, s.zones),
        scheduler=SchedulerService(s.credentials, s.users, fines, enforcement, notifications, rules, clock),
        upload_dir=os.path.join(data_dir, "uploads") if data_dir else "",
    )


def seed(ctx: AppContext, with_permits: bool = True) -> None:
    """Seeded data of Phase 2, Section 10.1 (users, vehicles, zones, tariff, gate)."""
    if ctx.store.users.all():
        return
    h = ctx.auth.hash_password
    s1001 = Student("Ahmed Hassan", "s1001@univ.edu", "01000000001", h("pass1001"), "S1001",
                    faculty="Engineering", academic_year=3)
    s1002 = Student("Mariam Adel", "s1002@univ.edu", "01000000002", h("pass1002"), "S1002",
                    faculty="Commerce", academic_year=1)
    f2001 = FacultyStaff("Dr. Sara Nabil", "f2001@univ.edu", "01000000003", h("pass2001"), "F2001",
                         department="Computer Science", job_title="Lecturer")
    v5001 = VIPHolder("Prof. Karim Fahmy", "v5001@univ.edu", "01000000004", h("pass5001"), "V5001",
                      position="Dean")
    officer = SecurityOfficer("Officer Hany Samir", "o3001@univ.edu", "01000000005", h("pass3001"), "B-3001",
                              "Morning")
    admin = Administrator("Admin Nour Ali", "a4001@univ.edu", "01000000006", h("pass4001"), 1)
    s1001.register_vehicle("ABC-123", "Toyota", "Corolla", "White")
    s1001.register_vehicle("ABC-456", "Hyundai", "Elantra", "Silver")
    f2001.register_vehicle("FAC-777", "Kia", "Sportage", "Black")
    v5001.register_vehicle("VIP-001", "Mercedes", "E200", "Black")
    for user in (s1001, s1002, f2001, v5001, officer, admin):
        ctx.store.users.add(user)

    for zone in (Zone("Z-A", "Zone A - Students", 50, [PermitType.STUDENT]),
                 Zone("Z-C", "Zone C - Students", 30, [PermitType.STUDENT]),
                 Zone("Z-B", "Zone B - Staff", 40, [PermitType.STAFF, PermitType.VIP]),
                 Zone("Z-P", "Zone P - VIP reserved", 10, [PermitType.VIP]),
                 Zone("Z-V", "Zone V - Visitors", 20, [], visitor_zone=True)):
        ctx.store.zones.add(zone)

    start = ctx.clock.now() - timedelta(days=365)
    for vtype, amount in ((ViolationType.OVERSTAY, 100), (ViolationType.WRONG_ZONE, 150),
                          (ViolationType.NO_VALID_PERMIT, 200)):
        ctx.store.tariffs.add(Tariff(vtype, amount, start))
    ctx.store.gates.add(Gate("G1", "Main gate (north)", "G1-DEMO-KEY"))
    ctx.store.gates.add(Gate("G2", "Main gate (south)", "G2-DEMO-KEY"))

    if with_permits:
        term = ctx.calendar.current(ctx.clock.today())
        now = ctx.clock.now()
        for member in (s1001, f2001, v5001):
            ctx.store.credentials.add(Permit(member.id, member.get_permit_type(), term.start, term.end,
                                             [v.plate for v in member.get_vehicles()], issued_at=now))


DEMO_ACCOUNTS = [
    ("Student", "s1001@univ.edu", "pass1001", "has 2 cars and an active permit"),
    ("Student", "s1002@univ.edu", "pass1002", "no car, no permit yet"),
    ("Faculty/Staff", "f2001@univ.edu", "pass2001", "active staff permit"),
    ("VIP", "v5001@univ.edu", "pass5001", "active VIP permit"),
    ("Security Staff", "o3001@univ.edu", "pass3001", ""),
    ("Administrator", "a4001@univ.edu", "pass4001", ""),
]
