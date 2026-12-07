"""Stock attach(): control(sub=) reaches the Cap; Ops it cannot deliver are refused."""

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
        self.count += 1  # None: dirty morph, delivered by the region repaint

    @action(caps=())
    def tell(self):
        return [notify("added")]


def _attach(
    monkeypatch: pytest.MonkeyPatch, *, reject_async: bool = False
) -> tuple[Behavior, list[dict]]:
    monkeypatch.setenv("UX_CHANNEL_SECRET", "s" * 40)
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)
    module = _channel(reject_async=reject_async)
    minted: list[dict] = []

    def control(self, handler, **kw):
        minted.append(kw)
        return types.SimpleNamespace(as_ux_dom=lambda: {"data_cap": "cap"})

    module.Channel.control = control
    monkeypatch.setitem(sys.modules, "ux_channel", module)
    app = Behavior.boot()
    app.add(Shelf)
    assert app.attach(object(), channel_planes=False) is not None
    return app, minted


def test_control_passes_sub_to_the_cap(monkeypatch: pytest.MonkeyPatch):
    app, minted = _attach(monkeypatch)
    app.control("shelf.add", sub="visitor-1")
    app.control("shelf.add")
    assert [kw["sub"] for kw in minted] == ["visitor-1", None]
    assert "sub" not in minted[0]["trust"]  # the Cap subject, not an action argument


async def test_async_wire_refuses_ops_it_would_drop(monkeypatch: pytest.MonkeyPatch):
    app, _ = _attach(monkeypatch)
    await app._dispatch(None, ux_action="shelf.add")  # morph only: region repaint
    with pytest.raises(RuntimeError, match=r"'shelf.tell' returned log.append Ops"):
        await app._dispatch(None, ux_action="shelf.tell")
    assert "DISPATCH_FAILED" in app.diagnostics.summary()["codes"]


def test_sync_wire_refuses_ops_it_would_drop(monkeypatch: pytest.MonkeyPatch):
    app, _ = _attach(monkeypatch, reject_async=True)
    app._dispatch(None, ux_action="shelf.add")
    with pytest.raises(RuntimeError, match=r"'shelf.tell' returned log.append Ops"):
        app._dispatch(None, ux_action="shelf.tell")
