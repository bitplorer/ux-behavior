"""Channel-backed plane adapters — failures reported, never silent."""

from __future__ import annotations

from typing import Any, Callable

from ux_behavior.planes import MISSING, SubjectBags


def channel_visitor() -> Callable[[], str | None]:
    """Visitor subject for writes: the verified Cap subject of the running action."""
    from ux_channel.host.context import current_verified

    def subject() -> str | None:
        return getattr(current_verified(), "subject", None)

    return subject


def channel_reader() -> Callable[[], str | None]:
    """Visitor subject for reads: the verified Cap subject, else ``reading_as``.

    A page GET has no verified Cap; the host binds its visitor with
    ``reading_as``, as session MorphState reads do. Never key a write by this.
    RefState bags are process memory, so this paints the visitor's value only
    where the action ran (single-process host), not in a separate ui worker.
    """
    from ux_channel.host.ssr_state import reading_subject

    verified = channel_visitor()

    def subject() -> str | None:
        return verified() or reading_subject()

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
        reader: Callable[[], str | None] | None = None,
        diagnostics: Any = None,
    ) -> None:
        self._st = channel_state
        self._visitor = visitor  # writes
        self._reader = reader or visitor  # reads
        self._mirror = SubjectBags()  # per visitor, bounded
        self._diag = diagnostics

    def get(self, key: str, default: Any = None) -> Any:
        subject = self._reader()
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
    # A page GET paints its visitor's RefState through reading_as.
    if not hasattr(ssr_state, "reading_subject"):
        raise RuntimeError(
            "ux-channel has no reading_subject() for page GET reads; "
            "upgrade ux-channel"
        )

    state = behavior.state
    diag = getattr(behavior, "diagnostics", None)
    report: dict[str, str] = dict(state.report)
    st = channel_state_fn(channel, allow=("ui.theme", "ui.density"))
    visitor, reader = channel_visitor(), channel_reader()
    behavior._visitor = visitor  # RefState is per visitor from here on
    behavior._reader = reader

    if not state.is_locked("session"):
        state.use("session", ChannelSessionBackend(st), lock=False, source="channel")
        report["session"] = "channel"

    if not state.is_locked("client"):
        state.use(
            "client",
            ChannelClientBackend(st, visitor=visitor, reader=reader, diagnostics=diag),
            lock=False,
            source="channel",
        )
        report["client"] = "channel"

    report.setdefault("store", state.report.get("store", "memory"))
    behavior._channel_state = st
    return report
