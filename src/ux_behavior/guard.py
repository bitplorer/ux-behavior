"""What an action may write on a component: its state fields, by assignment.

One registered instance serves every visitor. Anything else that an action puts on it would
be everybody's, and a list that is changed in place is never stored. Both raise here, at the
line that does it. A constructor, code at the start of the app and a paint on a copy are free.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cached_property
from inspect import getattr_static, ismemberdescriptor
from operator import is_
from typing import Any

# In an action: what ``read_only`` made, so a loop over a field does not convert it at each step.
_acting: ContextVar[dict[tuple[int, str], tuple[Any, Any]] | None] = ContextVar("ux_behavior_acting", default=None)

# While ``dispatch`` runs an action: the id of each component that assigned a ``RefState``, or a field with a name of its own (``_x``).
remembered: ContextVar[set[str] | None] = ContextVar("ux_behavior_remembered", default=None)


@contextmanager
def acting() -> Iterator[None]:
    """An action runs here. A task that it starts keeps this; a ``threading.Thread`` does not."""
    token = _acting.set({} if _acting.get() is None else _acting.get())
    try:
        yield
    finally:
        _acting.reset(token)


def is_guarded(inst: Any) -> bool:
    """True in an action, for the instance that every visitor shares."""
    if _acting.get() is None:
        return False
    known = getattr(inst.__dict__.get("_behavior"), "_components", None)
    return known is not None and known.get(str(inst.id)) is inst


def may_write(inst: Any, name: str, how: str = "__set__") -> bool:
    """A state field or a property. A slot is a plain attribute."""
    found = getattr_static(type(inst), name, None)
    return hasattr(found, how) and not ismemberdescriptor(found)


def refuse_assignment(inst: Any, name: str) -> None:
    where = f"{type(inst).__name__}.{name}"
    raise AttributeError(
        f"{where} is not a state field (check the spelling). An action would change it for every visitor. "
        f"Write {name} = MorphState(...) in the class, or {name} = MorphState(..., shared=True) "
        "for one value that everybody has"
    )


def _refuse(self: Any, *_args: Any, **_kwargs: Any) -> Any:
    # RuntimeError, not TypeError: Channel reports TypeError as bad arguments
    raise RuntimeError(f"{self.where} is changed in place, which is not kept. {self.instead}")


class _StateList(list):
    """A list from a state field, in an action. Everything but a change in place works."""

    where = instead = ""

    def __iadd__(self, other: Any) -> Any:  # self.items += [x] assigns a new list
        return [*self, *other]

    def __reduce_ex__(self, protocol: Any) -> Any:  # a copy is a plain list
        return list, (list(self),)

    def copy(self) -> list[Any]:
        return list(self)


class _StateDict(dict):
    """A dict from a state field, in an action. Everything but a change in place works."""

    where = instead = ""

    def __ior__(self, other: Any) -> Any:
        return {**self, **dict(other)}

    def __reduce_ex__(self, protocol: Any) -> Any:
        return dict, (dict(self),)


for _name in ("append", "extend", "insert", "remove", "pop", "clear", "sort", "reverse", "__setitem__", "__delitem__", "__imul__"):
    setattr(_StateList, _name, _refuse)
for _name in ("update", "pop", "popitem", "clear", "setdefault", "__setitem__", "__delitem__"):
    setattr(_StateDict, _name, _refuse)


def read_only(value: Any, inst: Any, name: str) -> Any:
    """*value* with every list and dict in it refusing a change in place."""
    if type(value) not in (list, dict, tuple):
        return value
    made = _acting.get()
    before, out = made.get((id(inst), name), (None, None))
    if before is not value and before != value:  # equal is enough: a store gives a new object at each read
        out = _read_only(value, inst, name)
        made[id(inst), name] = value, out
    return out


def _read_only(value: Any, inst: Any, name: str) -> Any:
    inside = f"Copy it, change the copy and assign it: {name} = copy.deepcopy(self.{name}); ...; self.{name} = {name}"

    def convert(item: Any, instead: str = inside) -> Any:
        kind = type(item)
        if kind is tuple:
            return tuple(map(convert, item))
        if kind in (list, _StateList):
            out: Any = _StateList(map(convert, item))
        elif kind in (dict, _StateDict):
            out = _StateDict((k, convert(v)) for k, v in item.items())
        else:
            return item
        out.where, out.instead = f"{type(inst).__name__}.{name}", instead
        return out

    make, new = ("dict", f"{{**self.{name}, key: new}}") if isinstance(value, dict) else ("list", f"[*self.{name}, new]")
    return convert(
        value,
        f"Assign a new one: self.{name} = {new}. "
        f"To sort or remove: {name} = {make}(self.{name}), change it, then self.{name} = {name}",
    )


def to_store(value: Any, inst: Any, name: str) -> Any:
    """*value* for a field: a list that an action read becomes an ordinary one, also if a thread of it writes."""
    (_acting.get() or {}).pop((id(inst), name), None)
    return plain(value)


def plain(value: Any) -> Any:
    """What ``read_only`` made, as the ordinary lists and dicts again. Anything else is the same object."""
    kind = type(value)
    if kind in (dict, _StateDict):
        new: Any = {k: plain(v) for k, v in value.items()}
        same = kind is dict and all(new[k] is value[k] for k in value)
    elif kind in (list, tuple, _StateList):
        new = [plain(item) for item in value]
        same = kind is not _StateList and all(map(is_, new, value))
        new = tuple(new) if kind is tuple else new
    else:
        return value
    return value if same else new


def refuse_shared_default(owner: str, name: str, value: Any) -> None:
    if isinstance(value, cached_property):
        raise TypeError(
            f"{owner}.{name} is a cached_property, so what it gives for the first visitor would stay for all. "
            "Write @property"
        )
    if type(value) not in (list, dict, set) or name.startswith("__") or name.isupper():
        return  # an upper-case name is a constant
    start = "..." if value else repr(value)
    raise TypeError(
        f"{owner}.{name} is one {type(value).__name__} that all visitors share. Write {name} = MorphState({start}) "
        f"if each visitor has their own, {name} = MorphState({start}, shared=True) for one that everybody has, "
        f"or {name.upper()} for one that never changes"
    )
