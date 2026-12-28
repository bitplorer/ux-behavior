"""Channel planes fail closed and stay per visitor (no ux-channel needed)."""

from __future__ import annotations

import importlib.machinery
import sys
import types
from types import SimpleNamespace

import pytest

from test_attach_sync_fallback import _channel_that_rejects_async
from ux_behavior import AuthorityError, Behavior, Component, PrefState, RefState, action
from ux_behavior.wire.channel_planes import try_install_channel_planes


class Prefs(Component):
    id = "prefs"
    theme = PrefState("light", key="ui.theme")

    def render(self):
        return f"<div>{self.theme}</div>"

    @action(caps=())
    def set_theme(self, t: str = "dark"):
        self.theme = t
        return None


class Panel(Component):
    id = "panel"
    note = RefState("")

    def render(self):
        return ""


class _Client:
    def set(self, key, value):
        pass


def _install_fake_channel(monkeypatch, *, per_visitor=True, state=None):
    """Fake ux_channel modules. Returns a setter for the verified subject."""
    who = {"subject": None}
    ux = types.ModuleType("ux_channel")
    ux.state = state or (lambda ch, allow=(): SimpleNamespace(client=_Client()))
    ssr = types.ModuleType("ux_channel.host.ssr_state")
    if per_visitor:
        ssr.NoSessionSubject = type("NoSessionSubject", (RuntimeError,), {})
    ctx = types.ModuleType("ux_channel.host.context")
    ctx.current_verified = lambda: (
        SimpleNamespace(subject=who["subject"]) if who["subject"] else None
    )
    host = types.ModuleType("ux_channel.host")
    host.ssr_state, host.context = ssr, ctx
    for mod in (ux, host, ssr, ctx):
        mod.__spec__ = importlib.machinery.ModuleSpec(mod.__name__, loader=None)
        monkeypatch.setitem(sys.modules, mod.__name__, mod)
    return lambda subject: who.update(subject=subject)


def test_refuses_channel_without_per_visitor_session(monkeypatch):
    _install_fake_channel(monkeypatch, per_visitor=False)
    with pytest.raises(RuntimeError, match="NoSessionSubject"):
        try_install_channel_planes(Behavior.boot(), object())


def test_state_failure_raises_not_memory_fallback(monkeypatch):
    def broken(ch, allow=()):
        raise ValueError("state adapter down")

    _install_fake_channel(monkeypatch, state=broken)
    with pytest.raises(ValueError, match="state adapter down"):
        try_install_channel_planes(Behavior.boot(), object())


def test_attach_raises_when_planes_cannot_install(monkeypatch):
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)
    # this fake Channel has no state(): the import of the plane API fails
    monkeypatch.setitem(sys.modules, "ux_channel", _channel_that_rejects_async())
    app = Behavior.boot()
    with pytest.raises(ImportError):
        app.attach(object())
    assert "PLANES_INSTALL_FAILED" in app.diagnostics.summary()["codes"]


def test_client_mirror_is_per_subject(monkeypatch):
    as_subject = _install_fake_channel(monkeypatch)
    app = Behavior.boot()
    try_install_channel_planes(app, SimpleNamespace(state=None))
    inst = app.add(Prefs)

    as_subject("alice")
    assert app.dispatch("prefs.set_theme", t="dark")
    as_subject("bob")
    assert inst.theme == "light"
    # bob's own identical change still morphs
    assert app.dispatch("prefs.set_theme", t="dark")
    as_subject(None)
    assert inst.theme == "light"  # no subject: nothing mirrored is visible


def test_install_makes_refstate_per_channel_visitor(monkeypatch):
    as_subject = _install_fake_channel(monkeypatch)
    app = Behavior.boot()
    try_install_channel_planes(app, SimpleNamespace(state=None))
    inst = app.add(Panel)

    as_subject("alice")
    inst.note = "alice-secret"
    as_subject("bob")
    assert inst.note == ""
    as_subject("alice")
    assert inst.note == "alice-secret"
    as_subject(None)  # no visitor: app-wide value, untouched by alice
    assert inst.note == ""
    with pytest.raises(AuthorityError):
        inst.note = "no-subject write"  # would be read by every visitor
    assert "note" not in vars(inst)
