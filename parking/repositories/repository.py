"""Data access layer.

Services depend on the abstract Repository (Dependency Inversion), so the
same business logic runs on JSON files in the app and in memory in the tests.
"""
from __future__ import annotations

import json
import os
import threading
from abc import ABC, abstractmethod
from typing import Callable, Generic, Iterable, TypeVar

T = TypeVar("T")


class Repository(ABC, Generic[T]):
    @abstractmethod
    def get(self, id: str) -> T | None: ...

    @abstractmethod
    def all(self) -> list[T]: ...

    @abstractmethod
    def add(self, entity: T) -> T: ...

    @abstractmethod
    def update(self, entity: T) -> T: ...

    @abstractmethod
    def delete(self, id: str) -> None: ...

    def find(self, predicate: Callable[[T], bool]) -> list[T]:
        return [e for e in self.all() if predicate(e)]

    def first(self, predicate: Callable[[T], bool]) -> T | None:
        return next(iter(self.find(predicate)), None)


class InMemoryRepository(Repository[T]):
    def __init__(self, items: Iterable[T] = ()):
        self._items: dict[str, T] = {e.id: e for e in items}

    def get(self, id: str) -> T | None:
        return self._items.get(id)

    def all(self) -> list[T]:
        return list(self._items.values())

    def add(self, entity: T) -> T:
        if entity.id in self._items:
            raise KeyError(f"Duplicate id {entity.id}")
        self._items[entity.id] = entity
        self._changed()
        return entity

    def update(self, entity: T) -> T:
        if entity.id not in self._items:
            raise KeyError(f"Unknown id {entity.id}")
        self._items[entity.id] = entity
        self._changed()
        return entity

    def delete(self, id: str) -> None:
        self._items.pop(id, None)
        self._changed()

    def _changed(self) -> None:
        """Hook for subclasses that persist the data."""


class JsonRepository(InMemoryRepository[T]):
    """Keeps entities in memory and rewrites one JSON file after every change (atomic write)."""

    _lock = threading.Lock()

    def __init__(self, path: str, factory: Callable[[dict], T]):
        self._path = path
        items: list[T] = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                items = [factory(d) for d in json.load(f)]
        super().__init__(items)

    def _changed(self) -> None:
        with self._lock:
            os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump([e.to_dict() for e in self._items.values()], f, indent=2, ensure_ascii=False)
            os.replace(tmp, self._path)
