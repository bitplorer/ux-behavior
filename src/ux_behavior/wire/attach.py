"""Live Channel attach (progressive door) — no silent attach failure."""

from __future__ import annotations

import importlib.util
import logging
import os
import secrets
import threading
import warnings
from collections.abc import Mapping
from typing import Any, Callable, NoReturn

from ux_behavior.errors import AuthorityError, ValidationError
from ux_behavior.ops import Op
from ux_behavior.root import _FRAMEWORK_TRUST, _IGNORED_TRUST_LOG
from ux_behavior.validate import is_server_name

DEFAULT_REGION_UID = "app.root"
UX_ACTION_KEY = "ux_action"

# Older builds signed every secret-less attach() with this published string.
# It is a denylist now, not a fallback.
_PUBLIC_DEV_SECRET = "dev-secret-key-32chars-minimum!!!!"
# This package has no other dev switch. Same truthy allowlist as ux-dom #35.
DEBUG_TRUTHY = frozenset({"1", "true", "yes", "on"})
# ChannelConfig fields that are no setting of the app: attach() decides secrets, stores and path.
OWN_SETTINGS = frozenset({
    "allow_memory_stores", "environment", "path", "previous_secrets", "redis_url", "secret", "webrtc_use_redis",
})
_process_dev_secret: str | None = None
_process_dev_secret_lock = threading.Lock()
log = logging.getLogger("ux_behavior")


def _raise_client_safe(exc: Exception) -> None:
    """A refused action reaches the client as a 401 with no field names; refused values
    as a 422 with the message and the fields of the ``ValidationError``.

    The full text of a 401 stays in diagnostics and logs (DISPATCH_FAILED).
    """
    if not isinstance(exc, (AuthorityError, ValidationError)):
        return
    from ux_channel import ActionError

    if isinstance(exc, ValidationError):
        raise ActionError("validation", exc.message, fields={k: [v] for k, v in exc.fields.items()}) from exc
    raise ActionError("unauthorized", "not authorized") from exc


def _lost_ops(behavior: Any, ops: list[Op]) -> list[str]:
    """Ops the region repaint does not carry: all but morphs of mounted components.

    shortcut: assumes mounted components paint inside the region; a component
    rendered outside it loses its morph unreported.
    """
    mounted = behavior.components()
    lost: set[str] = set()
    for op in ops:
        if op.pair != ("ui.dom", "morph"):
            lost.add(op.fq)
        elif (target := op.payload.get("target")) not in mounted:
            lost.add(f"ui.dom.morph {target}")
    return sorted(lost)


def probe() -> dict[str, bool]:
    return {
        "ux_dom": importlib.util.find_spec("ux_dom") is not None,
        "ux_channel": importlib.util.find_spec("ux_channel") is not None,
    }


def present() -> bool:
    return probe().get("ux_channel", False)


def attach_info(behavior: Any | None = None) -> dict[str, Any]:
    available = probe()
    stamp: list[str] = []
    title = ""
    planes: dict[str, str] = {}
    diag: dict[str, Any] = {}
    if behavior is not None:
        title = getattr(behavior, "title", "") or ""
        domains = getattr(behavior, "domains", None)
        if domains is not None:
            stamp = sorted(f"{ns}.{name}" for ns, name in domains.stamp)
        state = getattr(behavior, "state", None)
        if state is not None:
            planes = dict(state.report)
        d = getattr(behavior, "diagnostics", None)
        if d is not None:
            diag = d.summary()
    return {
        "title": title,
        "cores": available,
        "stamp": stamp,
        "ready_for_live": bool(available.get("ux_channel")),
        "attached": getattr(behavior, "_wire", None) is not None,
        "planes": planes,
        "diagnostics": diag,
    }


def debug_requests_dev(env: Mapping[str, str] | None = None) -> bool:
    """True when ``env`` asks for development: ``UX_CHANNEL_ENV``, else ``DEBUG``.

    ``DEBUG`` counts in ``DEBUG_TRUTHY`` after strip + lower. An unknown
    ``UX_CHANNEL_ENV`` raises. ``env`` defaults to ``os.environ``.
    """
    source = os.environ if env is None else env
    if name := source.get("UX_CHANNEL_ENV", "").strip().lower():
        if name not in ("development", "production"):
            raise ValueError(f'UX_CHANNEL_ENV must be "development" or "production", not {name!r}')
        return name == "development"
    return source.get("DEBUG", "").strip().lower() in DEBUG_TRUTHY


def _per_process_dev_secret() -> str:
    """One random secret for this process, same shape as ChannelConfig.development()."""
    global _process_dev_secret
    with _process_dev_secret_lock:
        if _process_dev_secret is None:
            _process_dev_secret = "dev-" + secrets.token_urlsafe(24)
        return _process_dev_secret


def _refuse_attach_secret(diag: Any, message: str) -> NoReturn:
    if diag is not None:
        diag.error("ATTACH_SECRET_REQUIRED", message)
    raise RuntimeError(message)


def _channel_config(
    secret: str, env: Mapping[str, str], path: str = "/ux-channel", **settings: Any
) -> Any:
    """The ChannelConfig attach() boots with. Its names and validators are ux-channel's."""
    from ux_channel import ChannelConfig

    # Channel.boot validates the config again: its warnings come from there, once.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if redis_url := env.get("REDIS_URL"):
            return ChannelConfig.production(secret, path=path, **settings).with_redis(redis_url)
        if debug_requests_dev(env):
            return ChannelConfig.development(
                secret=secret, path=path, allow_memory_stores=True, **settings
            )
        return ChannelConfig.production(secret, path=path, allow_memory_stores=True, **settings)


def _attach_secret(
    explicit: str | None, env: Mapping[str, str] | None, *, store_dev: bool
) -> tuple[str, str | None, bool]:
    """(secret, problem, dev) for Channel.boot. ``problem`` is None when accepted.

    Only attach() passes ``store_dev=True``. A check reads the per-process dev
    secret if attach() already made one, else checks a fresh value of the same
    shape, and stores nothing.

    The public dev constant is never accepted. Length and strength rules are
    ux-channel's: the secret goes through the same ChannelConfig attach()
    boots with, then CapService, and their error text is passed on.
    """
    source = os.environ if env is None else env
    chosen = (
        explicit
        or source.get("UX_CHANNEL_SECRET")
        or source.get("UX_BEHAVIOR_SECRET")
        or ""
    )
    if chosen == _PUBLIC_DEV_SECRET:
        return "", "the public dev secret is not accepted", False
    redis_url = source.get("REDIS_URL")
    if not chosen and redis_url:
        return "", (
            "attach() requires UX_CHANNEL_SECRET or UX_BEHAVIOR_SECRET when "
            "REDIS_URL is set; a per-process dev secret is not shared across processes"
        ), False
    if not chosen and not debug_requests_dev(source):
        return "", (
            "attach() requires UX_CHANNEL_SECRET or UX_BEHAVIOR_SECRET outside dev; "
            "the public dev secret is not accepted"
        ), False
    dev = not chosen
    if dev:
        if store_dev:
            chosen = _per_process_dev_secret()
        else:
            chosen = _process_dev_secret or "dev-" + secrets.token_urlsafe(24)
    try:
        from ux_channel import CapService
    except ImportError as exc:
        return chosen, f"ux_channel is not installed, so the secret cannot be checked: {exc}", dev
    try:
        CapService(_channel_config(chosen, source).secret)
    except ValueError as exc:
        return chosen, f"ux_channel refuses the channel secret: {exc}", dev
    return chosen, None, dev


def attach_secret_problem(
    env: Mapping[str, str] | None = None, *, secret: str | None = None
) -> str | None:
    """None when attach() would accept the secret config in ``env``.

    Otherwise the message attach() raises with (``ATTACH_SECRET_REQUIRED``).
    ``env`` defaults to ``os.environ``; ``secret`` is attach()'s ``secret=``.
    Length rules come from ux-channel. Without it this returns a "not
    installed" message; attach() itself returns None (``CHANNEL_MISSING``).
    Pure: it changes no module state.
    """
    return _attach_secret(secret, env, store_dev=False)[1]


def _payload_from(ctx: Any, args: dict[str, Any]) -> dict[str, Any]:
    reserved = {UX_ACTION_KEY, "_trusted"}
    if "_trusted" in args:
        log.warning(_IGNORED_TRUST_LOG)
    payload = {k: v for k, v in args.items() if k not in reserved}
    if ctx is not None:
        form = getattr(ctx, "form", None) or getattr(ctx, "data", None) or {}
        if isinstance(form, dict):
            for key, value in form.items():
                if key in reserved:
                    if key == "_trusted":
                        log.warning(_IGNORED_TRUST_LOG)
                    continue
                if key not in payload:
                    payload[str(key)] = value
    return payload


def attach(
    behavior: Any,
    asgi: Any,
    *,
    secret: str | None = None,
    path: str = "/ux-channel",
    region: Callable[[], Any] | None = None,
    uid: str | None = None,
    channel_planes: bool = True,
    **settings: Any,
) -> Any:
    """Boot a Channel on ``asgi`` and wire ``behavior`` to it.

    ``settings`` are fields of ux-channel's ``ChannelConfig``. A name or value
    it refuses raises, also without ``strict_attach``.
    """
    if own := sorted(OWN_SETTINGS & settings.keys()):
        raise TypeError(f"attach() does not take {', '.join(own)} as a setting")
    diag = getattr(behavior, "diagnostics", None)
    existing = getattr(behavior, "_wire", None)
    if existing is not None and settings:
        if changed := sorted(k for k, v in settings.items() if getattr(existing.config, k, None) != v):
            raise ValueError(f"already attached with other settings: {', '.join(changed)}")

    if region is not None:
        behavior._region_render = region
    if uid:
        behavior._region_uid = uid

    if existing is not None:
        if diag is not None:
            diag.info("ATTACH_IDEMPOTENT", "attach() called again; returning existing wire")
        return existing

    if asgi is None:
        if diag is not None:
            diag.warn("ATTACH_NO_ASGI", "attach(asgi=None) — not live")
        return None

    try:
        from ux_channel import Channel
    except ImportError as exc:
        if diag is not None:
            diag.error(
                "CHANNEL_MISSING",
                "ux_channel not installed; attach aborted",
                error=str(exc),
            )
        if getattr(behavior, "strict_attach", False):
            raise
        return None

    secret, problem, dev = _attach_secret(secret, None, store_dev=True)
    if problem is not None:
        _refuse_attach_secret(diag, problem)
    if dev and diag is not None:
        diag.warn(
            "ATTACH_DEV_SECRET",
            "using a per-process dev secret; set UX_CHANNEL_SECRET in production",
        )

    cfg = _channel_config(secret, os.environ, path, **settings)
    try:
        ch = Channel.boot(asgi, config=cfg)
    except Exception as exc:
        if diag is not None:
            diag.error(
                "ATTACH_BOOT_FAILED",
                f"Channel.boot failed: {exc}",
                error=type(exc).__name__,
            )
        if settings or getattr(behavior, "strict_attach", False):
            raise
        return None

    # Planes before the dispatch handler: no action may run on the shared memory planes.
    if channel_planes:
        from ux_behavior.wire.channel_planes import try_install_channel_planes

        try:
            report = try_install_channel_planes(behavior, ch)
        except Exception as exc:
            # fail closed: memory planes would be shared by every visitor
            if diag is not None:
                diag.error(
                    "PLANES_INSTALL_FAILED",
                    f"channel planes not installed: {exc}",
                    error=type(exc).__name__,
                )
            raise
        if diag is not None:
            diag.info("PLANES_INSTALLED", "channel plane backends", **report)

    slot_uid = getattr(behavior, "_region_uid", None) or DEFAULT_REGION_UID

    def _paint(ctx=None):
        fn = getattr(behavior, "_region_render", None)
        if not callable(fn):
            if diag is not None:
                diag.warn("REGION_EMPTY", "no region render callable; painting empty")
            return ""
        tree = fn()
        if tree is None:
            return ""
        if hasattr(tree, "__render__"):
            return tree.__render__(pretty=False)
        return str(tree)

    @ch.before
    def _cap_names_the_action(intent: Any, args: dict[str, Any]) -> Any:
        if intent.action != "ux_behavior.dispatch":
            return None
        # intent.args is what the Cap signs. ``args`` has the form fields too, and the handler gets it.
        signed = intent.args if intent.cap else {}
        for name in [name for name in args if is_server_name(name) and name not in signed]:
            if name != "_trusted":  # _payload_from drops it, with a warning in the log
                del args[name]
        if not intent.args.get(UX_ACTION_KEY):
            from ux_channel import Result

            return Result.failure(
                "bad_request",
                f"the Cap names no action; mint it with app.control(...), which signs {UX_ACTION_KEY} in the args",
            )
        return None

    slot = ch.region(slot_uid)(_paint)
    warned: set[str] = set()

    def _report_lost_ops(name: str, ops: list[Op]) -> None:
        """Warn once per action about Ops the repaint drops (never raise: the action ran)."""
        lost = _lost_ops(behavior, ops)
        if not lost or name in warned or diag is None:
            return
        warned.add(name)
        diag.warn(
            "DISPATCH_OPS_DROPPED",
            f"{name!r} returned {', '.join(lost)}; stock attach() sends only the "
            "region repaint. Return them from a Host @ch.on handler.",
            action=name,
            ops=lost,
        )

    async def _run_dispatch(ctx: Any, ux_action: str, args: dict[str, Any]) -> None:
        name = str(ux_action or "")
        if not name:
            if diag is not None:
                diag.warn("DISPATCH_EMPTY_ACTION", "inbound event missing ux_action")
            return
        try:
            ops = await behavior.async_dispatch(
                name, _trusted=_FRAMEWORK_TRUST, **_payload_from(ctx, args)
            )
            _report_lost_ops(name, ops)
        except Exception as exc:
            if diag is not None and not isinstance(exc, ValidationError):
                diag.error(
                    "DISPATCH_FAILED",
                    f"async_dispatch failed: {exc}",
                    action=name,
                    error=type(exc).__name__,
                )
            _raise_client_safe(exc)
            raise

    try:

        @ch.on("ux_behavior.dispatch", refresh=[slot], idempotent=False)
        async def dispatch_async(ctx, ux_action: str = "", **args: Any):
            await _run_dispatch(ctx, ux_action, args)
            return None

        behavior._dispatch = dispatch_async
        if diag is not None:
            diag.info("ATTACH_ASYNC_HANDLER", "registered async dispatch handler")
    except Exception as exc:
        if diag is not None:
            diag.warn(
                "ATTACH_ASYNC_HANDLER_FAILED",
                f"async handler rejected ({exc}); falling back to sync",
                error=type(exc).__name__,
            )

        @ch.on("ux_behavior.dispatch", refresh=[slot], idempotent=False)
        def dispatch_sync(ctx, ux_action: str = "", **args: Any):
            name = str(ux_action or "")
            if not name:
                if diag is not None:
                    diag.warn("DISPATCH_EMPTY_ACTION", "inbound event missing ux_action")
                return None
            try:
                ops = behavior.dispatch(
                    name, _trusted=_FRAMEWORK_TRUST, **_payload_from(ctx, args)
                )
                _report_lost_ops(name, ops)
            except Exception as err:
                if diag is not None and not isinstance(err, ValidationError):
                    diag.error(
                        "DISPATCH_FAILED",
                        f"dispatch failed: {err}",
                        action=name,
                        error=type(err).__name__,
                    )
                _raise_client_safe(err)
                raise
            return None

        behavior._dispatch = dispatch_sync

    behavior._wire = ch
    behavior._region_uid = slot_uid
    if diag is not None:
        diag.info("ATTACH_OK", "Channel attached", path=path, region=slot_uid)

    try:
        from ux_behavior.wire.drivers import try_register_drivers

        dreport = try_register_drivers(behavior, ch)
        if diag is not None and dreport:
            diag.info("DRIVERS_REPORT", "driver registration", **dreport)
    except Exception as exc:
        if diag is not None:
            diag.warn(
                "DRIVERS_FAILED",
                f"driver registration failed: {exc}",
                error=type(exc).__name__,
            )

    return ch
