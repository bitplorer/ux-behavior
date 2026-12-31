"""Composition root — standard Channel interface for product behavior.

Sync and async are first-class. Failures are explicit (raise or diagnostics).
Production default: ``developer_hints=False`` so Cap errors never include
bypass recipes (trust / _trusted) in exception text or diagnostics.
"""

from __future__ import annotations

from contextvars import ContextVar
import copy
from dataclasses import replace

import importlib.util
import logging
from contextlib import contextmanager
from typing import Any, Callable, Iterable, Iterator, Type

from ux_behavior.client_risk import check_client_write
from ux_behavior.action import ask_first
from ux_behavior.diagnostics import Diagnostics
from ux_behavior.domains import DomainTable, default_table
from ux_behavior.errors import AuthorityError, ContinuationError, ValidationError
from ux_behavior.events import (
    Continuation,
    _ContinuationScope,
    _arm_continuation,
    _disarm_continuation,
    _armed_continuations,
    _begin_follow_ups,
    _end_follow_ups,
)
from ux_behavior.fields import Field, plane_storage_key
from ux_behavior.guard import remembered
from ux_behavior.ops import Op, update
from ux_behavior.planes import MISSING, SharedValues, SubjectBags
from ux_behavior.state_api import StateAPI
from ux_behavior.validate import bind_action_args

log = logging.getLogger("ux_behavior")

# Identity, not a bool. JSON and ``dispatch(**body)`` cannot produce it.
_FRAMEWORK_TRUST = object()
# Passed by emit when the armed call was not trusted, so the keyword is
# occupied and a leftover slot cannot become the only ``_trusted`` argument.
_TRUST_NOT_GRANTED = object()
_IGNORED_TRUST_LOG = (
    "ignoring _trusted from caller data; trust is not taken from a payload value"
)


def _without_payload_trust(data: dict[str, Any]) -> dict[str, Any]:
    """Drop a ``_trusted`` key that arrived in posted data."""
    if "_trusted" not in data:
        return data
    log.warning(_IGNORED_TRUST_LOG)
    cleaned = dict(data)
    cleaned.pop("_trusted", None)
    return cleaned


def _public_state(inst: Any) -> dict[str, Any]:
    inst = copy.copy(inst)
    vars(inst)["_ux_reads"] = {}  # one read of the store, for all shared fields
    out = {k: v for k, v in vars(inst).items() if not k.startswith("_")}
    cls = type(inst)
    for key in dir(cls):
        fld = getattr(cls, key, None)
        if key.startswith("_") or not isinstance(fld, Field):
            continue
        if fld.plane == "ref":
            out.pop(key, None)
        else:
            # this visitor's plane value, not a value shared by all visitors
            out[key] = getattr(inst, key)
    return out


_TRUST_SCOPE: ContextVar[frozenset] = ContextVar("ux_behavior_trust_scope", default=frozenset())
_PREVIEW_SCOPE: ContextVar[frozenset] = ContextVar("ux_behavior_preview_scope", default=frozenset())


class Behavior:
    """Composition root. Dumb Hosts: boot → add → attach → control / dispatch."""

    def __init__(
        self,
        title: str = "",
        domains: DomainTable | None = None,
        *,
        strict_caps: bool = True,
        client_risk: bool = True,
        strict_control: bool = False,
        strict_attach: bool = False,
        developer_hints: bool = False,
    ) -> None:
        self.title = title
        self.strict_caps = strict_caps
        self.client_risk = client_risk
        self.strict_control = strict_control
        self.strict_attach = strict_attach
        self.developer_hints = developer_hints
        self.diagnostics = Diagnostics(developer_hints=developer_hints)
        self._components: dict[str, Any] = {}
        self.domains = domains or default_table()
        self.state = StateAPI(self)
        self._continuation_scope = _ContinuationScope()
        # Visitor subject source; the wire door installs Channel's verified Cap subject.
        self._visitor: Callable[[], str | None] | None = None
        self._refs = SubjectBags()
        self._shared: SharedValues | None = None  # the wire door installs it
        self._misfits: set[tuple[str, str]] = set()
        self._cores_available: dict[str, bool] = {
            "ux_dom": False,
            "ux_channel": False,
        }
        self._wire: Any = None
        self._scope_key = object()
        self._region_render: Callable[[], Any] | None = None
        self._region_uid: str | None = None

    @classmethod
    def boot(
        cls,
        title: str = "",
        *,
        strict_caps: bool = True,
        client_risk: bool = True,
        strict_control: bool = False,
        strict_attach: bool = False,
        developer_hints: bool = False,
    ) -> "Behavior":
        root = cls(
            title=title,
            strict_caps=strict_caps,
            client_risk=client_risk,
            strict_control=strict_control,
            strict_attach=strict_attach,
            developer_hints=developer_hints,
        )
        root._cores_available = {
            "ux_dom": importlib.util.find_spec("ux_dom") is not None,
            "ux_channel": importlib.util.find_spec("ux_channel") is not None,
        }
        if not root._cores_available["ux_channel"]:
            root.diagnostics.info(
                "CORE_CHANNEL_ABSENT",
                "ux_channel not installed; live Caps unavailable until install+attach",
            )
        return root

    def _backend_for(self, plane: str, fld: Field | None = None) -> Any:
        if fld is not None and getattr(fld, "custom_backend", None) is not None:
            return fld.custom_backend
        return self.state.backend(plane)

    def plane_get(self, plane: str, inst: Any, fld: Field) -> Any:
        backend = self._backend_for(plane, fld)
        if backend is None:
            return MISSING
        key = plane_storage_key(plane, inst, fld)
        data = getattr(backend, "data", None)
        if isinstance(data, dict):
            if key not in data:
                return MISSING
            return data[key]
        val = backend.get(key, self._start_value(inst, fld))
        if val is MISSING:
            return MISSING
        return val

    def _start_value(self, inst: Any, fld: Field) -> Any:
        """A copy: an in-place change by one visitor must not reach the others."""
        seed = inst.__dict__.get(fld.name, fld.default)
        try:
            return copy.deepcopy(seed)
        except Exception as exc:
            # RuntimeError, not TypeError: Channel reports TypeError as bad arguments
            raise RuntimeError(
                f"State field {fld.name!r}: its seed ({type(seed).__name__}) cannot be "
                "deep-copied per visitor. Seeds must be deep-copyable; keep locks "
                "and clients in a module variable."
            ) from exc

    def ref_get(self, inst: Any, fld: Field) -> Any:
        """This visitor's RefState value; MISSING before attach (app-wide).

        Attached with no subject (page GET, timer): a fresh copy of the seed,
        so an in-place mutation cannot change what every visitor copies.
        """
        if self._visitor is None:
            return MISSING
        subject = self._visitor()
        key = plane_storage_key("session", inst, fld)
        bag = self._refs.bag(subject) if subject else {}
        if key not in bag:
            bag[key] = self._start_value(inst, fld)
        return bag[key]

    def ref_set(self, inst: Any, fld: Field, value: Any) -> bool:
        """Store for this visitor; False with no visitor source (caller writes app-wide).

        Once a visitor source is installed (attach), a write with no subject
        raises: the app-wide value would be read by every visitor.
        """
        if self._visitor is None:
            return False
        subject = self._visitor()
        if not subject:
            raise AuthorityError(
                f"RefState {fld.name!r} is per visitor and this call has no verified "
                "Cap subject. Mint its Cap with sub=, or use RefState(shared=True) "
                "for one app-wide value."
            )
        self._refs.bag(subject)[plane_storage_key("session", inst, fld)] = value
        return True

    def shared_get(self, inst: Any, fld: Field) -> Any:
        """The value for every visitor, else a copy of the start value; MISSING with no store attached."""
        if self._shared is None:
            return MISSING
        cid = str(inst.id)
        reads = vars(inst).get("_ux_reads")  # a host that paints on a copy sets it: one read per paint
        row = None if reads is None else reads.get(cid)
        if row is None:
            row = self._shared.read(cid)
            if reads is not None:
                reads[cid] = row
        return row[fld.name] if fld.name in row else self._start_value(inst, fld)

    def shared_set(self, inst: Any, fld: Field, value: Any) -> bool:
        """Store for every visitor; False with no store (caller writes on the instance)."""
        if self._shared is None:
            return False
        if self.is_preview:
            raise AuthorityError(f"preview cannot write shared field {fld.name!r}")
        cid = str(inst.id)
        try:
            row = self._shared.write(cid, fld.name, value)
        except TypeError as exc:
            # RuntimeError, not TypeError: Channel reports TypeError as bad arguments
            raise RuntimeError(
                f"State field {fld.name!r} is shared, so it lives in the state store: {exc}. "
                "Keep anything else, such as a lock or a client, in a module variable."
            ) from exc
        if (reads := vars(inst).get("_ux_reads")) is not None:
            reads[cid] = row
        return True

    def note_misfit(self, inst: Any, fld: Field) -> None:
        """Log once that a stored value does not fit; never the value."""
        where = (type(inst).__name__, fld.name)
        if where not in self._misfits:
            self._misfits.add(where)
            log.warning(
                "%s.%s: a stored value is no %s, so the start value is used. Did the field change its type?",
                *where,
                fld.type_guard.__name__,
            )

    def plane_set(self, plane: str, inst: Any, fld: Field, value: Any) -> None:
        if self.is_preview and plane in {"session", "store"}:
            raise AuthorityError(
                f"preview cannot write {plane} field {fld.name!r}"
            )
        key = plane_storage_key(plane, inst, fld)
        if plane == "client" and self.client_risk:
            check_client_write(key, value)
        backend = self._backend_for(plane, fld)
        if backend is None:
            self.diagnostics.error(
                "PLANE_NO_BACKEND",
                f"no backend for plane {plane!r}",
                plane=plane,
                field=fld.name,
            )
            # server misconfiguration, not a refused caller: not an AuthorityError
            raise RuntimeError(f"no backend for plane {plane!r}")
        backend.set(key, value)

    @property
    def cores_available(self) -> dict[str, bool]:
        return dict(self._cores_available)

    @property
    def stamp(self) -> frozenset[tuple[str, str]]:
        return self.domains.stamp

    @property
    def continuations(self) -> dict[str, Continuation]:
        return _armed_continuations(self._continuation_scope)

    @property
    def is_preview(self) -> bool:
        return self._scope_key in _PREVIEW_SCOPE.get()

    @contextmanager
    def preview(self) -> Iterator["Behavior"]:
        """Refuse session, store and shared writes in this context only (contextvar, per task/thread)."""
        token = _PREVIEW_SCOPE.set(_PREVIEW_SCOPE.get() | {self._scope_key})
        self.diagnostics.info("PREVIEW_ON", "preview mode enabled")
        try:
            yield self
        finally:
            _PREVIEW_SCOPE.reset(token)
            self.diagnostics.info("PREVIEW_OFF", "preview mode disabled")

    @contextmanager
    def trust(self) -> Iterator["Behavior"]:
        """Trust calls made in this context only (contextvar, per task/thread).

        ``strict_caps`` is not touched, so concurrent requests stay checked.
        A task started inside this block keeps trust after the block ends.
        Never start a long-lived worker, queue consumer, or background task
        inside ``trust()``: that task keeps trust for its whole life.
        """
        token = _TRUST_SCOPE.set(_TRUST_SCOPE.get() | {self._scope_key})
        self.diagnostics.warn("TRUST_ON", "Cap checks skipped in this trust() context")
        try:
            yield self
        finally:
            _TRUST_SCOPE.reset(token)
            self.diagnostics.info("TRUST_OFF", "trust() context closed")

    def _is_trusted(self, trusted: bool) -> bool:
        return bool(trusted) or self._scope_key in _TRUST_SCOPE.get()

    def _take_trust(self, kwargs: dict[str, Any]) -> bool:
        """Trust only when ``_trusted`` is the private sentinel.

        Any other supplied value, including ``True``, ``"yes"``, and ``1``,
        is ignored and logged. ``app.trust()`` still counts.
        """
        if "_trusted" not in kwargs:
            return self._is_trusted(False)
        flag = kwargs.pop("_trusted")
        if flag is _FRAMEWORK_TRUST:
            return self._is_trusted(True)
        if flag is _TRUST_NOT_GRANTED:
            return self._is_trusted(False)
        log.warning(_IGNORED_TRUST_LOG)
        return self._is_trusted(False)

    def use(self, *names: str) -> "Behavior":
        self.domains.use(*names)
        return self

    def domain(
        self,
        name: str,
        version: str,
        pairs: Iterable[tuple[str, str]],
    ) -> "Behavior":
        self.domains.domain(name, version, pairs)
        return self

    def region(self, render: Callable[[], Any], *, uid: str | None = None) -> "Behavior":
        self._region_render = render
        if uid:
            self._region_uid = uid
        return self

    def attach(self, asgi: Any, **kwargs: Any) -> Any:
        from ux_behavior.wire.attach import attach as attach_wire

        return attach_wire(self, asgi, **kwargs)

    def control(self, action: Any, *, sub: str | None = None, **args: Any) -> dict[str, str]:
        from ux_behavior.wire.control import control_attrs

        return control_attrs(self, action, sub=sub, **args)

    def add(self, component: Type[Any] | Any) -> Any:
        if isinstance(component, type):
            inst = component()
        else:
            inst = component
        cid = getattr(inst, "id", None) or getattr(component, "__name__", "component")
        cid = str(cid)
        if not cid:
            raise ValueError("component id must be a non-empty string")
        first = self._components.get(cid, inst)
        if first is not inst:
            raise ValueError(
                f"two components have the id {cid!r}: {type(first).__name__} and {type(inst).__name__}. "
                "An update could reach only one of them, so give one of them another id"
            )
        for klass in type(inst).__mro__:
            for name, fld in vars(klass).items():
                if isinstance(fld, Field) and fld.shared:
                    # info, not warn: kits share on purpose; warn printed every boot
                    self.diagnostics.info(
                        "REF_SHARED",
                        f"{cid}.{name} is shared=True: one "
                        "value for every visitor",
                        id=cid,
                        field=name,
                    )
        bind = getattr(inst, "bind_behavior", None)
        if callable(bind):
            bind(self)
        else:
            setattr(inst, "_behavior", self)
        self._components[cid] = inst
        return inst

    def components(self) -> dict[str, Any]:
        return dict(self._components)

    def get(self, component_id: str) -> Any:
        try:
            return self._components[component_id]
        except KeyError as exc:
            known = ", ".join(sorted(self._components)) or "(none)"
            raise KeyError(
                f"unknown component id {component_id!r}. registered: {known}"
            ) from exc

    def refresh(self, component_id: str) -> list[Op]:
        inst = self.get(component_id)
        render = getattr(inst, "render", None)
        if not callable(render):
            raise TypeError(
                f"component {component_id!r} has no callable render()"
            )
        html = render()
        return [update(component_id, html)]

    def actions(self, component_id: str | None = None) -> list[str]:
        names: list[str] = []
        items = (
            {component_id: self.get(component_id)}
            if component_id is not None
            else self._components
        )
        for cid, inst in items.items():
            for name in dir(inst):
                if name.startswith("_"):
                    continue
                attr = getattr(inst, name, None)
                if callable(attr) and getattr(attr, "_ux_behavior_action", False):
                    names.append(f"{cid}.{name}")
        return sorted(names)

    def _require_caps(self, fn: Any, action: str, *, trusted: bool) -> None:
        caps = tuple(getattr(fn, "_ux_behavior_caps", ()) or ())
        if not caps or trusted:
            return
        if self.strict_caps:
            self.diagnostics.error(
                "CAP_REQUIRED",
                f"{action} requires Cap {caps}",
                action=action,
                caps=list(caps),
            )
            raise AuthorityError(
                f"{action!r} requires Cap {caps}",
                hint=(
                    "attach Channel or use app.trust()"
                    if self.developer_hints
                    else ""
                ),
            )

    @contextmanager
    def _noting_refusal(self, action: str) -> Iterator[None]:
        try:
            yield
        except ValidationError as err:
            self.diagnostics.warn(
                "VALIDATION_FAILED",
                f"{action}: {err.detail or err.message}",
                action=action,
                fields=dict(err.fields),
            )
            raise

    def _finish(
        self,
        action: str,
        component_id: str,
        inst: Any,
        before: dict[str, Any],
        result: Any,
        pending: list[Continuation],
        noted: set[str],
        *,
        trusted: bool = False,
    ) -> list[Op]:
        for item in pending:
            _arm_continuation(self._continuation_scope, replace(item, trusted=trusted))
            self.diagnostics.info(
                "CONTINUATION_ARMED",
                f"follow_up {item.event!r} → {item.action}",
                event=item.event,
                action=item.action,
            )

        if result is None or isinstance(result, list):
            ops = result or []
            # a notice says nothing about the page, so what changed is still to be painted
            if (result is None or ops) and all(op.pair == ("log", "append") for op in ops):
                # No state changed: the action may have changed the app's data, so paint. A RefState alone says "not now".
                quiet = component_id in noted or not getattr(inst, "paints_after_action", lambda: hasattr(inst, "render"))()
                if not quiet or _public_state(inst) != before:
                    ops = [*self.refresh(component_id), *ops]
        else:
            raise TypeError(
                f"{action!r} returned {type(result).__name__}; expected list[Op] | None"
            )
        self._check_stamp(ops)
        return ops

    def _resolve(self, action: str) -> tuple[str, Any, Any]:
        if "." not in action:
            raise ValueError(
                f"action name must be 'component.method', got {action!r}"
            )
        component_id, method = action.rsplit(".", 1)
        inst = self.get(component_id)
        fn = getattr(inst, method, None)
        if fn is None or not callable(fn):
            raise AttributeError(f"unknown action {action!r}")
        if not getattr(fn, "_ux_behavior_action", False):
            raise TypeError(f"{action!r} is not marked with @action")
        return component_id, inst, fn

    def _continuation_args(
        self, event: str, slots: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        event = str(event or "").strip()
        item = _armed_continuations(self._continuation_scope).get(event)
        if item is None:
            self.diagnostics.error(
                "CONTINUATION_MISSING",
                f"no continuation for event {event!r}",
                event=event,
            )
            raise ContinuationError(f"no continuation for event {event!r}")
        resolved = dict(item.args)
        consumed: set[str] = set()
        for dest, src in item.args_from.items():
            if src in slots:
                resolved[dest] = slots[src]
                consumed.add(src)
        for key, value in slots.items():
            if key in consumed or key in resolved:
                continue
            resolved[key] = value
        return item.action, resolved

    def dispatch(self, action: str, /, **kwargs: Any) -> list[Op]:
        trusted = self._take_trust(kwargs)
        component_id, inst, fn = self._resolve(action)
        if getattr(fn, "_ux_behavior_async", False):
            raise TypeError(
                f"{action!r} is async; use await app.async_dispatch(...)"
            )
        self._require_caps(fn, action, trusted=trusted)
        ask_first(inst)  # who may call comes before what they sent
        with self._noting_refusal(action):
            clean = bind_action_args(fn, kwargs)
            token = _begin_follow_ups()
            before = _public_state(inst)
            noted: set[str] = set()
            noting = remembered.set(noted)
            try:
                result = fn(**clean)
            finally:
                remembered.reset(noting)
                pending = _end_follow_ups(token)
        return self._finish(action, component_id, inst, before, result, pending, noted, trusted=trusted)

    async def async_dispatch(self, action: str, /, **kwargs: Any) -> list[Op]:
        trusted = self._take_trust(kwargs)
        component_id, inst, fn = self._resolve(action)
        self._require_caps(fn, action, trusted=trusted)
        ask_first(inst)  # who may call comes before what they sent
        with self._noting_refusal(action):
            clean = bind_action_args(fn, kwargs)
            token = _begin_follow_ups()
            before = _public_state(inst)
            noted: set[str] = set()
            noting = remembered.set(noted)
            try:
                if getattr(fn, "_ux_behavior_async", False):
                    result = await fn(**clean)
                else:
                    result = fn(**clean)
            finally:
                remembered.reset(noting)
                pending = _end_follow_ups(token)
        return self._finish(action, component_id, inst, before, result, pending, noted, trusted=trusted)

    def _verified_payload(self, payload: dict[str, Any] | None) -> dict[str, Any]:
        clean = _without_payload_trust(dict(payload or {}))
        clean["_trusted"] = _FRAMEWORK_TRUST
        return clean

    def dispatch_verified(
        self, name: str, payload: dict[str, Any] | None = None, /
    ) -> list[Op]:
        """only for framework code after Channel or an equivalent check has verified the Cap.

        Trust is this call's sentinel only. A task started while the action
        runs does not inherit it.
        """
        return self.dispatch(name, **self._verified_payload(payload))

    async def async_dispatch_verified(
        self, name: str, payload: dict[str, Any] | None = None, /
    ) -> list[Op]:
        """only for framework code after Channel or an equivalent check has verified the Cap.

        Trust is this call's sentinel only. A task started while the action
        runs does not inherit it.
        """
        return await self.async_dispatch(name, **self._verified_payload(payload))

    def submit(
        self,
        action: str,
        args: dict[str, Any] | None = None,
        /,
        **kwargs: Any,
    ) -> list[Op]:
        payload = _without_payload_trust(dict(args or {}))
        payload.update(kwargs)
        return self.dispatch(action, **payload)

    async def async_submit(
        self,
        action: str,
        args: dict[str, Any] | None = None,
        /,
        **kwargs: Any,
    ) -> list[Op]:
        payload = _without_payload_trust(dict(args or {}))
        payload.update(kwargs)
        return await self.async_dispatch(action, **payload)

    def _armed_trust(self, event: str) -> bool:
        item = _armed_continuations(self._continuation_scope).get(str(event or "").strip())
        return bool(getattr(item, "trusted", False))

    def emit(self, event: str, /, **slots: Any) -> list[Op]:
        trusted = self._armed_trust(event)
        action, resolved = self._continuation_args(event, slots)
        _disarm_continuation(self._continuation_scope, str(event or "").strip())  # single use
        resolved = _without_payload_trust(resolved)
        flag = _FRAMEWORK_TRUST if trusted else _TRUST_NOT_GRANTED
        return self.dispatch(action, _trusted=flag, **resolved)

    async def async_emit(self, event: str, /, **slots: Any) -> list[Op]:
        trusted = self._armed_trust(event)
        action, resolved = self._continuation_args(event, slots)
        _disarm_continuation(self._continuation_scope, str(event or "").strip())  # single use
        resolved = _without_payload_trust(resolved)
        flag = _FRAMEWORK_TRUST if trusted else _TRUST_NOT_GRANTED
        return await self.async_dispatch(action, _trusted=flag, **resolved)

    def _check_stamp(self, ops: list[Op]) -> None:
        for op in ops:
            if not isinstance(op, Op):
                raise TypeError(f"expected Op, got {type(op).__name__}")
            if not self.domains.allows(*op.pair):
                self.diagnostics.error(
                    "STAMP_REJECT",
                    f"pair {op.fq} not on stamp",
                    pair=op.fq,
                )
                raise PermissionError(
                    f"pair {op.fq} is not on the session stamp"
                )
