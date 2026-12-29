"""In-process diagnostics.

**Production:** keep ``developer_hints=False`` (Behavior default). Do **not**
serialize ``summary()`` or ``hint`` fields to end-user HTTP responses.
Server logs may still record codes + safe messages.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

Level = Literal["info", "warn", "error"]

log = logging.getLogger("ux_behavior")

MAX_EVENTS = 1000
MAX_TEXT = 500

# Developer-only next steps — never attach when developer_hints is False.
HINTS: dict[str, str] = {
    "CORE_CHANNEL_ABSENT": (
        "pip install ux-channel (or ux-behavior[channel]) then app.attach(asgi)."
    ),
    "CHANNEL_MISSING": "Install ux-channel before attach if live Caps are required.",
    "ATTACH_FAILED": "Inspect Channel ASGI factory; check version compatibility.",
    "ATTACH_NO_ASGI": "Pass a real ASGI app: app.attach(asgi).",
    "ATTACH_DEV_SECRET": (
        "DEBUG is on, so attach() minted a per-process secret. "
        "Set UX_CHANNEL_SECRET even in dev for --workers > 1, --reload, or REDIS_URL."
    ),
    "ATTACH_SECRET_REQUIRED": (
        "Set UX_CHANNEL_SECRET or UX_BEHAVIOR_SECRET. "
        "The published dev secret is not accepted. "
        "DEBUG=1 (true/yes/on) is the local per-process secret only. "
        "A secret ux-channel refuses (secret length or strength) lands here too; "
        "check first with ux_behavior.wire.attach_secret_problem()."
    ),
    "ATTACH_BOOT_FAILED": (
        "Check Channel config and Redis URL; retry attach."
    ),
    "ATTACH_ASYNC_HANDLER": "Inbound dispatch uses async_dispatch.",
    "ATTACH_ASYNC_HANDLER_FAILED": (
        "Sync dispatch is active; prefer a Channel build that accepts async handlers."
    ),
    "ATTACH_IDEMPOTENT": "Reuse the existing Channel; no second boot.",
    "ATTACH_OK": "Live Caps and control() mint are available.",
    "CONTROL_OFFLINE": (
        "Call app.attach(asgi) so control() can mint Cap tokens, "
        "or keep offline attrs for pure SSR tests."
    ),
    "CONTROL_MINT_FAILED": (
        "Inspect Channel control/Cap service; fix secret/trust keys; "
        "or set strict_control=False only while debugging."
    ),
    "CONTROL_FALLBACK_OFFLINE": (
        "Buttons lack Cap until mint works; do not ship this path to production."
    ),
    "CONTROL_NO_DISPATCH": "Re-run attach() so the dispatch handler is registered.",
    "CONTROL_MINTED": "Button attrs include a Cap token.",
    "CAP_REQUIRED": (
        "Attach Channel for live Caps. "
        "app.trust() is for tests and host admin paths. "
        "The wire grants trust only after Channel accepts the Cap."
    ),
    "VALIDATION_FAILED": (
        "The action refused the posted values. The context has the fields."
    ),
    "STAMP_REJECT": (
        "app.use('effects'|'search'|...) or app.domain(...) to agree the pair, "
        "then retry."
    ),
    "CONTINUATION_MISSING": (
        "Call follow_up(event, action) inside a prior @action before emit(event)."
    ),
    "CONTINUATION_ARMED": "Later call app.emit(event, **slots) or async_emit.",
    "DISPATCH_EMPTY_ACTION": "Ensure the client posts ux_action / data_action.",
    "DISPATCH_FAILED": "Read the exception; fix action args, caps, or stamp.",
    "DISPATCH_OPS_DROPPED": (
        "Return these Ops from a Host @ch.on handler (docs/reference/WIRE.md)."
    ),
    "PLANE_NO_BACKEND": "app.state.use(plane, backend) or rely on default memory bags.",
    "CLIENT_PLANE_PUSH_FAILED": (
        "Client mirror kept locally; fix Channel client.set or path allowlist."
    ),
    "PLANES_INSTALL_FAILED": (
        "Attach refused: per-visitor planes need ux-channel with "
        "ux_channel.host.current_verified and a working state(ch). Memory planes are shared by all visitors."
    ),
    "PLANES_INSTALLED": "Session/client backends now use Channel.",
    "REF_SHARED": (
        "One process-local value for every visitor. Never for secrets or per-user input."
    ),
    "DRIVERS_FAILED": "Drivers skipped; stamp still applies — register drivers on Host/Channel.",
    "DRIVER_NO_USE": "Channel has no use(); register drivers on the Host.",
    "DRIVER_FAILED": "Fix Channel domain registration or omit app.use for that domain.",
    "DRIVERS_REPORT": "Domain drivers registered on Channel.",
    "REGION_EMPTY": "app.region(render) or pass region= to attach().",
    "COMPONENT_REPLACE": "Use unique component id= to avoid overwriting.",
    "TRUST_ON": "Leave trust() ASAP; never enable in production request paths.",
    "TRUST_OFF": "strict_caps restored.",
    "PREVIEW_ON": "Writes to session/store raise until the with-block exits.",
    "PREVIEW_OFF": "session/store writes are allowed again.",
}


@dataclass
class DiagEvent:
    level: Level
    code: str
    message: str
    hint: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


def _short(value: Any) -> Any:
    """Long text cut: a caller can put any amount of it in a message."""
    if isinstance(value, str) and len(value) > MAX_TEXT:
        return value[:MAX_TEXT] + "…"
    if isinstance(value, dict):
        return {_short(k): _short(v) for k, v in value.items()}
    return value


class Diagnostics:
    """Keeps the last ``MAX_EVENTS`` events; text over ``MAX_TEXT`` characters is cut.

    Loop over ``list(diagnostics.events)``: other threads add events meanwhile.
    """

    def __init__(self, *, developer_hints: bool = False) -> None:
        self.developer_hints = developer_hints
        self.events: deque[DiagEvent] = deque(maxlen=MAX_EVENTS)

    def _emit(
        self,
        level: Level,
        code: str,
        message: str,
        *,
        hint: str | None = None,
        **context: Any,
    ) -> DiagEvent:
        if self.developer_hints:
            next_step = HINTS.get(code, "") if hint is None else hint
        else:
            next_step = ""
        message, context = _short(message), _short(context)
        ev = DiagEvent(
            level=level,
            code=code,
            message=message,
            hint=next_step,
            context=context,
        )
        self.events.append(ev)
        line = f"[{code}] {message}"
        if next_step:
            line = f"{line} → {next_step}"
        if context and self.developer_hints:
            line = f"{line} | {context}"
        if level == "error":
            log.error(line)
        elif level == "warn":
            log.warning(line)
        else:
            log.info(line)
        return ev

    def info(self, code: str, message: str, *, hint: str | None = None, **context: Any) -> DiagEvent:
        return self._emit("info", code, message, hint=hint, **context)

    def warn(self, code: str, message: str, *, hint: str | None = None, **context: Any) -> DiagEvent:
        return self._emit("warn", code, message, hint=hint, **context)

    def error(self, code: str, message: str, *, hint: str | None = None, **context: Any) -> DiagEvent:
        return self._emit("error", code, message, hint=hint, **context)

    def summary(self) -> dict[str, Any]:
        counts = {"info": 0, "warn": 0, "error": 0}
        for e in list(self.events):
            counts[e.level] = counts.get(e.level, 0) + 1
        return {
            "counts": counts,
            "codes": [e.code for e in list(self.events)],
            "events": [
                {
                    "level": e.level,
                    "code": e.code,
                    "message": e.message,
                    "hint": e.hint,
                    "context": e.context if self.developer_hints else {},
                    "at": e.at,
                }
                for e in list(self.events)
            ],
            "developer_hints": self.developer_hints,
        }

    def clear(self) -> None:
        self.events.clear()

    def has_errors(self) -> bool:
        return any(e.level == "error" for e in list(self.events))

    def has_warnings(self) -> bool:
        return any(e.level == "warn" for e in list(self.events))

    def last_hint(self) -> str:
        """Next step from the most recent warn/error, or empty when hints off."""
        if not self.developer_hints:
            return ""
        for e in reversed(list(self.events)):
            if e.level in ("warn", "error") and e.hint:
                return e.hint
        return ""
