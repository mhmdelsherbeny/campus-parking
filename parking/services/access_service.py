from __future__ import annotations

from ..models import (AccessCredential, AccessDecision, DecisionType, Direction, DomainError, Gate, OverrideLog,
                      ParkingSession, Permit, SecurityOfficer, UniversityMember, User, VisitorPass,
                      Zone, normalize_plate, same_plate)
from ..repositories import Repository
from .auth_service import require_role
from .clock import Clock
from .errors import NotFoundError, PermissionDenied, ValidationError
from .notification_service import NotificationService

IDENTIFIER_TYPES = ("PLATE", "RFID", "QR")


class AccessService:
    """The AccessController logic of SD-03 / AD-02.

    FR-08 gate decisions (BR-01, BR-05, BR-06, BR-07), FR-07 zone occupancy (UC-10) and FR-09 manual override.
    """

    def __init__(self, users: Repository[User], credentials: Repository[AccessCredential], zones: Repository[Zone],
                 gates: Repository[Gate], sessions: Repository[ParkingSession],
                 decisions: Repository[AccessDecision], overrides: Repository[OverrideLog],
                 notifications: NotificationService, clock: Clock):
        self._users = users
        self._credentials = credentials
        self._zones = zones
        self._gates = gates
        self._sessions = sessions
        self._decisions = decisions
        self._overrides = overrides
        self._notifications = notifications
        self._clock = clock

    # ---- gate API authentication (UC-09 precondition) ------------------------------
    def authenticate_gate(self, gate_id: str, api_key: str) -> Gate:
        gate = self._gates.get(gate_id or "")
        if gate is None or gate.api_key != api_key:
            raise PermissionDenied("Unknown gate or wrong API key")
        return gate

    def any_device_key_valid(self, api_key: str) -> bool:
        return any(g.api_key == api_key for g in self._gates.all())

    # ---- UC-09 Request Gate Access ---------------------------------------------------
    def request_access(self, gate_id: str, identifier: str, direction: Direction,
                       identifier_type: str = "PLATE") -> AccessDecision:
        gate = self._gates.get(gate_id)
        if gate is None:
            raise NotFoundError("Unknown gate")
        identifier_type = (identifier_type or "PLATE").upper()
        if identifier_type not in IDENTIFIER_TYPES:
            raise ValidationError("Identifier type must be PLATE, RFID or QR")
        now = self._clock.now()
        if not identifier or not identifier.strip():
            return self._log(gate, DecisionType.DENY, "plate could not be read", "", direction, alert=False)

        credential, plate = self.find_credential(identifier, identifier_type, now)
        if direction == Direction.EXIT:
            return self._exit(gate, plate, credential)
        return self._entry(gate, plate, credential, now)

    def find_credential(self, identifier: str, identifier_type: str, now) -> tuple[AccessCredential | None, str]:
        """UC-23 Validate Credential, step 1: find the credential for a plate, an RFID tag or a QR code.
        In the prototype an RFID tag carries the registered plate of the vehicle."""
        if identifier_type == "QR":
            visitor_pass = self._credentials.first(lambda c: isinstance(c, VisitorPass) and c.qr_code == identifier)
            return visitor_pass, visitor_pass.plate if visitor_pass else identifier
        plate = normalize_plate(identifier)
        candidates = [c for c in self._credentials.all() if c.covers(plate)]
        if not candidates:
            return None, plate
        valid = [c for c in candidates if c.is_valid(now)]
        inside = [c for c in candidates if self._open_session_for(plate, c)]
        best = (inside or valid or sorted(candidates, key=lambda c: c.issued_at, reverse=True))[0]
        return best, plate

    def _entry(self, gate: Gate, plate: str, credential: AccessCredential | None, now) -> AccessDecision:
        if credential is None:
            return self._log(gate, DecisionType.DENY, "no valid permit", plate, Direction.ENTRY, alert=True)
        if self._open_session_for(plate):
            return self._log(gate, DecisionType.DENY, "vehicle already inside", plate, Direction.ENTRY,
                             credential, alert=True)
        if not credential.is_valid(now):
            return self._log(gate, DecisionType.DENY, credential.denial_reason(now) or "no valid permit", plate,
                             Direction.ENTRY, credential, alert=True)
        if isinstance(credential, Permit) and self._sessions.first(
                lambda s: s.is_open and s.credential_id == credential.id):
            return self._log(gate, DecisionType.DENY, "other registered vehicle is inside", plate, Direction.ENTRY,
                             credential, alert=True)

        allowed = sorted((z for z in self._zones.all() if credential.allows_zone(z)), key=lambda z: z.zone_id)
        if not allowed:
            return self._log(gate, DecisionType.DENY, "no zone allows this permit", plate, Direction.ENTRY,
                             credential, alert=True)
        zone = next((z for z in allowed if z.has_space()), None)
        if zone is None:  # BR-06: refused, no security alert
            return self._log(gate, DecisionType.DENY, "no space", plate, Direction.ENTRY, credential, alert=False)

        reason = f"use zone {zone.zone_id}" if zone is allowed[0] else \
            f"zone {allowed[0].zone_id} full, use alternative zone {zone.zone_id}"
        self._sessions.add(ParkingSession(plate, credential.id, zone.zone_id, gate.gate_id, now))
        zone.vehicle_entered()
        self._zones.update(zone)
        if isinstance(credential, VisitorPass):
            credential.mark_inside()
            self._credentials.update(credential)
        gate.open_barrier()
        self._gates.update(gate)
        return self._log(gate, DecisionType.OPEN, reason, plate, Direction.ENTRY, credential, zone.zone_id)

    def _exit(self, gate: Gate, plate: str, credential: AccessCredential | None) -> AccessDecision:
        """BR-07: exit is never blocked."""
        session = self._open_session_for(plate)
        zone_id = None
        if session:
            session.close(self._clock.now())
            self._sessions.update(session)
            zone = self._zones.get(session.zone_id)
            if zone:
                zone.vehicle_exited()
                self._zones.update(zone)
                zone_id = zone.zone_id
            credential = self._credentials.get(session.credential_id)
            if isinstance(credential, VisitorPass) and credential.status.value == "INSIDE":
                credential.mark_used()
                self._credentials.update(credential)
        gate.open_barrier()
        self._gates.update(gate)
        reason = "exit" if session else "exit (no open session found)"
        return self._log(gate, DecisionType.OPEN, reason, plate, Direction.EXIT, credential, zone_id)

    def _open_session_for(self, plate: str, credential: AccessCredential | None = None) -> ParkingSession | None:
        return self._sessions.first(lambda s: s.is_open and same_plate(s.plate, plate)
                                    and (credential is None or s.credential_id == credential.id))

    def _log(self, gate: Gate, result: DecisionType, reason: str, plate: str, direction: Direction,
             credential: AccessCredential | None = None, zone_id: str | None = None,
             alert: bool = False) -> AccessDecision:
        decision = AccessDecision(result, reason, self._clock.now(), gate.gate_id, plate, direction, zone_id,
                                  credential.id if credential else None, alert)
        self._decisions.add(decision)
        if alert:  # UC-24 Alert Security Staff
            self._notifications.alert_security(f"Gate {gate.gate_id}: entry denied for {plate or 'unreadable plate'}"
                                               f" ({reason}).")
        return decision

    # ---- UC-10 Update Zone Occupancy (zone counters) --------------------------------
    def counter_event(self, zone_id: str, direction: Direction) -> Zone:
        zone = self.get_zone(zone_id)
        zone.vehicle_entered() if direction == Direction.ENTRY else zone.vehicle_exited()
        self._zones.update(zone)
        return zone

    def zones(self) -> list[Zone]:
        return sorted(self._zones.all(), key=lambda z: z.zone_id)

    def get_zone(self, zone_id: str) -> Zone:
        zone = self._zones.get((zone_id or "").upper())
        if zone is None:
            raise NotFoundError("Zone not found")
        return zone

    # ---- UC-11 Override Barrier ----------------------------------------------------------
    def override(self, officer: SecurityOfficer, gate_id: str, reason: str) -> OverrideLog:
        require_role(officer, "OFFICER")
        gate = self._gates.get(gate_id)
        if gate is None:
            raise NotFoundError("Unknown gate")
        try:
            log = officer.override_barrier(gate, reason, self._clock.now())
        except DomainError as e:
            raise ValidationError(str(e)) from e
        self._gates.update(gate)
        return self._overrides.add(log)

    # ---- queries for the screens ---------------------------------------------------------
    def gates(self) -> list[Gate]:
        return sorted(self._gates.all(), key=lambda g: g.gate_id)

    def recent_decisions(self, limit: int = 15) -> list[AccessDecision]:
        indexed = list(enumerate(self._decisions.all()))     # same-second decisions keep their order
        return [d for _, d in sorted(indexed, key=lambda p: (p[1].decided_at, p[0]), reverse=True)][:limit]

    def open_sessions(self) -> list[ParkingSession]:
        return sorted((s for s in self._sessions.all() if s.is_open), key=lambda s: s.entry_time)

    def overrides(self) -> list[OverrideLog]:
        return sorted(self._overrides.all(), key=lambda o: o.time, reverse=True)

    def vehicle_inside(self, member: UniversityMember) -> ParkingSession | None:
        return next((s for s in self.open_sessions() if member.find_vehicle(s.plate)), None)

    def credential(self, credential_id: str) -> AccessCredential | None:
        return self._credentials.get(credential_id)

