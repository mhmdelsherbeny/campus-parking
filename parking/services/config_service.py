from __future__ import annotations

from ..models import Administrator, DomainError, PermitType, Tariff, ViolationType, Zone
from ..repositories import Repository
from .auth_service import require_role
from .clock import Clock
from .errors import NotFoundError, ValidationError


class ConfigService:
    """FR-14 / UC-17 Configure Zones & Tariffs."""

    def __init__(self, zones: Repository[Zone], tariffs: Repository[Tariff], clock: Clock):
        self._zones = zones
        self._tariffs = tariffs
        self._clock = clock

    def save_zone(self, admin: Administrator, zone_id: str, name: str, capacity: int, types: list[PermitType],
                  visitor_zone: bool) -> Zone:
        require_role(admin, "ADMIN")
        zone_id = (zone_id or "").strip().upper()
        if not zone_id:
            raise ValidationError("Zone ID is required")
        try:
            zone = self._zones.get(zone_id)
            if zone is None:
                zone = Zone(zone_id, name or zone_id, capacity, types, visitor_zone)
                admin.configure_zone(zone, capacity, types, visitor_zone)  # same validation for new zones
                self._zones.add(zone)
            else:
                admin.configure_zone(zone, capacity, types, visitor_zone)
                self._zones.update(zone)
        except DomainError as e:
            raise ValidationError(str(e)) from e
        return zone

    def set_tariff(self, admin: Administrator, vtype: ViolationType, amount: float) -> Tariff:
        """A new tariff applies from now on; fines already issued keep their amount (AT-17)."""
        require_role(admin, "ADMIN")
        try:
            tariff = admin.set_tariff(vtype, amount, self._clock.now())
        except DomainError as e:
            raise ValidationError(str(e)) from e
        return self._tariffs.add(tariff)

    def current_tariffs(self) -> dict[ViolationType, Tariff]:
        now = self._clock.now()
        result = {}
        for t in sorted(self._tariffs.all(), key=lambda t: t.effective_from):
            if t.is_active(now):
                result[t.violation_type] = t
        return result

    def get_zone(self, zone_id: str) -> Zone:
        zone = self._zones.get(zone_id)
        if zone is None:
            raise NotFoundError("Zone not found")
        return zone
