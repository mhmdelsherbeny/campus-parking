"""Base class for every stored object, plus date/time helpers for JSON."""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import date, datetime


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:6].upper()}"


def iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def to_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def to_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class Entity(ABC):
    """Anything with an id that can be saved to and loaded from a dict (Abstraction)."""

    @property
    @abstractmethod
    def id(self) -> str: ...

    @abstractmethod
    def to_dict(self) -> dict: ...

    @classmethod
    @abstractmethod
    def from_dict(cls, data: dict) -> "Entity": ...


class DomainError(ValueError):
    """Raised by a model when an operation would break a business rule or an illegal state change."""
