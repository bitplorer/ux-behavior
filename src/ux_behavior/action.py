"""@action — mark a method as product behavior that produces Ops.

Also provides fail-closed UI binding:

    **self.add.ui(sku="tee")     # preferred author path
    **bind(self.add, sku="tee")  # generic helper

Invoke stays normal::

    self.add(sku="tee")
"""

from __future__ import annotations

import functools
import inspect
import json
import re
from typing import Any, Callable

from ux_behavior.guard import acting
from ux_behavior.ops import Op
from ux_behavior.validate import action_signature, argument_checks


def _normalize_result(result: Any, qualname: str) -> list[Op] | None:
    if result is None:
        return None
    if isinstance(result, Op):
        return [result]
    if isinstance(result, list):
        flat: list[Op] = []
        for item in result:
            if isinstance(item, Op):
                flat.append(item)
            elif isinstance(item, list):
                # chrome macros return list[Op]; allow return [open(...), notify(...)]
                for sub in item:
                    if not isinstance(sub, Op):
                        raise TypeError(
                            f"@action {qualname} must return list[Op] | Op | None; "
                            f"nested list contained {type(sub).__name__}"
                        )
                    flat.append(sub)
            else:
                raise TypeError(
                    f"@action {qualname} must return list[Op] | Op | None; "
                    f"list contained {type(item).__name__}"
                )
        return flat
    raise TypeError(
        f"@action {qualname} must return list[Op] | Op | None, "
        f"got {type(result).__name__}"
    )


def _is_action(obj: Any) -> bool:
    if obj is None:
        return False
    if isinstance(obj, (ActionMethod, BoundAction)):
        return True
    if getattr(obj, "_ux_behavior_action", False):
        return True
    fn = getattr(obj, "__func__", None)
    if fn is not None and getattr(fn, "_ux_behavior_action", False):
        return True
    return False


def _unwrap_action_fn(obj: Any) -> Callable[..., Any]:
    """Return the underlying decorated function."""
    if isinstance(obj, BoundAction):
        return obj._action._fn
    if isinstance(obj, ActionMethod):
        return obj._fn
    fn = getattr(obj, "__func__", None)
    if callable(fn) and getattr(fn, "_ux_behavior_action", False):
        return fn
    if callable(obj) and getattr(obj, "_ux_behavior_action", False):
        return obj  # type: ignore[return-value]
    raise TypeError(
        f"expected an @action method, got {type(obj).__name__}"
    )


def _action_instance(obj: Any) -> Any | None:
    if isinstance(obj, BoundAction):
        return obj._instance
    return getattr(obj, "__self__", None)


def _action_verb_name(fn: Callable[..., Any], instance: Any | None) -> str:
    """Derive channel/progressive action name: {id}.{method} or method."""
    method = getattr(fn, "__name__", "action")
    if instance is not None:
        sid = getattr(instance, "id", None)
        if isinstance(sid, str) and sid.strip():
            return f"{sid.strip()}.{method}"
        cls = type(instance)
        return f"{cls.__name__}.{method}"
    # Unbound: Class.method from qualname when possible
    qn = getattr(fn, "__qualname__", "") or ""
    if "." in qn:
        owner, _, _name = qn.rpartition(".")
        if owner and "<" not in owner:
            return f"{owner}.{method}"
    return method


def _validate_ui_kwargs(fn: Callable[..., Any], kwargs: dict[str, Any]) -> None:
    """Fail closed: kwargs must be parameters of the action (excluding self/cls)."""
    try:
        sig = action_signature(fn)
    except (TypeError, ValueError):
        return
    params = sig.parameters
    # Accept **kwargs on the action as open-ended
    has_var_kw = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
    )
    allowed: set[str] = set()
    for name, p in params.items():
        if name in ("self", "cls"):
            continue
        if p.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        ):
            allowed.add(name)
    if has_var_kw:
        return
    unknown = set(kwargs) - allowed
    if unknown:
        bad = ", ".join(sorted(unknown))
        raise TypeError(
            f"@action {getattr(fn, '__qualname__', fn)!s} ui/bind "
            f"got unexpected kwarg(s): {bad}"
        )


# ``data-ux-arg-{name}`` is an attribute name. HTML has no escape for it.
# Same ASCII identifier ux-compose bind() requires.
_UI_ARG_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\Z")


def _require_ui_arg_names(kwargs: dict[str, Any]) -> None:
    """Reject argument names that cannot safely be attribute-name suffixes."""
    for key in kwargs:
        if isinstance(key, str) and _UI_ARG_NAME.fullmatch(key):
            continue
        raise ValueError(
            f"action argument name {key!r} is not a safe attribute name; "
            "use an ASCII identifier (letters, digits, underscore)"
        )


def action_ui_attrs(
    action_obj: Any,
    *,
    _instance: Any | None = None,
    **kwargs: Any,
) -> dict[str, str]:
    """Build progressive control attrs for an @action callable.

    Fail-closed: non-actions and unknown kwargs raise TypeError.
    Argument names that are not ASCII identifiers raise ValueError.
    Emits both families: ``data-ux-action`` (progressive) and
    ``data-channel-action`` (live synthesizer). No ux_channel import —
    the attr names are the documented triad, not a wire dependency.
    """
    if not _is_action(action_obj):
        raise TypeError(
            f"ui/bind requires an @action method, got {type(action_obj).__name__}"
        )
    _require_ui_arg_names(kwargs)
    fn = _unwrap_action_fn(action_obj)
    instance = _instance if _instance is not None else _action_instance(action_obj)
    if instance is None and isinstance(action_obj, ActionMethod) and "." in action_obj._qualname:
        raise TypeError(
            f"{action_obj._qualname} is the action of a class, so no component would answer. "
            f"Bind it on the component that you added: x = {action_obj._qualname.split('.')[-2]}(), app.add(x), "
            f"then bind(x.{action_obj.__name__})"
        )
    _validate_ui_kwargs(fn, kwargs)
    verb = _action_verb_name(fn, instance)
    attrs: dict[str, str] = {
        "data-ux-action": verb,
        "data-channel-action": verb,
    }
    if kwargs:
        attrs["data-channel-args"] = json.dumps(
            {k: str(v) for k, v in kwargs.items()},
            separators=(",", ":"),
            ensure_ascii=True,
        )
    for k, v in kwargs.items():
        attrs[f"data-ux-arg-{k}"] = str(v)
    return attrs


def bind(action_obj: Any, **kwargs: Any) -> dict[str, str]:
    """Generic helper: ``**bind(self.add, sku=\"tee\")``.

    Same fail-closed rules as ``action.ui``.
    """
    return action_ui_attrs(action_obj, **kwargs)


class BoundAction:
    """Instance-bound @action: callable + ``.ui(**kwargs)``."""

    __slots__ = ("_action", "_instance")

    def __init__(self, action: "ActionMethod", instance: Any) -> None:
        self._action = action
        self._instance = instance

    def __call__(self, /, *args: Any, **kwargs: Any) -> Any:
        return self._action(self._instance, *args, **kwargs)

    def ui(self, **kwargs: Any) -> dict[str, str]:
        """DOM-ready progressive attrs for this action + args."""
        return action_ui_attrs(self, **kwargs)

    @property
    def __func__(self) -> Callable[..., Any]:
        return self._action._fn

    @property
    def __self__(self) -> Any:
        return self._instance

    def __repr__(self) -> str:
        return f"<BoundAction {self._action._qualname} of {self._instance!r}>"

    def __str__(self) -> str:
        # As an attribute, onclick=self.go, it would be a button that does nothing.
        name = self._action.__name__
        raise TypeError(f"the action self.{name} is not text: a button or form takes it as **bind(self.{name})")

    def __getattr__(self, name: str) -> Any:
        # Expose markers for registry introspection
        if name.startswith("_ux_behavior_"):
            return getattr(self._action, name)
        raise AttributeError(name)


def ask_first(instance: Any) -> None:
    """The host's check. A class that is no Component can have actions too, and has none."""
    if hasattr(instance, "_before_action"):
        instance._before_action()


class ActionMethod:
    """Descriptor returned by @action: supports invoke + ``.ui``."""

    def __init__(
        self,
        fn: Callable[..., Any],
        *,
        caps: tuple[str, ...],
        once: bool,
        uploads: Any,
        is_async: bool,
        qualname: str,
    ) -> None:
        self._fn = fn
        self._caps = caps
        self._is_async = is_async
        self._qualname = qualname
        functools.update_wrapper(self, fn)
        self._ux_behavior_action = True
        self._ux_behavior_caps = caps
        self._ux_behavior_once = once
        self._ux_behavior_uploads = uploads
        self._ux_behavior_async = is_async

    def __get__(self, obj: Any, objtype: type | None = None) -> Any:
        if obj is None:
            return self
        return BoundAction(self, obj)

    def __set__(self, obj: Any, value: Any) -> None:
        # The instance is shared: the action would be gone for every visitor.
        raise AttributeError(
            f"{type(obj).__name__}.{self.__name__} is an action and cannot be "
            "assigned; keep state in a field with another name"
        )

    def __call__(self, instance: Any, /, *args: Any, **kwargs: Any) -> Any:
        if self._is_async:

            async def _run() -> list[Op] | None:
                with acting():
                    ask_first(instance)
                    result = await self._fn(instance, *args, **kwargs)
                return _normalize_result(result, self._qualname)

            return _run()

        with acting():
            ask_first(instance)
            result = self._fn(instance, *args, **kwargs)
        return _normalize_result(result, self._qualname)

    def ui(self, **kwargs: Any) -> dict[str, str]:
        """Unbound UI attrs (verb from qualname; prefer bound ``.ui``)."""
        return action_ui_attrs(self, **kwargs)

    def __repr__(self) -> str:
        return f"<ActionMethod {self._qualname}>"

    def __str__(self) -> str:
        # As for BoundAction: onclick=Cart.go would be a button that does nothing.
        name = self.__name__
        how = f"**bind(self.{name}), or **bind(x.{name}) for a component x" if "." in self._qualname else f"**bind({name})"
        raise TypeError(f"the action {self._qualname} is not text: a button or form takes it as {how}")


def action(
    fn: Callable[..., Any] | None = None,
    *,
    caps: tuple[str, ...] | list[str] = (),
    once: bool = False,
    uploads: Any = None,
) -> Any:
    """Decorator. Caps required unless ``caps=()`` (public).

    ``once=True`` is for an action that must not run twice from one page, such as
    placing an order: each Cap minted for it works one time. It needs Channel.

    ``uploads=`` says which files the action takes: ``Uploads`` of ux-channel, or a function that
    gets the component and returns one. It is only kept here, and the host that registers the
    action, such as ux-compose, applies it. ``attach()`` does not, so there a file is refused.

    Supports sync and async methods. Return: None | Op | list[Op].
    Nested list[Op] from chrome macros is flattened one level.

    Each argument is checked against the type of its parameter. A parameter with
    no type takes text, a number, a bool or None. A type that cannot be checked is
    a ``TypeError`` here.

    UI binding (fail-closed)::

        button("+", **self.add.ui(sku="tee"))
        button("+", **bind(self.add, sku="tee"))
    """

    def deco(f: Callable[..., Any]) -> ActionMethod:
        qualname = getattr(f, "__qualname__", "action")
        is_async = inspect.iscoroutinefunction(f)
        argument_checks(f)  # raises here, not at the first call
        return ActionMethod(
            f,
            caps=tuple(caps),
            once=bool(once),
            uploads=uploads,
            is_async=is_async,
            qualname=qualname,
        )

    if fn is not None:
        return deco(fn)
    return deco
