from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime, timedelta


class Clock(ABC):
    """Every service asks the clock for the time, so tests and the demo can move time (Section 10.1)."""

    @abstractmethod
    def now(self) -> datetime: ...

    def today(self):
        return self.now().date()


class SystemClock(Clock):
    """Real time plus an optional offset that the admin can change from the simulator page."""

    def __init__(self):
        self._offset = timedelta(0)

    def now(self) -> datetime:
        return (datetime.now() + self._offset).replace(microsecond=0)

    def set(self, target: datetime) -> None:
        self._offset = target - datetime.now()

    def reset(self) -> None:
        self._offset = timedelta(0)

    @property
    def simulated(self) -> bool:
        return abs(self._offset) > timedelta(seconds=5)


class FixedClock(Clock):
    """A clock that only moves when told to (used by the automated tests)."""

    def __init__(self, start: datetime):
        self._now = start

    def now(self) -> datetime:
        return self._now

    def set(self, target: datetime) -> None:
        self._now = target

    def advance(self, **kwargs) -> None:
        self._now += timedelta(**kwargs)
