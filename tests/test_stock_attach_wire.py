"""Stock attach(): control(sub=) reaches the Cap; Ops the repaint drops are reported."""

from __future__ import annotations

import sys
import types

import pytest
from test_wire_payload_keys import _channel

from ux_behavior import Behavior, Component, MorphState, action, notify


class Shelf(Component):
    id = "shelf"
    count = MorphState(0)

    def render(self):
        return f"<div id='shelf'>{self.count}</div>"

    @action(caps=())
    def add(self):
        self.count += 1  # None: dirty morph of a mounted component, in the repaint

    @action(caps=())
    def tell(self):
        self.count += 1
        return [notify("added")]


def _attach(
    monkeypatch: pytest.MonkeyPatch,
    *,
    reject_async: bool = False,
    strict_attach: bool = False,
) -> tuple[Behavior, dict]:
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)
    module = _channel(reject_async=reject_async)
    seen: dict = {"minted": []}
    on = module.Channel.on

    def control(self, handler, **kw):
        seen["minted"].append(kw)
        return types.SimpleNamespace(as_ux_dom=lambda: {"data_cap": "cap"})

    def record_on(self, name, refresh=None, idempotent=False):
        seen["refresh"] = refresh
        return on(self, name, refresh=refresh, idempotent=idempotent)

    module.Channel.control = control
    module.Channel.on = record_on
    monkeypatch.setitem(sys.modules, "ux_channel", module)
    app = Behavior.boot(strict_attach=strict_attach)
    shelf = app.add(Shelf)
    assert app.attach(object(), channel_planes=False, region=shelf.render) is not None
    return app, seen


def _dropped(app: Behavior) -> list:
    return [e for e in app.diagnostics.events if e.code == "DISPATCH_OPS_DROPPED"]


def test_control_passes_sub_to_the_cap(monkeypatch: pytest.MonkeyPatch):
    app, seen = _attach(monkeypatch)
    app.control("shelf.add", sub="visitor-1")
    app.control("shelf.add")
    assert [kw["sub"] for kw in seen["minted"]] == ["visitor-1", None]
    assert "sub" not in seen["minted"][0]["trust"]  # the Cap subject, not an action argument


async def test_dropped_op_keeps_the_repaint_and_warns_once(monkeypatch: pytest.MonkeyPatch):
    app, seen = _attach(monkeypatch)
    await app._dispatch(None, ux_action="shelf.add")
    assert _dropped(app) == []  # a mounted component's morph rides the repaint
    await app._dispatch(None, ux_action="shelf.tell")
    await app._dispatch(None, ux_action="shelf.tell")
    (paint,) = seen["refresh"]
    assert paint() == "<div id='shelf'>3</div>"  # no raise: Channel repaints the new state
    (warning,) = _dropped(app)
    assert warning.context == {"action": "shelf.tell", "ops": ["log.append"]}


def test_sync_wire_warns_on_dropped_op(monkeypatch: pytest.MonkeyPatch):
    app, _ = _attach(monkeypatch, reject_async=True)
    app._dispatch(None, ux_action="shelf.tell")
    assert app.get("shelf").count == 1
    assert [e.context["ops"] for e in _dropped(app)] == [["log.append"]]


async def test_validation_error_morph_is_reported(monkeypatch: pytest.MonkeyPatch):
    app, _ = _attach(monkeypatch)
    await app._dispatch(None, ux_action="shelf.add", bogus="1")  # unknown posted key
    (warning,) = _dropped(app)
    assert warning.context["ops"] == ["ui.dom.morph shelf.add-error"]


async def test_strict_attach_still_repaints_and_warns(monkeypatch: pytest.MonkeyPatch):
    """strict_attach is about Channel boot; a dropped Op never fails a ran action."""
    app, seen = _attach(monkeypatch, strict_attach=True)
    await app._dispatch(None, ux_action="shelf.tell")  # no raise
    (paint,) = seen["refresh"]
    assert paint() == "<div id='shelf'>1</div>"
    (warning,) = _dropped(app)
    assert warning.context == {"action": "shelf.tell", "ops": ["log.append"]}
