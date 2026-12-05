"""Component field state — MorphState | RefState.

* ``MorphState`` ≈ useState — may auto-morph on change + return None
* ``RefState``   ≈ useRef   — never auto-morph; an in-process attribute,
  per visitor while a visitor (verified Cap subject) is known, else app-wide
  (``shared=True``: always app-wide)

Storage plane on MorphState: backend="session"|"client"|"store"|PlaneBackend
Host wires plane implementations via ``app.state.use(...)``.

Sugar: UiState, PrefState, KeepState (fixed backend names).
"""

from __future__ import annotations

import builtins
from typing import Any, Callable

from ux_behavior.planes import MISSING, client_path, field_key

_PLANE_NAMES = frozenset({"session", "client", "store"})


class Field:
    plane: str = "session"
    type_guard: Any = None
    validate: Callable[[Any], Any] | None = None
    custom_backend: Any = None

    def __init__(
        self,
        default: Any = None,
        *,
        plane: str = "session",
        key: str | None = None,
        type: Any = None,
        validate: Callable[[Any], Any] | None = None,
        backend: Any = None,
        shared: bool = False,
    ) -> None:
        self.default = default
        self.shared = shared
        self.key = key
        self.name = ""
        self.plane = plane
        self.type_guard = type
        self.validate = validate
        self.custom_backend = None
        if type is not None and not isinstance(type, builtins.type):
            raise TypeError(
                "type= must be a class (e.g. int); use validate= for callables"
            )
        if isinstance(backend, str):
            if backend not in _PLANE_NAMES:
                raise ValueError(
                    f"backend must be session|client|store or a PlaneBackend, got {backend!r}"
                )
            self.plane = backend
        elif backend is not None:
            self.custom_backend = backend
            if self.plane not in _PLANE_NAMES:
                self.plane = "store"

    def __set_name__(self, owner: builtins.type, name: str) -> None:
        self.name = name

    def _guard_write(self, value: Any) -> Any:
        if self.type_guard is not None:
            if builtins.type(value) is not self.type_guard:
                raise TypeError(
                    f"field {self.name!r} requires {self.type_guard.__name__}, "
                    f"got {builtins.type(value).__name__} (no coerce)"
                )
        if self.validate is not None:
            value = self.validate(value)
        return value

    def __get__(self, obj: Any, owner: builtins.type | None = None) -> Any:
        if obj is None:
            return self
        behavior = getattr(obj, "_behavior", None)
        if behavior is not None and not self.shared:
            if self.plane == "ref":
                val = behavior.ref_get(obj, self)
            else:
                val = behavior.plane_get(self.plane, obj, self)
            if val is not MISSING:
                return val
        return obj.__dict__.get(self.name, self.default)

    def __set__(self, obj: Any, value: Any) -> None:
        value = self._guard_write(value)
        behavior = getattr(obj, "_behavior", None)
        if behavior is not None and not self.shared:
            if self.plane != "ref":
                # per visitor; never mirrored into the instance every visitor shares
                behavior.plane_set(self.plane, obj, self, value)
                return
            if behavior.ref_set(obj, self, value):
                return
        # shortcut: process-local; use KeepState/Host DB for multi-worker
        obj.__dict__[self.name] = value


def MorphState(
    default: Any = None,
    *,
    backend: Any = "session",
    key: str | None = None,
    type: Any = None,
    validate: Callable[[Any], Any] | None = None,
) -> Field:
    if isinstance(backend, str):
        return Field(
            default, plane=backend, key=key, type=type, validate=validate, backend=backend
        )
    return Field(
        default, plane="store", key=key, type=type, validate=validate, backend=backend
    )


def RefState(
    default: Any = None,
    *,
    type: Any = None,
    validate: Callable[[Any], Any] | None = None,
    shared: bool = False,
) -> Field:
    """Silent in-process field. Once bound, each visitor (verified Cap
    subject) gets its own value, starting from a copy of the instance value.
    Without Channel the value is app-wide; once attached, a write with no
    subject raises. Eviction resets a visitor: no security counters here.

    ``shared=True``: one process-local value for every visitor. Never for
    secrets or per-user input.
    """
    return Field(default, plane="ref", type=type, validate=validate, shared=shared)


def UiState(
    default: Any = None,
    *,
    type: Any = None,
    validate: Callable[[Any], Any] | None = None,
) -> Field:
    return MorphState(default, backend="session", type=type, validate=validate)


def PrefState(
    default: Any = None,
    *,
    key: str | None = None,
    type: Any = None,
    validate: Callable[[Any], Any] | None = None,
) -> Field:
    return MorphState(default, backend="client", key=key, type=type, validate=validate)


def KeepState(
    default: Any = None,
    *,
    type: Any = None,
    validate: Callable[[Any], Any] | None = None,
) -> Field:
    return MorphState(default, backend="store", type=type, validate=validate)


def plane_storage_key(plane: str, inst: Any, fld: Field) -> str:
    cid = str(getattr(inst, "id", "") or "component")
    if plane == "client":
        return client_path(fld.name, fld.key)
    return field_key(cid, fld.name)
