"""Channel-backed plane adapters — failures reported, never silent."""

from __future__ import annotations

from typing import Any

from ux_behavior.planes import MISSING


class ChannelSessionBackend:
    def __init__(self, channel_state: Any) -> None:
        self._st = channel_state

    def get(self, key: str, default: Any = None) -> Any:
        return self._st.session(key, default).get(default)

    def set(self, key: str, value: Any) -> None:
        self._st.session(key).set(value)


class ChannelClientBackend:
    def __init__(self, channel_state: Any, *, diagnostics: Any = None) -> None:
        from ux_channel.host.context import current_verified

        self._st = channel_state
        self._verified = current_verified
        self._mirror: dict[str, Any] = {}
        self._diag = diagnostics

    def _key(self, key: str) -> str | None:
        """Mirror key for the verified Cap subject; None with no subject."""
        subject = getattr(self._verified(), "subject", None)
        return f"@{subject}/{key}" if subject else None

    def get(self, key: str, default: Any = None) -> Any:
        return self._mirror.get(self._key(key), MISSING)

    def set(self, key: str, value: Any) -> None:
        mirror_key = self._key(key)
        if mirror_key is not None:
            self._mirror[mirror_key] = value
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

    if not state.is_locked("session"):
        state.use("session", ChannelSessionBackend(st), lock=False, source="channel")
        report["session"] = "channel"

    if not state.is_locked("client"):
        state.use(
            "client",
            ChannelClientBackend(st, diagnostics=diag),
            lock=False,
            source="channel",
        )
        report["client"] = "channel"

    report.setdefault("store", state.report.get("store", "memory"))
    behavior._channel_state = st
    return report
