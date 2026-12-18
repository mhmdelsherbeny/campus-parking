"""Automated acceptance tests: one test per acceptance test in Phase 2, Section 10.3 (AT-01 .. AT-22).

The Phase 2 automation plan named AT-03, AT-11, AT-16 and AT-20; all 22 are automated here at the service
level, and AT-01 / AT-09 / AT-21 are also checked through the web app and the REST API in test_web.py.
"""
from datetime import date, datetime, timedelta

import pytest

from parking.models import (ApplicationStatus, Direction, FineStatus, PassStatus, PermitStatus, PermitType,
                            ViolationType)
from parking.services import PaymentFailed, PermissionDenied, ValidationError, require_role

from conftest import fill_zone, give_permit


# FR-01 ---------------------------------------------------------------------------------
def test_AT01_login_and_role_restriction(ctx, users):
    user = ctx.auth.login("s1001@univ.edu", "pass1001")
    assert user.get_role() == "STUDENT"
    with pytest.raises(PermissionDenied):
        require_role(user, "ADMIN")                       # Configure Zones is admin-only
    with pytest.raises(PermissionDenied):
        ctx.config.save_zone(user, "Z-X", "X", 10, [PermitType.STUDENT], False)
    with pytest.raises(ValidationError):
        ctx.auth.login("s1001@univ.edu", "wrong")
    pass_, _ = ctx.visitors.request("Mona Ali", "01012345678", "VIS-100", ctx.clock.today())  # no login
    assert pass_.status == PassStatus.VALID


# FR-02 ---------------------------------------------------------------------------------
def test_AT02_register_vehicle(ctx, users):
    s1002 = users["S1002"]
    ctx.vehicles.add(s1002, "NEW-321", "Nissan", "Sunny", "Blue")
    assert [v.plate for v in s1002.get_vehicles()] == ["NEW-321"]
    assert ctx.store.users.get(s1002.id).find_vehicle("NEW-321") is not None


def test_AT03_third_vehicle_and_duplicate_plate_rejected(ctx, users):
    s1001 = users["S1001"]
    with pytest.raises(ValidationError, match="maximum of 2 vehicles"):
        ctx.vehicles.add(s1001, "XYZ-999", "Fiat", "Tipo", "Red")
    with pytest.raises(ValidationError, match="already registered"):
        ctx.vehicles.add(users["S1002"], "FAC-777", "Fiat", "Tipo", "Red")
    with pytest.raises(ValidationError):
        ctx.vehicles.add(users["S1002"], "fac 777", "Fiat", "Tipo", "Red")   # same plate typed differently
    assert len(s1001.get_vehicles()) == 2


# FR-03 ---------------------------------------------------------------------------------
def test_AT04_apply_and_reject_with_reason(ctx, users):
    s1001, admin = users["S1001"], users["A4001"]
    app = ctx.permits.apply(s1001, "current", "registration.pdf", 1_000_000, "uploads/x.pdf")
    assert app.status == ApplicationStatus.PENDING and app.id.startswith("APP-")
    with pytest.raises(ValidationError, match="reason"):
        ctx.permits.review(admin, app.id, approve=False, reason="")
    ctx.permits.review(admin, app.id, approve=False, reason="document unreadable")
    assert app.status == ApplicationStatus.REJECTED and app.rejection_reason == "document unreadable"
    assert "document unreadable" in ctx.notifications.for_user(s1001.id)[0].message


def test_AT04b_application_checks(ctx, users):
    with pytest.raises(ValidationError, match="PDF"):
        ctx.permits.apply(users["S1001"], "current", "photo.gif", 1000, "x")
    with pytest.raises(ValidationError, match="5 MB"):
        ctx.permits.apply(users["S1001"], "current", "big.pdf", 6 * 1024 * 1024, "x")
    with pytest.raises(ValidationError, match="vehicle"):
        ctx.permits.apply(users["S1002"], "current", "r.pdf", 1000, "x")
    ctx.university_db.reachable = False                               # 5b: saved, verification needed
    app = ctx.permits.apply(users["S1001"], "current", "r.pdf", 1000, "x")
    assert app.verification_needed


# FR-04 ---------------------------------------------------------------------------------
def test_AT05_approve_issues_permit_then_revoke(ctx, users, gate):
    permit = give_permit(ctx, users["S1001"], users["A4001"])
    assert permit.status == PermitStatus.ACTIVE and permit.type == PermitType.STUDENT
    assert (permit.start_date, permit.end_date) == (date(2027, 2, 1), date(2027, 5, 31))
    assert set(permit.plates) == {"ABC-123", "ABC-456"}
    zones = [z.zone_id for z in ctx.access.zones() if permit.allows_zone(z)]
    assert zones == ["Z-A", "Z-C"]
    ctx.permits.revoke(users["A4001"], permit.id, "misuse")
    assert permit.status == PermitStatus.REVOKED
    assert not gate("ABC-123").is_open()


# FR-05 ---------------------------------------------------------------------------------
def test_AT06_expiry_reminder_expiry_and_renewal(ctx, users, clock, s1001_permit):
    s1001 = users["S1001"]
    clock.set(datetime(2027, 5, 16, 9))
    ctx.scheduler.run_daily_job()
    assert not s1001_permit.reminder_sent
    clock.set(datetime(2027, 5, 17, 0, 0))
    ctx.scheduler.run_daily_job()
    ctx.scheduler.run_daily_job()                                       # idempotent
    reminders = [n for n in ctx.notifications.for_user(s1001.id) if n.message.startswith("Reminder")]
    assert len(reminders) == 1
    clock.set(datetime(2027, 6, 1, 0, 0))
    ctx.scheduler.run_daily_job()
    assert s1001_permit.status == PermitStatus.EXPIRED
    renewal = ctx.permits.request_renewal(s1001)
    assert renewal.status == ApplicationStatus.PENDING and renewal.renewal_of == s1001_permit.id
    assert renewal.semester_start > s1001_permit.end_date


# FR-06 ---------------------------------------------------------------------------------
def test_AT07_visitor_pass_without_account(ctx, clock, gate):
    today = clock.today()
    vp, is_new = ctx.visitors.request("Mona Ali", "01012345678", "VIS-100", today)
    assert is_new and vp.status == PassStatus.VALID and vp.qr_code.startswith("VP:")
    assert ctx.notifications.outbox()[0].recipient == "01012345678"
    assert vp.valid_until - datetime.combine(today, datetime.min.time()) == timedelta(hours=24)
    with pytest.raises(ValidationError, match="past"):
        ctx.visitors.request("Mona Ali", "01012345678", "VIS-100", today - timedelta(days=1))
    again, is_new = ctx.visitors.request("Mona Ali", "01012345678", "VIS-100", today)
    assert again.id == vp.id and not is_new                               # 4a: existing pass shown
    decision = gate(vp.qr_code, kind="QR")
    assert decision.is_open() and decision.zone_id == "Z-V"


# FR-07 ---------------------------------------------------------------------------------
def test_AT08_zone_counts_update_on_events(ctx):
    zone = fill_zone(ctx, "Z-A", free_left=1)                             # 49 of 50 occupied
    ctx.access.counter_event("Z-A", Direction.ENTRY)
    assert (zone.occupied, zone.get_free_spaces(), zone.has_space()) == (50, 0, False)
    ctx.access.counter_event("Z-A", Direction.EXIT)
    assert (zone.occupied, zone.get_free_spaces()) == (49, 1)


# FR-08 ---------------------------------------------------------------------------------
def test_AT09_gate_opens_for_active_permit(ctx, s1001_permit, gate):
    import time
    started = time.perf_counter()
    decision = gate("ABC-123")
    assert time.perf_counter() - started < 0.8                           # NFR-01
    assert decision.is_open() and decision.zone_id == "Z-A"
    logged = ctx.access.recent_decisions()[0]
    assert (logged.plate, logged.gate_id, logged.decided_at) == ("ABC-123", "G1", ctx.clock.now())


def test_AT10_unauthorized_denied_and_security_alerted(ctx, users, gate):
    permit = give_permit(ctx, users["F2001"], users["A4001"])
    permit.suspend()
    ctx.store.credentials.update(permit)
    a, b = gate("XYZ-999"), gate("FAC-777")
    assert (a.is_open(), a.reason) == (False, "no valid permit")
    assert (b.is_open(), b.reason) == (False, "permit suspended")
    alerts = ctx.notifications.for_user(users["O3001"].id, "ALERT")
    assert any("XYZ-999" in n.message and "G1" in n.message for n in alerts)
    assert any("FAC-777" in n.message for n in alerts)
    assert len(ctx.access.recent_decisions()) == 2


def test_AT11_only_one_of_two_vehicles_inside(s1001_permit, gate):
    assert gate("ABC-123").is_open()
    denied = gate("ABC-456")
    assert not denied.is_open() and denied.reason == "other registered vehicle is inside"
    assert gate("ABC-123", Direction.EXIT).is_open()
    assert gate("ABC-456").is_open()


def test_AT12_full_zone_alternative_or_no_space(ctx, users, s1001_permit, gate):
    fill_zone(ctx, "Z-A")
    decision = gate("ABC-123")
    assert decision.is_open() and decision.zone_id == "Z-C"
    gate("ABC-123", Direction.EXIT)
    fill_zone(ctx, "Z-C")
    alerts_before = len(ctx.notifications.for_user(users["O3001"].id, "ALERT"))
    decision = gate("ABC-123")
    assert not decision.is_open() and decision.reason == "no space"
    assert len(ctx.notifications.for_user(users["O3001"].id, "ALERT")) == alerts_before


def test_AT13_exit_never_blocked_and_pass_not_reused(ctx, clock, gate):
    vp, _ = ctx.visitors.request("Mona Ali", "01012345678", "VIS-100", clock.today())
    assert gate("VIS-100").is_open() and vp.status == PassStatus.INSIDE
    assert gate("VIS-100", Direction.EXIT).is_open() and vp.status == PassStatus.USED
    again = gate("VIS-100")
    assert not again.is_open()
    assert gate("NEVER-IN", Direction.EXIT).is_open()                       # exit is never blocked


# FR-09 ---------------------------------------------------------------------------------
def test_AT14_manual_override_logged(ctx, users):
    officer = users["O3001"]
    with pytest.raises(ValidationError, match="reason"):
        ctx.access.override(officer, "G1", "")
    log = ctx.access.override(officer, "G1", "ambulance")
    assert (log.officer_id, log.gate_id, log.reason, log.time) == (officer.id, "G1", "ambulance", ctx.clock.now())
    assert ctx.store.gates.get("G1").barrier_openings == 1
    with pytest.raises(PermissionDenied):
        ctx.access.override(users["S1001"], "G1", "let me in")


# FR-10 ---------------------------------------------------------------------------------
def test_AT15_officer_records_wrong_zone(ctx, users, s1001_permit):
    v = ctx.enforcement.record(users["O3001"], "ABC-123", "Z-B", ViolationType.WRONG_ZONE)
    assert (v.type, v.plate, v.zone_id, v.time) == (ViolationType.WRONG_ZONE, "ABC-123", "Z-B", ctx.clock.now())
    assert v.id.startswith("V-") and v.owner_user_id == users["S1001"].id
    with pytest.raises(ValidationError, match="allowed"):                    # 4a records disagree
        ctx.enforcement.record(users["O3001"], "ABC-123", "Z-A", ViolationType.WRONG_ZONE)
    with pytest.raises(ValidationError, match="Duplicate"):                  # 5a duplicate today
        ctx.enforcement.record(users["O3001"], "ABC-123", "Z-B", ViolationType.WRONG_ZONE)


def test_AT16_overstay_detected_after_12h_15m(ctx, clock, s1001_permit, gate):
    clock.set(datetime(2027, 2, 10, 8, 0))
    assert gate("ABC-123").is_open()
    clock.set(datetime(2027, 2, 10, 20, 14))
    assert ctx.enforcement.detect_overstays() == []
    clock.set(datetime(2027, 2, 10, 20, 16))
    created = ctx.enforcement.detect_overstays()
    assert len(created) == 1 and created[0].type == ViolationType.OVERSTAY and created[0].plate == "ABC-123"
    assert ctx.enforcement.detect_overstays() == []
    assert created[0].fine.amount == 100


# FR-11 ---------------------------------------------------------------------------------
def test_AT17_fine_from_active_tariff_and_notification(ctx, users, clock, s1001_permit):
    officer, admin, s1001 = users["O3001"], users["A4001"], users["S1001"]
    v1 = ctx.enforcement.record(officer, "ABC-123", "Z-B", ViolationType.WRONG_ZONE)
    assert (v1.fine.amount, v1.fine.status) == (150, FineStatus.UNPAID)
    assert v1.fine.due_date == clock.today() + timedelta(days=14)
    note = ctx.notifications.for_user(s1001.id)[0]
    assert v1.fine.fine_id in note.message and note.sent_at - v1.time <= timedelta(minutes=1)
    clock.advance(minutes=1)
    ctx.config.set_tariff(admin, ViolationType.WRONG_ZONE, 175)
    clock.advance(minutes=1)
    v2 = ctx.enforcement.record(officer, "ABC-123", "Z-P", ViolationType.WRONG_ZONE)
    assert v2.fine.amount == 175 and v1.fine.amount == 150


# FR-12 ---------------------------------------------------------------------------------
def test_AT18_dispute_within_7_days(ctx, users, clock, s1001_permit):
    officer, admin, s1001 = users["O3001"], users["A4001"], users["S1001"]
    clock.set(datetime(2027, 2, 2, 10))
    fine3 = ctx.enforcement.record(officer, "ABC-456", "Z-B", ViolationType.WRONG_ZONE)
    clock.set(datetime(2027, 2, 7, 10))
    fine1 = ctx.enforcement.record(officer, "ABC-123", "Z-P", ViolationType.WRONG_ZONE)
    clock.set(datetime(2027, 2, 10, 10))                                    # fine1: 3 days, fine3: 8 days
    ctx.fines.dispute(s1001, fine1.id, "I was loading lab equipment")
    assert fine1.fine.status == FineStatus.ON_HOLD
    with pytest.raises(ValidationError, match="under dispute"):
        ctx.fines.pay([fine1.id], "4111111111111111", s1001)
    with pytest.raises(ValidationError, match="Dispute period ended"):
        ctx.fines.dispute(s1001, fine3.id, "late")
    ctx.fines.resolve_dispute(admin, fine1.id, cancel_fine=True)
    assert fine1.fine.status == FineStatus.CANCELLED
    assert "cancelled" in ctx.notifications.for_user(s1001.id)[0].message


# FR-13 ---------------------------------------------------------------------------------
def test_AT19_pay_through_gateway(ctx, users, s1001_permit):
    s1001 = users["S1001"]
    v = ctx.enforcement.record(users["O3001"], "ABC-123", "Z-B", ViolationType.WRONG_ZONE)
    ctx.gateway.decline_all = True
    with pytest.raises(PaymentFailed):
        ctx.fines.pay([v.id], "4111111111111111", s1001)
    assert v.fine.status == FineStatus.UNPAID
    ctx.gateway.decline_all = False
    payment = ctx.fines.pay([v.id], "4111111111111111", s1001)
    assert v.fine.status == FineStatus.PAID and payment.transaction_id.startswith("TXN")
    assert payment.generate_receipt() in ctx.notifications.for_user(s1001.id)[0].message


def test_AT20_overdue_fine_suspends_and_payment_restores(ctx, users, clock, s1001_permit, gate):
    s1001 = users["S1001"]
    clock.set(datetime(2027, 3, 1, 10))
    v = ctx.enforcement.record(users["O3001"], "ABC-123", "Z-B", ViolationType.WRONG_ZONE)
    clock.set(datetime(2027, 3, 15, 0, 1))
    ctx.scheduler.run_daily_job()
    assert s1001_permit.status == PermitStatus.ACTIVE                     # due date 15 Mar not passed yet
    clock.set(datetime(2027, 3, 16, 0, 1))
    ctx.scheduler.run_daily_job()
    assert s1001_permit.status == PermitStatus.SUSPENDED
    assert gate("ABC-123").reason == "permit suspended"
    ctx.fines.pay([v.id], "4111111111111111", s1001)
    assert s1001_permit.status == PermitStatus.ACTIVE
    assert gate("ABC-123").is_open()


# FR-14 ---------------------------------------------------------------------------------
def test_AT21_configure_zones(ctx, users, s1001_permit, gate):
    admin = users["A4001"]
    ctx.config.save_zone(admin, "Z-D", "Zone D", 25, [PermitType.STAFF], False)
    ctx.config.save_zone(admin, "Z-A", "Zone A - Students", 60, [PermitType.STUDENT], False)
    assert "Z-D" in [z.zone_id for z in ctx.access.zones()]
    assert ctx.access.get_zone("Z-A").capacity == 60
    fill_zone(ctx, "Z-A")
    fill_zone(ctx, "Z-C")
    assert gate("ABC-123").reason == "no space"                               # Z-D never offered to students
    with pytest.raises(PermissionDenied):
        ctx.config.save_zone(users["S1001"], "Z-E", "E", 5, [PermitType.STUDENT], False)


# FR-15 ---------------------------------------------------------------------------------
def test_AT22_report_for_date_range(ctx, users, clock, s1001_permit, gate):
    admin, officer, s1001 = users["A4001"], users["O3001"], users["S1001"]
    clock.set(datetime(2027, 3, 3, 9))
    assert gate("ABC-123").is_open()
    v1 = ctx.enforcement.record(officer, "ABC-123", "Z-B", ViolationType.WRONG_ZONE)       # 150
    v2 = ctx.enforcement.record(officer, "ZZZ-999", "Z-A", ViolationType.NO_VALID_PERMIT)  # 200
    clock.set(datetime(2027, 3, 4, 9))
    v3 = ctx.enforcement.record(officer, "ABC-456", "Z-P", ViolationType.WRONG_ZONE)       # 150
    ctx.config.set_tariff(admin, ViolationType.WRONG_ZONE, 100)
    clock.advance(minutes=1)
    ctx.fines.pay([v1.id], "4111111111111111", s1001)
    report = ctx.reports.generate(admin, date(2027, 3, 1), date(2027, 3, 31))
    assert (report.violations, report.fines_paid, report.revenue) == (3, 1, 150)
    assert report.daily_peak_occupancy[2][1]["Z-A"] == 1                   # 3 March
    empty = ctx.reports.generate(admin, date(2027, 4, 1), date(2027, 4, 30))
    assert (empty.violations, empty.revenue, empty.permits_issued) == (0, 0, 0)
    assert v2.unregistered and v3.fine.amount == 150
