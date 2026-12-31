"""Author-facing errors — message includes next step when known."""

from __future__ import annotations


class BehaviorError(Exception):
    """Base. ``hint`` is the natural next step for Hosts/developers."""

    def __init__(self, message: str, *, hint: str = "") -> None:
        self.hint = hint
        if hint:
            super().__init__(f"{message} → {hint}")
        else:
            super().__init__(message)


class AuthorityError(BehaviorError):
    """Action or plane write refused (Cap / trust / preview / client risk)."""


class ContinuationError(BehaviorError):
    """Event has no continuation."""


class ValidationError(BehaviorError):
    """The posted values are refused. An ``@action`` raises it before it changes state.

    The visitor reads ``message`` and ``fields`` (field name → text), so neither
    says more than the visitor may know. The wire answers with a failed Result.
    ``detail`` is for the author: the log has it, the visitor never sees it.
    """

    def __init__(self, message: str, *, fields: dict[str, str] | None = None, detail: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.fields: dict[str, str] = dict(fields or {})
