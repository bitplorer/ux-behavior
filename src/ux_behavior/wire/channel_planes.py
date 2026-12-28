"""Channel-backed plane adapters — failures reported, never silent."""

from __future__ import annotations

from typing import Any, Callable

from ux_behavior.planes import MISSING, SharedValues, SubjectBags


def channel_visitor() -> Callable[[], str | None]:
    """Visitor subject: the verified Cap subject of the running action.

    A page GET has none, by design: RefState and the client mirror live in
    the process that ran the action, so a fresh page paints their seed or
    default in every mode (see docs/reference/STATE.md).
    """
    from ux_channel.host.context import current_verified

    def subject() -> str | None:
        return getattr(current_verified(), "subject", None)

    return subject


class ChannelSessionBackend:
    def __init__(self, channel_state: Any) -> None:
        self._st = channel_state

    def get(self, key: str, default: Any = None) -> Any:
        return self._st.session(key, default).get(default)

    def set(self, key: str, value: Any) -> None:
        self._st.session(key).set(value)


class ChannelClientBackend:
    def __init__(
        self,
        channel_state: Any,
        *,
        visitor: Callable[[], str | None],
        diagnostics: Any = None,
    ) -> None:
        self._st = channel_state
        self._visitor = visitor
        self._mirror = SubjectBags()  # per visitor, bounded
        self._diag = diagnostics

    def get(self, key: str, default: Any = None) -> Any:
        subject = self._visitor()
        if not subject:
            return MISSING
        return self._mirror.bag(subject).get(key, MISSING)

    def set(self, key: str, value: Any) -> None:
        subject = self._visitor()
        if subject:
            self._mirror.bag(subject)[key] = value
        try:
            self._st.client.set(key, value)
        except Exception as exc:
            if self._diag is not None:
                self._diag.warn(
                    "CLIENT_PLANE_PUSH_FAILED",
                    f"client.set failed for {key!r}: {exc}",
                    key=key,
                    error=type(exc).__name__,
                )
            else:
                raise


def try_install_channel_planes(behavior: Any, channel: Any) -> dict[str, str]:
    """Install subject-keyed session/client planes, or raise.

    Fails closed: the memory planes are one bag per process, so falling back
    to them would let every visitor read every other visitor's values.
    """
    from ux_channel import state as channel_state_fn
    from ux_channel.host import ssr_state

    # ux-channel #81+ keys session values per verified Cap subject.
    if not hasattr(ssr_state, "NoSessionSubject"):
        raise RuntimeError(
            "ux-channel has no per-visitor session keys (NoSessionSubject); "
            "upgrade ux-channel"
        )

    state = behavior.state
    diag = getattr(behavior, "diagnostics", None)
    report: dict[str, str] = dict(state.report)
    st = channel_state_fn(channel, allow=("ui.theme", "ui.density"))
    visitor = channel_visitor()
    behavior._visitor = visitor  # RefState is per visitor from here on
    behavior._shared = SharedValues(channel.state)  # and shared=True the same for every worker

    if not state.is_locked("session"):
        state.use("session", ChannelSessionBackend(st), lock=False, source="channel")
        report["session"] = "channel"

    if not state.is_locked("client"):
        state.use(
            "client",
            ChannelClientBackend(st, visitor=visitor, diagnostics=diag),
            lock=False,
            source="channel",
        )
        report["client"] = "channel"

    report.setdefault("store", state.report.get("store", "memory"))
    behavior._channel_state = st
    return report
