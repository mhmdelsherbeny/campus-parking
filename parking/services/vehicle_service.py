from __future__ import annotations

from ..models import AccessCredential, DomainError, Permit, PermitStatus, UniversityMember, User, Vehicle
from ..repositories import Repository
from .errors import NotFoundError, ValidationError


class VehicleService:
    """FR-02 / UC-02 Manage Vehicles. A plate belongs to one account only; at most 2 per member (BR-01)."""

    def __init__(self, users: Repository[User], credentials: Repository[AccessCredential]):
        self._users = users
        self._credentials = credentials

    def add(self, member: UniversityMember, plate: str, make: str, model: str, color: str) -> Vehicle:
        owner = self.owner_of(plate)
        if owner is not None:
            raise ValidationError("Rejected: plate already registered")
        try:
            vehicle = member.register_vehicle(plate, make, model, color)
        except DomainError as e:
            raise ValidationError(str(e)) from e
        self._save(member)
        return vehicle

    def edit(self, member: UniversityMember, plate: str, make: str, model: str, color: str) -> Vehicle:
        vehicle = member.find_vehicle(plate)
        if vehicle is None:
            raise NotFoundError("Vehicle not found")
        vehicle.update_details(make, model, color)
        self._save(member)
        return vehicle

    def remove(self, member: UniversityMember, plate: str) -> None:
        if not member.remove_vehicle(plate):
            raise NotFoundError("Vehicle not found")
        self._save(member)

    def owner_of(self, plate: str) -> UniversityMember | None:
        return self._users.first(lambda u: isinstance(u, UniversityMember) and u.find_vehicle(plate) is not None)

    def _save(self, member: UniversityMember) -> None:
        self._users.update(member)
        # The member's permit covers all of the member's registered vehicles (BR-01).
        plates = [v.plate for v in member.get_vehicles()]
        for permit in self._credentials.find(lambda c: isinstance(c, Permit) and c.member_id == member.id
                                             and c.status != PermitStatus.REVOKED):
            permit.set_plates(plates)
            self._credentials.update(permit)

