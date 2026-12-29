"""What an action may write on a component: its state fields, by assignment.

One registered instance serves every visitor. Anything else that an action puts on it would
be everybody's, and a list that is changed in place is never stored. Both raise here, at the
line that does it. A constructor, code at the start of the app and a paint on a copy are free.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from operator import is_
from typing import Any

_acting: ContextVar[bool] = ContextVar("ux_behavior_acting", default=False)


@contextmanager
def acting() -> Iterator[None]:
    """An action runs here. A task that it starts keeps this; a ``threading.Thread`` does not."""
    token = _acting.set(True)
    try:
        yield
    finally:
        _acting.reset(token)


def is_guarded(inst: Any) -> bool:
    """True in an action, for the instance that every visitor shares."""
    if not _acting.get():
        return False
    known = getattr(inst.__dict__.get("_behavior"), "_components", None)
    return known is not None and known.get(str(inst.id)) is inst


def refuse_assignment(inst: Any, name: str) -> None:
    where = f"{type(inst).__name__}.{name}"
    raise AttributeError(
        f"{where} is not a state field, so an action would change it for every visitor. "
        f"Write {name} = MorphState(...) in the class, or {name} = MorphState(..., shared=True) "
        "for one value that everybody has"
    )


def _refusing(method: str) -> Callable[..., Any]:
    def refuse(self: Any, *_args: Any, **_kwargs: Any) -> Any:
        # RuntimeError, not TypeError: Channel reports TypeError as bad arguments
        raise RuntimeError(f"{self.where} is changed in place ({method}), which is not kept. Write {self.instead}")

    return refuse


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
    setattr(_StateList, _name, _refusing(_name))
for _name in ("update", "pop", "popitem", "clear", "setdefault", "__setitem__", "__delitem__"):
    setattr(_StateDict, _name, _refusing(_name))


def read_only(value: Any, inst: Any, name: str) -> Any:
    """*value* with every list and dict in it refusing a change in place."""
    where = f"{type(inst).__name__}.{name}"

    def convert(item: Any) -> Any:
        kind = type(item)
        if kind is tuple:
            return tuple(map(convert, item))
        if kind is list or kind is _StateList:
            out: Any = _StateList(map(convert, item))
            out.instead = f"self.{name} = [*self.{name}, new], or change a copy: list(self.{name})"
        elif kind is dict or kind is _StateDict:
            out = _StateDict((k, convert(v)) for k, v in item.items())
            out.instead = f"self.{name} = {{**self.{name}, key: new}}, or change a copy: dict(self.{name})"
        else:
            return item
        out.where = where
        return out

    return convert(value)


def to_store(value: Any) -> Any:
    """*value* for a field: a list that an action read from another field becomes an ordinary one."""
    return plain(value) if _acting.get() else value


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
    if type(value) not in (list, dict, set) or name.startswith("__") or name.isupper():
        return  # an upper-case name is a constant
    kind = type(value).__name__
    raise TypeError(
        f"{owner}.{name} is one {kind} for every visitor. Write {name} = MorphState({value!r}) if each "
        f"visitor has their own, {name} = MorphState({value!r}, shared=True) for one that everybody has, "
        f"or {name.upper()} for one that never changes"
    )
