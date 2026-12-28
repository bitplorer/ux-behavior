"""Plane-aware storage backends.

Default offline: MemoryPlanes.
After Behavior.attach, wire may install Channel session/client defaults
unless the Host already called ``app.state.use(...)`` (Host wins).
Fail-closed: if Channel state is missing or not per visitor, attach raises.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Protocol

MISSING = object()


class SubjectBags:
    """One dict per visitor subject, least recently used dropped past ``cap``.

    shortcut: process-local and bounded, so an evicted visitor starts over
    from the seed; upgrade to a per-subject store for multi-worker or long
    sessions.
    """

    def __init__(self, cap: int = 4096) -> None:
        self.cap = cap
        self._bags: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()  # sync handlers run in worker threads

    def __len__(self) -> int:
        return len(self._bags)

    def bag(self, subject: str) -> dict[str, Any]:
        with self._lock:
            bag = self._bags.get(subject)
            if bag is None:
                bag = self._bags[subject] = {}
                if len(self._bags) > self.cap:
                    self._bags.popitem(last=False)
            else:
                self._bags.move_to_end(subject)
            return bag


class SharedValues:
    """``RefState(shared=True)`` in the Channel's state store, for every visitor and worker.

    One record per component, without an end: a page reads it once for all its fields.
    """

    def __init__(self, store: Any) -> None:
        self._store = store

    def read(self, component_id: str) -> dict[str, Any]:
        return self._store.get(f"shared/{component_id}") or {}

    def write(self, component_id: str, name: str, value: Any) -> dict[str, Any]:
        return self._store.merge(f"shared/{component_id}", {name: value})


class PlaneBackend(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...
    def set(self, key: str, value: Any) -> None: ...


@dataclass
class DictBackend:
    data: dict[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def has(self, key: str) -> bool:
        return key in self.data


@dataclass
class MemoryPlanes:
    session: DictBackend = field(default_factory=DictBackend)
    client: DictBackend = field(default_factory=DictBackend)
    store: DictBackend = field(default_factory=DictBackend)

    def backend(self, plane: str) -> PlaneBackend | None:
        if plane == "session":
            return self.session
        if plane == "client":
            return self.client
        if plane == "store":
            return self.store
        return None


def field_key(component_id: str, name: str) -> str:
    ident = (component_id or "").strip() or "component"
    return f"{ident}.{name}"


def client_path(name: str, key: str | None) -> str:
    return (key or name or "").strip() or name
