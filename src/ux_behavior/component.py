"""Component — unit of product behavior with render + actions.

Contract (structural + concrete base)
------------------------------------
``ComponentProtocol`` is the structural typing surface. Any object that
provides ``id``, ``render``, ``__render__``, and ``__async_render__``
satisfies it (``@runtime_checkable``).

``Component`` is the concrete author base: subclass it, implement
``render``. ``id`` defaults to ``ClassName.lower()``; set ``id = "..."``
on the class to override. Composition layers (e.g. ux-compose) own
serialization (``__render__`` / ``__async_render__``).
"""

from __future__ import annotations

from inspect import unwrap
from typing import Any, AsyncIterator, Protocol, runtime_checkable

from ux_behavior.action import ActionMethod
from ux_behavior.fields import Field
from ux_behavior.guard import is_guarded, may_write, refuse_assignment, refuse_shared_default


@runtime_checkable
class ComponentProtocol(Protocol):
    """Structural contract for a behavior unit on the router/response plane.

    * ``render`` — author markup / tree (required)
    * ``__render__`` — sync HTML (or serializable) form
    * ``__async_render__`` — async stream for StreamingResponse
    """

    id: str

    def render(self) -> Any:
        """Return markup for this unit."""
        ...

    def __render__(self, pretty: bool = False, **kw: Any) -> str:
        """Serialize live render output to HTML string."""
        ...

    def __async_render__(
        self, pretty: bool = False, **kw: Any
    ) -> AsyncIterator[str]:
        """Async HTML stream for StreamingResponse / DirectoryRouter plane."""
        ...


def _kind(value: Any) -> str:
    if isinstance(value, Field):
        return "state field"
    return "action" if isinstance(value, ActionMethod) else ""


def _clash(owner: str, name: str, first: Any, second: Any) -> TypeError:
    one, two = (_kind(v) or f"plain {type(v).__name__}" for v in (first, second))
    return TypeError(
        f"{owner}: {name!r} is defined twice, as {one} and as {two}, and one would "
        "silently replace the other. Give one of them another name"
    )


class _ClassBody(dict):
    """Class namespace that refuses a second definition of a field or action."""

    def __setitem__(self, name: str, value: Any) -> None:
        old = self.get(name, value)
        # a plain function may become an action: save = action(caps=())(save)
        wraps = _kind(value) == "action" and unwrap(value, stop=lambda f: f is old) is old
        if old is not value and (_kind(old) or _kind(value)) and not wraps:
            raise _clash(self.get("__qualname__", "Component"), name, old, value)
        super().__setitem__(name, value)


# The Protocol metaclass, so a Component can still inherit an ABC or a Protocol.
class _ComponentMeta(type(ComponentProtocol)):  # type: ignore[misc]
    @classmethod
    def __prepare__(mcls, name: str, bases: Any, /, **kwargs: Any) -> _ClassBody:
        return _ClassBody()


class Component(metaclass=_ComponentMeta):
    """Base for product behavior components.

    Subclass and implement ``render``. Methods decorated with ``@action``
    become the behavior entry points.

    **Identity**

    * Default: ``id = ClassName.lower()`` (e.g. ``Cart`` → ``"cart"``)
    * Opt-in custom: declare ``id = "bag"`` on the class body

    **Names**

    A state field and an action cannot share a name, in one class or with a
    base or mixin: the class is refused with ``TypeError``. A subclass may
    replace a field by a field or a property, an action by an action, or drop
    either with ``name = None``. ``id``, ``render`` and ``bind_behavior`` are never a
    field or an action.

    **What an action may write**

    State fields, by assignment. The instance serves every visitor, so an action that
    assigns anything else raises ``AttributeError``, and a list or dict of a state field
    that it changes in place raises ``RuntimeError``. ``__init__`` and code at the start
    of the app may assign what they like. A class with actions takes no list, dict or
    set as a class attribute, but for constants (``NAMES = [...]``).

    ``bind_behavior`` is called by ``Behavior.add`` so plane-aware fields work.

    ``__render__`` / ``__async_render__`` are intentionally unimplemented
    here — composition layers supply serialization (and must satisfy
    ``ComponentProtocol``).
    """

    id: str = ""

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        # Auto-id only when this class body did not declare id=...
        if "id" not in cls.__dict__:
            cls.id = cls.__name__.lower()
        winners: dict[str, Any] = {}
        for klass in cls.__mro__:
            for name, value in vars(klass).items():
                winner = winners.setdefault(name, value)
                if value is None:
                    winners[name] = None  # dropped: definitions further up do not count
                if winner is None or _kind(winner) == _kind(value):
                    continue
                if isinstance(winner, property) and isinstance(value, Field):
                    continue
                # a plain default or hook in a base may become a field or action
                if _kind(value) or klass is Component:
                    raise _clash(cls.__qualname__, name, value, winner)
        if any(isinstance(value, ActionMethod) for value in winners.values()):
            for name, value in winners.items():
                refuse_shared_default(cls.__qualname__, name, value)

    def __init__(self) -> None:
        self._behavior: Any = None

    def _before_action(self) -> None:
        """For a host such as ux-compose: runs before every action, however it starts. What it raises refuses the action.

        One call can run it two times, so it changes nothing.
        """

    def __setattr__(self, name: str, value: Any) -> None:
        if is_guarded(self) and not may_write(self, name):
            refuse_assignment(self, name)
        super().__setattr__(name, value)

    def __delattr__(self, name: str) -> None:
        if is_guarded(self) and not may_write(self, name, "__delete__"):
            refuse_assignment(self, name)
        super().__delattr__(name)

    def bind_behavior(self, behavior: Any) -> None:
        self._behavior = behavior

    def paints_after_action(self) -> bool:
        """False for one that an action cannot paint. Then an action that changed no state sends nothing."""
        return type(self).render is not Component.render

    def render(self) -> Any:
        """Return markup for this unit. Subclasses must implement."""
        raise NotImplementedError(f"{type(self).__name__}.render() is required")

    def __render__(self, pretty: bool = False, **kw: Any) -> str:
        """Serialize live render output. Subclasses / composition must implement."""
        raise NotImplementedError(
            f"{type(self).__name__}.__render__() is required "
            "(composition layer should provide HTML serialization)"
        )

    async def __async_render__(
        self, pretty: bool = False, **kw: Any
    ) -> AsyncIterator[str]:
        """Async HTML stream. Subclasses / composition must implement."""
        raise NotImplementedError(
            f"{type(self).__name__}.__async_render__() is required "
            "(composition layer should provide streaming HTML)"
        )
        # make this an async generator for type-checkers
        if False:  # pragma: no cover
            yield ""
