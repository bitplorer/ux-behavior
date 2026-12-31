"""Action argument binding and type checks.

The product signature is the @action function (self skipped). Envelope keys
from Channel Intent (``args=dict``) and BoundAction's ``__call__(*args, **kwargs)``
are not product parameters. ``apply_defaults`` filling VAR_POSITIONAL as
``args=()`` is how ``tick() got an unexpected keyword argument 'args'`` leaked.
"""

from __future__ import annotations

import inspect
import sys
from annotationlib import Format, ForwardRef
from functools import lru_cache
from typing import Annotated, Any, Callable, Literal, Union, evaluate_forward_ref, get_args, get_origin

from ux_behavior.errors import ValidationError

_PLAIN = (str, int, float, bool, type(None))
_WRONG_TYPE = {"int": "Write a whole number.", "float": "Write a number."}  # what the visitor reads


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


def is_server_name(name: str) -> bool:
    """A name that only the server fills, by the rule of ux-channel. What a visitor sent under it is dropped."""
    return name in ("ctx", "principal") or name.startswith("_")


def _unpack_intent_args(sig: inspect.Signature, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Flatten Channel-style ``args=dict`` unless the action declares ``args``.

    The dict is what a visitor sent, so the names of the server in it are dropped.
    """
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
    out = {key: value for key, value in packed.items() if not is_server_name(str(key))}
    for key, value in kwargs.items():
        if key == "args":
            continue
        out[key] = value
    return out


class _FormInside(TypeError):
    """A form inside another type: the caller sends its fields, so nobody can send this."""


def _is_form(ann: Any) -> bool:
    valio = sys.modules.get("ux_valio")  # a class with its fields has loaded it
    return hasattr(valio, "is_form") and valio.is_form(ann)  # an older one has no forms


def _read_forms(fn: Any) -> dict[str, tuple[type, dict[str, Any]]]:
    """Each parameter whose type is a form: its class, and the types of its fields."""
    forms = {}
    for name, param in _product_signature(fn).parameters.items():
        try:
            ann = _resolve(fn, param.annotation)
        except Exception:
            continue  # argument_checks tells it
        if _is_form(ann):
            forms[name] = ann, sys.modules["ux_valio"].read_fields(ann)
    return forms


def action_signature(fn: Any) -> inspect.Signature:
    """What a caller sends: the parameters of the action, with the fields of a form in place of the form.

    A form (a dataclass with ux-valio fields) checks its values itself. ``| Any`` lets one that
    does not fit its type through to that check, which has the words for the visitor. A missing
    ``bool`` is ``False``: a browser sends nothing for a box that is not checked.
    """
    return _read_action(_bind_target(fn))[0]


@lru_cache(maxsize=1024)  # every call of an action needs it
def _read_action(target: Any) -> tuple[inspect.Signature, dict[str, Any], dict[str, Any]]:
    sig, forms = _product_signature(target), _read_forms(target)
    params = [param for name, param in sig.parameters.items() if name not in forms]
    params += [
        inspect.Parameter(field, inspect.Parameter.KEYWORD_ONLY, default=False if ann is bool else None, annotation=Union[ann, Any])
        for _, fields in forms.values()
        for field, ann in fields.items()
    ]
    flat = sig.replace(parameters=sorted(params, key=lambda param: param.kind))
    return flat, argument_checks(target), forms


def bind_action_args(fn: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    """Bind kwargs to the action signature (method already bound — no self)."""
    sig, checks, forms = _read_action(_bind_target(fn))
    kwargs = _unpack_intent_args(sig, dict(kwargs))
    provided = set(kwargs)
    try:
        bound = sig.bind_partial(**kwargs)
        bound.apply_defaults()
    except TypeError as exc:
        takes = ", ".join(sig.parameters) or "nothing"
        raise ValidationError("This did not work. Load the page again.", detail=f"{exc}. It takes: {takes}") from exc

    out: dict[str, Any] = {}
    errors: dict[str, str] = {}
    details: list[str] = []

    for name, param in sig.parameters.items():
        if name not in checks:  # *args, **kwargs, or a field of a form
            continue
        if name not in bound.arguments:
            if param.default is inspect.Parameter.empty:
                errors[name] = "Fill this in."
                details.append(f"{name!r} is missing")
            continue
        out[name] = bound.arguments[name]
        if name not in provided:
            continue
        if not checks[name](out[name]):
            wanted = _type_name(sig.parameters[name].annotation)
            errors[name] = _WRONG_TYPE.get(wanted, "Check this value.")
            details.append(f"{name!r}: expected {wanted}, got {type(out[name]).__name__}")

    message = "Check what you entered." if errors else ""
    for name, (form, fields) in forms.items():
        valio = sys.modules["ux_valio"]
        try:
            sent = {field: bound.arguments[field] for field in fields if field in kwargs}
            sent |= {field: False for field, ann in fields.items() if ann is bool and sent.get(field) is None}
            out[name] = valio.fill(form, sent)
        except valio.FormErrors as exc:
            errors |= exc.fields
            message = exc.message or "Check the form."  # empty would let the call through
    if message:
        raise ValidationError(message, fields=errors, detail="; ".join(details))
    return out


def _type_name(ann: Any) -> str:
    if ann is inspect.Parameter.empty:
        return "text, a number, a bool or None"
    if isinstance(ann, type) and get_origin(ann) is None:
        return ann.__name__
    return str(ann)


def _resolve(fn: Any, ann: Any) -> Any:
    # Resolves names in quotes too, also inside a type: list["Row"].
    globalns = getattr(inspect.unwrap(fn), "__globals__", {})
    return evaluate_forward_ref(ForwardRef("_hint"), globals=globalns, locals={"_hint": ann})


def argument_checks(fn: Any) -> dict[str, Callable[[Any], bool]]:
    """One check for each parameter that is no form. ``TypeError`` for a type that has none."""
    checks: dict[str, Callable[[Any], bool]] = {}
    forms = _read_forms(fn)
    for form, fields in forms.values():
        # attach() keeps ``ux_action`` for the name of the action.
        if kept := [field for field in fields if is_server_name(field) or field == "ux_action"]:
            raise TypeError(
                f"@action {getattr(fn, '__qualname__', fn)}: the form {form.__name__} has the field {kept[0]!r}, which no "
                "caller can fill: ctx, principal, ux_action and names that start with _ are for the server. Give it another name"
            )
    names = [field for _, fields in forms.values() for field in fields]
    names += [name for name in _product_signature(fn).parameters if name not in forms]
    if twice := {name for name in names if names.count(name) > 1}:
        raise TypeError(f"@action {getattr(fn, '__qualname__', fn)}: a form and the action both have {sorted(twice)}")
    for name, param in _product_signature(fn).parameters.items():
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if name in forms:
            continue
        try:
            checks[name] = _check(_resolve(fn, param.annotation))
        except _FormInside as exc:
            raise TypeError(
                f"@action {getattr(fn, '__qualname__', fn)}: {name!r} has the form {exc} inside another type, "
                f"which no call can fill. Write {name}: {exc}"
            ) from None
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
        if _is_form(ann):
            raise _FormInside(ann.__name__)
        isinstance(None, ann)  # raises for a Protocol or a TypedDict
        if ann in (int, float):  # True is no number, and a browser sends 3.0 as 3
            numbers = int if ann is int else (int, float)
            return lambda value: isinstance(value, numbers) and not isinstance(value, bool)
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
