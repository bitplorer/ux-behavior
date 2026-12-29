"""Action argument binding and type checks.

The product signature is the @action function (self skipped). Envelope keys
from Channel Intent (``args=dict``) and BoundAction's ``__call__(*args, **kwargs)``
are not product parameters. ``apply_defaults`` filling VAR_POSITIONAL as
``args=()`` is how ``tick() got an unexpected keyword argument 'args'`` leaked.
"""

from __future__ import annotations

import inspect
from annotationlib import Format, ForwardRef
from typing import Annotated, Any, Callable, Literal, Union, evaluate_forward_ref, get_args, get_origin

from ux_behavior.errors import ValidationError

_PLAIN = (str, int, float, bool, type(None))


def _bind_target(fn: Any) -> Any:
    """Underlying @action function. BoundAction.__call__(*args) is not it."""
    action = getattr(fn, "_action", None)
    inner = getattr(action, "_fn", None) if action is not None else None
    if callable(inner):
        return inner
    inner = getattr(fn, "_fn", None)
    if callable(inner):
        return inner
    inner = getattr(fn, "__func__", None)
    if callable(inner):
        return inner
    return fn


def _product_signature(fn: Any) -> inspect.Signature:
    """Signature authors wrote, without self/cls."""
    sig = inspect.signature(fn, annotation_format=Format.FORWARDREF)
    params = list(sig.parameters.values())
    if params and params[0].name in ("self", "cls") and params[0].kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    ):
        return sig.replace(parameters=params[1:])
    return sig


def _unpack_intent_args(sig: inspect.Signature, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Flatten Channel-style ``args=dict`` unless the action declares ``args``."""
    packed = kwargs.get("args")
    if not isinstance(packed, dict):
        return dict(kwargs)
    if "args" in sig.parameters:
        param = sig.parameters["args"]
        if param.kind not in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            return dict(kwargs)
    out = dict(packed)
    for key, value in kwargs.items():
        if key == "args":
            continue
        out[key] = value
    return out


def bind_action_args(fn: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Bind kwargs to the action signature (method already bound — no self)."""
    target = _bind_target(fn)
    sig = _product_signature(target)
    kwargs = _unpack_intent_args(sig, dict(kwargs))
    provided = set(kwargs)
    checks = argument_checks(target)
    try:
        bound = sig.bind_partial(**kwargs)
        bound.apply_defaults()
    except TypeError as exc:
        raise ValidationError(str(exc)) from exc

    out: dict[str, Any] = {}
    errors: dict[str, str] = {}

    for name, param in sig.parameters.items():
        if param.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        if name not in bound.arguments:
            if param.default is inspect.Parameter.empty:
                errors[name] = "required"
            continue
        out[name] = bound.arguments[name]
        if name not in provided:
            continue
        if not checks[name](out[name]):
            errors[name] = f"expected {_type_name(sig.parameters[name].annotation)}, got {type(out[name]).__name__}"

    if errors:
        raise ValidationError("invalid action arguments", fields=errors)
    return out


def _type_name(ann: Any) -> str:
    if ann is inspect.Parameter.empty:
        return "text, a number, a bool or None"
    if isinstance(ann, type) and get_origin(ann) is None:
        return ann.__name__
    return str(ann)


def argument_checks(fn: Any) -> dict[str, Callable[[Any], bool]]:
    """One check for each parameter. ``TypeError`` for a type that has none."""
    globalns = getattr(inspect.unwrap(fn), "__globals__", {})
    checks = {}
    for name, param in _product_signature(fn).parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        try:
            # Resolves names in quotes too, also inside a type: list["Row"].
            ann = evaluate_forward_ref(ForwardRef("_hint"), globals=globalns, locals={"_hint": param.annotation})
            checks[name] = _check(ann)
        except Exception as exc:
            raise TypeError(
                f"@action {getattr(fn, '__qualname__', fn)}: the type of {name!r} cannot be checked "
                f"({type(exc).__name__}: {exc}). Use a class, list[...], dict[...], Literal, "
                "Annotated or a union of these; a name must be defined in the module, above the action."
            ) from exc
    return checks


def _check(ann: Any) -> Callable[[Any], bool]:
    if ann in (inspect.Parameter.empty, Any, object):
        return lambda value: isinstance(value, _PLAIN)
    if ann is None:
        ann = type(None)
    origin, args = get_origin(ann), get_args(ann)
    if origin is None:
        if hasattr(ann, "__supertype__"):  # NewType
            return _check(ann.__supertype__)
        if hasattr(ann, "__value__"):  # type X = ...
            return _check(ann.__value__)
        if not isinstance(ann, type):
            raise TypeError(f"no check for {ann!r}")
        isinstance(None, ann)  # raises for a Protocol or a TypedDict
        if ann is float:  # a browser sends 3.0 as 3
            return lambda value: isinstance(value, (int, float)) and not isinstance(value, bool)
        return lambda value: isinstance(value, ann)
    if not args:  # typing.List with no item type
        return _check(origin)
    if origin is Annotated:
        return _check(args[0])
    if origin is Literal:
        return lambda value: any(type(value) is type(choice) and value == choice for choice in args)
    if origin is Union:
        members = [_check(arg) for arg in args]
        return lambda value: any(member(value) for member in members)
    if origin is list:
        item = _check(args[0])
        return lambda value: isinstance(value, list) and all(map(item, value))
    if origin is dict:
        key, item = map(_check, args)
        return lambda value: isinstance(value, dict) and all(map(key, value)) and all(map(item, value.values()))
    raise TypeError(f"no check for {ann}")
