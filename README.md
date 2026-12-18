# Smart Campus Parking & Permit Management System — Phase 3

Software Engineering Course Project, Fall 2026, Team 12.

This is the working prototype of the system specified in Phase 1 (FR-01 to FR-15, NFR-01 to NFR-04, BR-01 to BR-12) and modelled in Phase 2 (use cases UC-01 to UC-28, Class Diagram, SD-01 to SD-05, AD-01 to AD-05, ST-01 to ST-03, acceptance tests AT-01 to AT-22). Phase 1 and Phase 2 are not changed. This document only adds the refined design.

* **Web application** (Phase 1, Constraint 5.2). Python + Flask, object-oriented MVC.
* **REST API** for the gate controllers and zone counters (FR-08, UC-09, UC-10).
* **JSON files** for persistence, one file per collection in `data/`.
* **Automated tests:** all 22 acceptance tests of Section 10 are automated (30 tests in total).

## 1. How to run

Requirements: Python 3.10 or newer.

```bash
pip install -r requirements.txt
python run.py                 # then open http://127.0.0.1:5000
python -m pytest -v           # automated tests
```

The first run creates the seeded test data of Phase 2, Section 10.1:

| Role | Email | Password | Data |
|---|---|---|---|
| Student S1001 | s1001@univ.edu | pass1001 | owns ABC-123 and ABC-456, active Student permit |
| Student S1002 | s1002@univ.edu | pass1002 | no vehicle, no permit (use it to apply) |
| Faculty/Staff F2001 | f2001@univ.edu | pass2001 | owns FAC-777, active Staff permit |
| VIP V5001 | v5001@univ.edu | pass5001 | owns VIP-001, active VIP permit |
| Security Staff O3001 | o3001@univ.edu | pass3001 | |
| Administrator A4001 | a4001@univ.edu | pass4001 | |

* **Zones:** Z-A (Student, 50), Z-C (Student, 30), Z-B (Staff and VIP, 40), Z-P (VIP reserved, 10) and Z-V (Visitor, 20).
* **Tariff (BR-08):** overstay 100 EGP, wrong zone 150 EGP, no valid permit 200 EGP.
* **Gates:** G1 (API key `G1-DEMO-KEY`) and G2 (API key `G2-DEMO-KEY`).
* **Test cards:** `4111 1111 1111 1111` is approved; any card ending in `0002` is declined.

To reset, stop the app and delete the `data` folder.

### Simulator page (administrator)

The ANPR camera, RFID reader, QR scanner, zone counters, Scheduler and real time are out of scope (Phase 1, Section 2). The **Simulator** page in the admin menu stands in for them. It calls the same services as the REST API, and it can:

* send gate entry/exit requests
* send zone counter events
* run the Scheduler now
* set the system clock, for example to test expiry or overstays
* make the payment gateway decline or the University Database unreachable

### REST API

```
POST /api/gate/access            header X-Gate-Key: G1-DEMO-KEY
     {"gate_id": "G1", "identifier": "ABC-123", "identifier_type": "PLATE|RFID|QR", "direction": "ENTRY|EXIT"}
  -> {"decision": "OPEN", "reason": "use zone Z-A", "zone": "Z-A", "decision_id": "...", "elapsed_ms": 1.2}

POST /api/zones/<zone_id>/events header X-Device-Key: G1-DEMO-KEY   {"direction": "ENTRY|EXIT"}
GET  /api/zones                  occupancy per zone (used by the live "Free spaces" page)
```

## 2. Refined design

### 2.1 Architecture

```
 Browser / gate controller / zone counter
        |  HTTP (HTML pages, JSON API)
 VIEW        views/templates/*.html (Jinja), views/static/style.css
 CONTROLLER  AuthController, MemberController (PermitView/PermitController of SD-01),
             VisitorController, AccessController (gate REST API, SD-03),
             EnforcementController (SD-04), PaymentController (SD-05),
             AdminController (AdminView of SD-02), SimulatorController
 SERVICE     AuthService, VehicleService, PermitService, VisitorService, AccessService,
             EnforcementService, FineService, SchedulerService, ConfigService,
             ReportService, NotificationService            <- business rules BR-01..BR-12
 MODEL       the 23 classes of the Phase 2 Class Diagram + enumerations
 DATA        Repository (abstract) <- InMemoryRepository <- JsonRepository
 EXTERNAL    UniversityDatabase, PaymentGateway, MessageSender (interfaces + simulated versions), Clock
```

`parking/app_context.py` is the composition root. It is the only place that chooses concrete classes (JSON or in-memory storage, simulated gateway, system or fixed clock) and passes them to the services.

### 2.2 How the Phase 2 classes are implemented

Every class of the Class Diagram (Section 11.3) exists in `parking/models/` with the same name and responsibility. Operations use Python naming: `isValid()` is `is_valid()`, `getFreeSpaces()` is `get_free_spaces()`, and so on.

| Phase 2 class | File | Notes |
|---|---|---|
| User, UniversityMember, Student, FacultyStaff, VIPHolder, SecurityOfficer, Administrator | `models/users.py` | `get_role()` and `get_permit_type()` overridden per subclass |
| Vehicle | `models/vehicle.py` | aggregated by UniversityMember (max 2, BR-01) |
| PermitApplication | `models/application.py` | `approve()` creates the Permit (UC-21) |
| AccessCredential, Permit, VisitorPass | `models/credentials.py` | ST-01 and ST-03 transitions |
| Zone | `models/zone.py` | |
| Gate, AccessDecision, ParkingSession, OverrideLog | `models/gate.py` | |
| Violation, Fine, Dispute, Payment, Tariff | `models/enforcement.py` | ST-02 transitions; Fine and Dispute composed inside Violation |
| Notification | `models/notification.py` | |
| 8 enumerations | `models/enums.py` | same values as Section 11.5 |

### 2.3 Refinements made in Phase 3

These additions were needed to implement the Phase 2 model. None of them changes a requirement.

1. **Service layer.** Workflows that involve several objects moved into services: approval, gate decisions, fines and the scheduler jobs. Each class keeps one responsibility (SRP). Example: `Administrator.generateReport()` became `ReportService.generate()`.
2. **`Zone.visitor_zone`.** PermitType has no visitor value, so a flag marks the zones that a VisitorPass allows.
3. **Associations stored as ids.** Examples: `Permit.member_id` and `Permit.plates` (covers 1..2 vehicles), `ParkingSession.credential_id` / `zone_id` / `gate_id`, and `Violation.owner_user_id` / `owner_contact`.
4. **Composition saved inside the owner.** Fine and Dispute are saved inside their Violation record, so they cannot exist alone.
5. **One payment can settle several fines.** `Payment.fine_ids` matches UC-14 step 3 and the 1..* : 0..1 multiplicity.
6. **Extra attributes:**
   * `Gate.api_key`, used for device authentication (UC-09 precondition)
   * `AccessDecision` stores the gate, plate and direction, because every decision is logged
   * `ParkingSession.overstay_recorded`, so an overstay is fined only once (AT-16)
   * `Permit.reminder_sent`, so only one reminder is sent (AT-06)
   * `PermitApplication.renewal_of` and `verification_needed` (UC-03 5b)
7. **Repository, Clock and external-system interfaces added**, for testability and Dependency Inversion.
8. **RFID tag.** In the prototype, an RFID tag carries the vehicle's registered plate.

### 2.4 SOLID principles

| Principle | Where |
|---|---|
| **S** — Single Responsibility | Models hold data and legal state changes only. Each service owns one area (permits, gate access, enforcement, fines, scheduling, reports). Controllers only translate HTTP to service calls. Templates only display. Repositories only store. |
| **O** — Open/Closed | New role = new `User` subclass + an entry in `ROLE_CLASSES`. New screen area = new controller in `CONTROLLERS`. New credential type = new `AccessCredential` subclass, with no change to the gate logic. Fine amounts are `Tariff` data and rule values are in `BusinessRules`, so policy changes need no code changes. |
| **L** — Liskov Substitution | The gate calls `is_valid()`, `allows_zone()` and `covers()` on any `AccessCredential`, whether it is a Permit or a VisitorPass. Any `UniversityMember` subclass works in every member service. `JsonRepository` replaces `InMemoryRepository`, and `FixedClock` replaces `SystemClock`, without changes. |
| **I** — Interface Segregation | Small interfaces: `UniversityDatabase.verify_status`, `PaymentGateway.charge`, `MessageSender.deliver`, `Clock.now`, and `Repository` (CRUD). |
| **D** — Dependency Inversion | Services receive repositories, gateways, the notifier and the clock through their constructors, and depend only on abstractions. `app_context.py` picks the concrete classes. The tests use in-memory storage and a fixed clock. |

### 2.5 Object-oriented principles

| Principle | Example |
|---|---|
| Encapsulation | Status fields are private (`_status`) and change only through operations that enforce ST-01..03 (e.g. `Permit.suspend()`, `Fine.put_on_hold()`); an illegal change raises `DomainError`. |
| Inheritance | `User` → `UniversityMember` → Student / FacultyStaff / VIPHolder; `User` → SecurityOfficer / Administrator; `AccessCredential` → Permit / VisitorPass; `BaseController` → 8 controllers. |
| Polymorphism | `get_role()`, `get_permit_type()`, `is_valid()`, `allows_zone()`, `covers()`, `denial_reason()`. `User.from_dict()` and `AccessCredential.from_dict()` rebuild the right subclass. |
| Abstraction | `Entity`, `User`, `UniversityMember`, `AccessCredential`, `Repository`, `Clock`, `UniversityDatabase`, `PaymentGateway`, `MessageSender` are abstract. |

### 2.6 Requirement traceability

| Requirement | Implemented in | Automated test |
|---|---|---|
| FR-01 login, roles, visitors without login | `AuthService`, `require_role`, `BaseController.route(roles=)` | AT-01 (service + web) |
| FR-02 vehicles, BR-01 | `UniversityMember.register_vehicle`, `VehicleService` | AT-02, AT-03 |
| FR-03 application, review | `PermitService.apply/review`, `PermitApplication` | AT-04 |
| FR-04 digital permit, revocation | `PermitApplication.approve`, `PermitService.revoke` | AT-05 |
| FR-05 reminder, expiry, renewal, BR-02 | `SchedulerService.run_daily_job`, `PermitService.request_renewal` | AT-06 |
| FR-06 QR visitor pass, BR-05 | `VisitorService`, `VisitorPass` | AT-07 |
| FR-07 zone occupancy | `AccessService.counter_event`, `/api/zones`, live page | AT-08 |
| FR-08 gate decision, BR-01/06/07, NFR-01 | `AccessService.request_access`, `POST /api/gate/access` | AT-09 … AT-13 (+ API test) |
| FR-09 manual override, BR-11 | `SecurityOfficer.override_barrier`, `AccessService.override` | AT-14 |
| FR-10 violations and overstays, BR-12 | `EnforcementService.record/detect_overstays` | AT-15, AT-16 |
| FR-11 fine from active tariff, notification | `Violation.issue_fine`, `EnforcementService` | AT-17 |
| FR-12 disputes, BR-09 | `Fine.open_dispute/resolve_dispute`, `FineService` | AT-18 |
| FR-13 payment, suspension, BR-10 | `Payment.process`, `FineService.pay/suspend_for_overdue_fines` | AT-19, AT-20 |
| FR-14 zones and tariffs | `ConfigService`, `Zone.configure`, `Tariff` | AT-21 |
| FR-15 reports | `ReportService.generate` | AT-22 |
| NFR-03 salted password hashes | `PasswordHasher` (PBKDF2-SHA256) | AT-01 |
| NFR-04 usable from 360 px | responsive CSS | manual MT-23 |

**What the prototype does not include**, because it is deployment work or out of scope in Phase 1:

* TLS 1.3 and AES-256 at rest (NFR-03). These are set up on the production server and database.
* The cached permit list inside each gate controller during outages (NFR-02). This runs on the gate hardware.
* The real Campus SSO. The prototype uses local accounts that stand in for it.

## 3. Project structure

```
run.py                      start the web app
parking/
  app_context.py            composition root + seeded data
  web_app.py                Flask application factory
  models/                   MODEL: Phase 2 classes, enumerations, state transitions
  services/                 business logic, rules, clock, external-system interfaces
  repositories/             persistence (in-memory / JSON)
  controllers/              CONTROLLER: one class per area + REST API
  views/templates, static/  VIEW: Jinja pages and CSS
tests/
  test_acceptance.py        AT-01 .. AT-22 (service level)
  test_web.py               web pages, role restriction, REST API
data/                       JSON files and uploaded documents (created at runtime)
```

## 4. Manual testing

Start from fresh data: delete `data/`, run `python run.py`, and open http://127.0.0.1:5000. "Simulator" means the admin Simulator page. Each case checks the same thing as the acceptance test with the same number.

MT-06, MT-16 and MT-20 move the clock forward, which changes the data. Before each of them, stop the app, delete `data/` and start it again.

| ID | Requirement | Steps | Expected result |
|---|---|---|---|
| MT-01 | FR-01 | Log in as S1001. Open `/admin/config`. Log out and open "Visitor pass". | Student dashboard opens. The config page is refused with "Access denied". The visitor page opens without a login. |
| MT-02 | FR-02 | Log in as S1002. Add vehicle `MAR-202`. | Vehicle listed (1/2). |
| MT-03 | FR-02, BR-01 | As S1002, add `NEW-111`, then try a third vehicle. Then try to add `FAC-777`. | "Rejected: maximum of 2 vehicles". "Rejected: plate already registered". |
| MT-04 | FR-03 | As S1002: Apply for a permit with a PDF. As admin: Review it, press Reject with an empty reason, then reject with "document unreadable". | Application Pending with a reference number. Empty reason refused. Status Rejected, and S1002 sees the reason. |
| MT-05 | FR-04 | As S1002, apply again. As admin, approve it. Then go to Permits → Revoke. Then Simulator gate entry `MAR-202`. | Permit with a unique ID, Active, Student zones Z-A and Z-C. After revoke: Revoked, and the gate says DENY "permit revoked". |
| MT-06 | FR-05 | Simulator clock = 14 days before S1001's permit end, then the day after the end. As S1001, request renewal. | One reminder in S1001's notifications. Permit Expired. Renewal application Pending for the next semester. |
| MT-07 | FR-06 | Logged out: Visitor pass → Mona Ali, 01012345678, VIS-100, today. Repeat with yesterday's date. | QR pass shown and in the Simulator outbox. Past date rejected. |
| MT-08 | FR-07 | Open "Free spaces" in a second tab. In the Simulator, send zone counter +1 to Z-A. | The count in the other tab changes within 2 seconds. |
| MT-09 | FR-08 | Simulator: G1, plate `ABC-123`, entry. | OPEN, use zone Z-A. Shown in the decision log. |
| MT-10 | FR-08 | Simulator entry `XYZ-999`. | DENY "no valid permit". Alert on the Security desk. |
| MT-11 | BR-01 | After MT-09, Simulator entry `ABC-456`. Then exit `ABC-123` and entry `ABC-456` again. | DENY "other registered vehicle is inside", then OPEN. |
| MT-12 | BR-06 | Exit `ABC-123`. Admin: set Z-A capacity to 1, then Simulator zone counter +1 on Z-A (Z-A full). Entry `ABC-123`. Then do the same for Z-C and try again. | OPEN with "zone Z-A full, use alternative zone Z-C". Then DENY "no space" with no security alert. |
| MT-13 | BR-05, BR-07 | Simulator QR entry with the pass code from MT-07, exit, then entry again. | OPEN, OPEN (pass Used), then DENY "visitor pass already used". |
| MT-14 | FR-09 | Security desk → Override with empty reason, then "ambulance". | Empty reason refused. Override logged with officer, gate and reason. |
| MT-15 | FR-10 | Security desk → Record `ABC-123`, zone Z-B, Wrong zone. | Violation ID shown, fine 150 EGP. |
| MT-16 | BR-12 | Simulator: set the clock to today 08:00, entry `FAC-777`. Set the clock to 20:14 → Run now; then 20:16 → Run now. | No overstay at 20:14. One OVERSTAY violation (100 EGP) at 20:16, shown on the admin dashboard. |
| MT-17 | FR-11 | Admin → Zones & tariffs: wrong zone 175. Officer records another wrong-zone fine. | New fine 175 EGP; the old fine is still 150. S1001 notified. |
| MT-18 | FR-12 | As S1001 → Dispute the fine. Try to pay it. As admin → Disputes → Cancel fine. | Fine On hold, cannot be selected for payment. After decision: Cancelled, S1001 notified. |
| MT-19 | FR-13 | As S1001 → Pay fines with card `4000 0000 0000 0002`, then `4111 1111 1111 1111`. | Declined, fine stays Unpaid. Then receipt with a transaction ID, fine Paid. |
| MT-20 | BR-10 | As officer, record `ABC-123` in Z-B. Simulator: clock 15 days later → Run now, then entry `ABC-123`. As S1001, pay the fine. Entry again. | Permit Suspended, gate DENY "permit suspended". After payment: Active, gate OPEN. |
| MT-21 | FR-14 | Admin → add zone Z-D (Staff, 25). Edit Z-A capacity to 60. | Z-D listed, Z-A shows 60; students are never sent to Z-D. |
| MT-22 | FR-15 | Admin → Reports for this month and for an empty month. | Violations, permits issued, fines paid, revenue, daily peak occupancy. The empty month shows zeros. |
| MT-23 | NFR-04 | Open the site at 360 px wide (browser dev tools, phone size). | All pages usable without horizontal scrolling. Applying takes at most 4 steps. |

## 5. Automated testing (bonus)

```bash
python -m pytest -v
```

The run has 30 tests:

* `tests/test_acceptance.py` has one test for each acceptance test AT-01 … AT-22 of Phase 2, Section 10.3, plus AT-04b for the application checks (file type and size, University Database unreachable). Each test name starts with its AT ID.
* `tests/test_web.py` checks login and role restriction through the browser routes, the gate REST API with its API key and the 800 ms limit, a full member flow, the visitor QR page, and that every page opens for its role.

The tests use the seeded data of Section 10.1, in-memory repositories and a `FixedClock`, so time-based rules (expiry on 1 Jun, overstay at 20:16, suspension on 16 Mar) are tested exactly.
