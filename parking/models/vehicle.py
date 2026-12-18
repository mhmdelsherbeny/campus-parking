from __future__ import annotations

import re

from .entity import DomainError

PLATE_PATTERN = re.compile(r"^[A-Z0-9]{2,5}-?[A-Z0-9]{1,5}$")


def normalize_plate(plate: str) -> str:
    """'abc 123' / 'ABC123' / 'abc-123' -> 'ABC-123' style is kept as typed, upper-cased, spaces removed."""
    return re.sub(r"\s+", "", plate or "").upper()


def same_plate(a: str, b: str) -> bool:
    return normalize_plate(a).replace("-", "") == normalize_plate(b).replace("-", "")


class Vehicle:
    """A vehicle registered by a member (BR-01: at most 2 per member)."""

    def __init__(self, plate: str, make: str, model: str, color: str):
        plate = normalize_plate(plate)
        if not PLATE_PATTERN.match(plate):
            raise DomainError("Invalid plate number")
        self._plate = plate
        self._make, self._model, self._color = make.strip(), model.strip(), color.strip()

    def get_plate(self) -> str:
        return self._plate

    plate = property(get_plate)

    @property
    def make(self) -> str:
        return self._make

    @property
    def model(self) -> str:
        return self._model

    @property
    def color(self) -> str:
        return self._color

    def update_details(self, make: str, model: str, color: str) -> None:
        self._make, self._model, self._color = make.strip(), model.strip(), color.strip()

    def to_dict(self) -> dict:
        return {"plate": self._plate, "make": self._make, "model": self._model, "color": self._color}

    @classmethod
    def from_dict(cls, d: dict) -> "Vehicle":
        return cls(d["plate"], d["make"], d["model"], d["color"])
