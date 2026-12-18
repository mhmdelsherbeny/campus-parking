from __future__ import annotations

from .entity import DomainError, Entity
from .enums import PermitType


class Zone(Entity):
    """Parking area with a capacity and allowed permit types (FR-07, FR-14).

    Refinement in Phase 3: `visitor_zone` marks the zones a VisitorPass allows,
    because PermitType has no visitor value.
    """

    def __init__(self, zone_id: str, name: str, capacity: int, allowed_types: list[PermitType],
                 visitor_zone: bool = False, occupied: int = 0):
        if capacity <= 0:
            raise DomainError("Capacity must be positive")
        self._zone_id = zone_id.strip().upper()
        self._name = name.strip()
        self._capacity = capacity
        self._occupied = occupied
        self._allowed_types = list(allowed_types)
        self._visitor_zone = visitor_zone

    @property
    def id(self) -> str:
        return self._zone_id

    zone_id = id

    @property
    def name(self) -> str:
        return self._name

    @property
    def capacity(self) -> int:
        return self._capacity

    @property
    def occupied(self) -> int:
        return self._occupied

    @property
    def allowed_types(self) -> list[PermitType]:
        return list(self._allowed_types)

    @property
    def visitor_zone(self) -> bool:
        return self._visitor_zone

    def has_space(self) -> bool:
        return self._occupied < self._capacity

    def get_free_spaces(self) -> int:
        return max(self._capacity - self._occupied, 0)

    def vehicle_entered(self) -> None:
        self._occupied += 1  # a counter may report more cars than spaces; the display then shows Full

    def vehicle_exited(self) -> None:
        self._occupied = max(self._occupied - 1, 0)

    def allows(self, permit_type: PermitType) -> bool:
        return permit_type in self._allowed_types

    def configure(self, capacity: int, types: list[PermitType], visitor_zone: bool) -> None:
        if capacity <= 0:
            raise DomainError("Capacity must be positive")
        if not types and not visitor_zone:
            raise DomainError("Choose at least one permit type or mark it as a visitor zone")
        self._capacity, self._allowed_types, self._visitor_zone = capacity, list(types), visitor_zone

    def to_dict(self) -> dict:
        return {"zone_id": self._zone_id, "name": self._name, "capacity": self._capacity,
                "occupied": self._occupied, "allowed_types": [t.value for t in self._allowed_types],
                "visitor_zone": self._visitor_zone}

    @classmethod
    def from_dict(cls, d: dict) -> "Zone":
        return cls(d["zone_id"], d["name"], d["capacity"], [PermitType(t) for t in d["allowed_types"]],
                   d["visitor_zone"], d["occupied"])
