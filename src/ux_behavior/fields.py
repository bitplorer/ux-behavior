"""Component field state — MorphState | RefState.

* ``MorphState`` ≈ useState — a change paints the component
* ``RefState``   ≈ useRef   — a change alone does not; an in-process attribute,
  per visitor while a visitor (verified Cap subject) is known, else app-wide
  (``shared=True``: always app-wide, in the Channel's state store once attached)

Storage plane on MorphState: backend="session"|"client"|"store"|PlaneBackend
Host wires plane implementations via ``app.state.use(...)``.

Sugar: UiState, PrefState, KeepState (fixed backend names).
"""

from __future__ import annotations

import builtins
import copy
from typing import Any, Callable

from ux_behavior.guard import is_guarded, read_only, remembered, to_store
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
        if behavior is not None:
            if self.shared:
                val = behavior.shared_get(obj, self)
            elif self.plane == "ref":
                val = behavior.ref_get(obj, self)
            else:
                val = behavior.plane_get(self.plane, obj, self)
            if val is not MISSING:
                return self._for_action(self._fit_read(val, obj, behavior), obj)
            if self.shared or self.plane != "ref":
                return self._for_action(self.start_value(obj), obj)
        # no visitor yet: the instance keeps what is changed in place, never the class
        own = vars(obj)
        if self.name not in own:
            own.setdefault(self.name, self.start_value(obj))
        return own[self.name]

    def start_value(self, obj: Any) -> Any:
        """A copy: an in-place change by one visitor must not reach the others."""
        seed = vars(obj).get(self.name, self.default)
        try:
            return copy.deepcopy(seed)
        except Exception as exc:
            # RuntimeError, not TypeError: Channel reports TypeError as bad arguments
            raise RuntimeError(
                f"State field {self.name!r}: its seed ({builtins.type(seed).__name__}) cannot be "
                "deep-copied per visitor. Seeds must be deep-copyable; keep locks "
                "and clients in a module variable."
            ) from exc

    def _for_action(self, value: Any, obj: Any) -> Any:
        # a visitor's RefState is an object of this process, so a change in place is kept
        stored = self.shared or self.plane != "ref"
        return read_only(value, obj, self.name) if stored and is_guarded(obj) else value

    def _fit_read(self, value: Any, obj: Any, behavior: Any) -> Any:
        """A stored value can be older than the code: one that does not fit ``type=`` gives the start value."""
        guard, kind = self.type_guard, builtins.type(value)
        if guard is None or kind is guard:
            return value
        if guard is tuple and kind is list:  # the store keeps a tuple as a list
            return tuple(value)
        start = self.start_value(obj)
        # a start value may be None, and a store may keep a subclass as its base class
        if value == start or (issubclass(guard, kind) and guard is not bool):
            return value
        behavior.note_misfit(obj, self)
        return start

    def __set__(self, obj: Any, value: Any) -> None:
        value = self._guard_write(to_store(value, obj, self.name))
        if (self.plane == "ref" or self.name[:1] == "_") and (noted := remembered.get()) is not None:
            noted.add(str(obj.id))
        behavior = getattr(obj, "_behavior", None)
        if behavior is not None:
            if self.shared:
                if behavior.shared_set(obj, self, value):
                    return
            elif self.plane != "ref":
                # per visitor; never mirrored into the instance every visitor shares
                behavior.plane_set(self.plane, obj, self, value)
                return
            elif behavior.ref_set(obj, self, value):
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
    shared: bool = False,
) -> Field:
    """What the page shows. A change is painted, and a reload shows it.

    Each visitor has their own value. ``shared=True``: one value for every visitor, kept
    like ``RefState(shared=True)``. The page of who changed it is painted, others see it
    when this component is painted for them again. Never for personal data, as everyone sees it.
    """
    if shared:
        if backend != "session" or key is not None:
            raise TypeError("shared=True has its own place in the store: leave out backend= and key=")
        return Field(default, type=type, validate=validate, shared=True)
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

    ``shared=True``: one value for every visitor. Once attached, it lives in the
    Channel's state store, so every worker sees it: text, numbers, lists and
    dicts. Assign a new value, a change in place is lost. Never for secrets or
    personal data, as everyone sees it; counts that must be right belong in
    the Host DB. Locks and clients belong in a module variable.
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
