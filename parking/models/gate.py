"""Gate, AccessDecision, ParkingSession and OverrideLog."""
from __future__ import annotations

from datetime import datetime, timedelta

from .entity import Entity, iso, new_id, to_dt
from .enums import DecisionType, Direction


class Gate(Entity):
    """Main campus gate; receives identifiers from the gate controller (FR-08)."""

    def __init__(self, gate_id: str, location: str, api_key: str, online: bool = True, barrier_openings: int = 0):
        self._gate_id = gate_id
        self.location = location
        self.api_key = api_key
        self.online = online
        self.barrier_openings = barrier_openings

    @property
    def id(self) -> str:
        return self._gate_id

    gate_id = id

    def open_barrier(self) -> None:
        """In the real system this sends the open command to the gate controller."""
        self.barrier_openings += 1

    def to_dict(self) -> dict:
        return {"gate_id": self._gate_id, "location": self.location, "api_key": self.api_key,
                "online": self.online, "barrier_openings": self.barrier_openings}

    @classmethod
    def from_dict(cls, d: dict) -> "Gate":
        return cls(d["gate_id"], d["location"], d["api_key"], d["online"], d["barrier_openings"])


class AccessDecision(Entity):
    """The Open/Deny answer for one gate request, with its reason (BR-06, BR-07). Every decision is logged."""

    def __init__(self, result: DecisionType, reason: str, decided_at: datetime, gate_id: str, plate: str,
                 direction: Direction, zone_id: str | None = None, credential_id: str | None = None,
                 alert_raised: bool = False, decision_id: str | None = None):
        self._decision_id = decision_id or new_id("AD")
        self.result = result
        self.reason = reason
        self.decided_at = decided_at
        self.gate_id = gate_id
        self.plate = plate
        self.direction = direction
        self.zone_id = zone_id
        self.credential_id = credential_id
        self.alert_raised = alert_raised

    @property
    def id(self) -> str:
        return self._decision_id

    def is_open(self) -> bool:
        return self.result == DecisionType.OPEN

    def get_reason(self) -> str:
        return self.reason

    def to_dict(self) -> dict:
        return {"decision_id": self.id, "result": self.result.value, "reason": self.reason,
                "decided_at": iso(self.decided_at), "gate_id": self.gate_id, "plate": self.plate,
                "direction": self.direction.value, "zone_id": self.zone_id, "credential_id": self.credential_id,
                "alert_raised": self.alert_raised}

    @classmethod
    def from_dict(cls, d: dict) -> "AccessDecision":
        return cls(DecisionType(d["result"]), d["reason"], to_dt(d["decided_at"]), d["gate_id"], d["plate"],
                   Direction(d["direction"]), d["zone_id"], d["credential_id"], d["alert_raised"], d["decision_id"])


class ParkingSession(Entity):
    """One stay on campus from gate entry to exit; used for overstay detection (BR-12) and BR-01."""

    def __init__(self, plate: str, credential_id: str, zone_id: str, gate_id: str, entry_time: datetime,
                 exit_time: datetime | None = None, overstay_recorded: bool = False, session_id: str | None = None):
        self._session_id = session_id or new_id("PS")
        self.plate = plate
        self.credential_id = credential_id
        self.zone_id = zone_id
        self.gate_id = gate_id
        self.entry_time = entry_time
        self.exit_time = exit_time
        self.overstay_recorded = overstay_recorded

    @property
    def id(self) -> str:
        return self._session_id

    @property
    def is_open(self) -> bool:
        return self.exit_time is None

    def close(self, exit_time: datetime) -> None:
        self.exit_time = exit_time

    def get_duration_minutes(self, now: datetime | None = None) -> int:
        end = self.exit_time or now or datetime.now()
        return int((end - self.entry_time).total_seconds() // 60)

    def is_overstay(self, now: datetime, max_stay: timedelta, grace: timedelta) -> bool:
        return self.is_open and now > self.entry_time + max_stay + grace

    def to_dict(self) -> dict:
        return {"session_id": self.id, "plate": self.plate, "credential_id": self.credential_id,
                "zone_id": self.zone_id, "gate_id": self.gate_id, "entry_time": iso(self.entry_time),
                "exit_time": iso(self.exit_time), "overstay_recorded": self.overstay_recorded}

    @classmethod
    def from_dict(cls, d: dict) -> "ParkingSession":
        return cls(d["plate"], d["credential_id"], d["zone_id"], d["gate_id"], to_dt(d["entry_time"]),
                   to_dt(d["exit_time"]), d["overstay_recorded"], d["session_id"])


class OverrideLog(Entity):
    """Record of a manual barrier opening (FR-09, BR-11)."""

    def __init__(self, officer_id: str, gate_id: str, time: datetime, reason: str, log_id: str | None = None):
        self._log_id = log_id or new_id("OV")
        self.officer_id = officer_id
        self.gate_id = gate_id
        self.time = time
        self.reason = reason

    @property
    def id(self) -> str:
        return self._log_id

    def get_summary(self) -> str:
        return f"{self.time:%Y-%m-%d %H:%M} gate {self.gate_id} opened by {self.officer_id}: {self.reason}"

    def to_dict(self) -> dict:
        return {"log_id": self.id, "officer_id": self.officer_id, "gate_id": self.gate_id,
                "time": iso(self.time), "reason": self.reason}

    @classmethod
    def from_dict(cls, d: dict) -> "OverrideLog":
        return cls(d["officer_id"], d["gate_id"], to_dt(d["time"]), d["reason"], d["log_id"])
