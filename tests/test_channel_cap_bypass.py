"""Attaching a Channel must not turn off the in-process Cap check."""
from __future__ import annotations

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ux_behavior import AuthorityError, Behavior, Component, RefState, action


class Vault(Component):
    id = "vault"
    wiped = RefState(False, shared=True)

    def render(self):
        return "<div id='vault'></div>"

    @action(caps=("vault.wipe",))
    def wipe(self):
        self.wiped = True


def _attached(asgi=None):
    app = Behavior.boot(title="Bypass")
    app.add(Vault)
    app.region(lambda: "<div id='app.root'>ok</div>", uid="app.root")
    assert app.attach(asgi or FastAPI(), secret="only-for-tests-0123456789-abcdefghijklmnop") is not None
    return app


def test_attached_untrusted_capped_dispatch_raises():
    app = _attached()
    with pytest.raises(AuthorityError):
        app.dispatch("vault.wipe")
    assert app.get("vault").wiped is False


@pytest.mark.asyncio
async def test_attached_untrusted_capped_async_dispatch_raises():
    app = _attached()
    with pytest.raises(AuthorityError):
        await app.async_dispatch("vault.wipe")


async def _channel_dispatch(app, *, cap: str | None):
    """Real Channel path: Intent on the registry -> ux_behavior.dispatch handler."""
    from ux_channel import Intent

    ch = app._wire
    args = {"ux_action": "vault.wipe"}
    return await ch.registry.async_dispatch(
        Intent(action="ux_behavior.dispatch", args=args, cap=cap)
    )


@pytest.mark.asyncio
async def test_real_channel_with_minted_cap_runs():
    app = _attached()
    ch = app._wire
    cap = ch.mint("ux_behavior.dispatch", {"ux_action": "vault.wipe"})
    result = await _channel_dispatch(app, cap=cap)
    assert getattr(result, "ok", None) is True, result
    assert app.get("vault").wiped is True


@pytest.mark.asyncio
async def test_real_channel_without_cap_is_refused():
    app = _attached()
    result = await _channel_dispatch(app, cap=None)
    assert getattr(result, "ok", None) is False
    assert app.get("vault").wiped is False


@pytest.mark.parametrize("route", ["action", "batch"])
@pytest.mark.parametrize("signed", [{}, {"note": "x"}, {"ux_action": ""}, {"ux_action": None}], ids=str)
def test_a_cap_that_names_no_action_runs_none(signed, route):
    asgi = FastAPI()
    app = _attached(asgi)
    intent = {
        "action": "ux_behavior.dispatch",
        "args": signed,
        "form": {"ux_action": "vault.wipe"},
        "cap": app._wire.mint("ux_behavior.dispatch", signed),
    }
    body = {"intents": [intent]} if route == "batch" else intent
    response = TestClient(asgi).post(f"/ux-channel/{route}", json=body, headers={"X-Channel": "1"})
    assert app.get("vault").wiped is False
    result = response.json()["batch"][0] if route == "batch" else response.json()
    assert result["error"]["code"] == "bad_request"
    assert "app.control" in result["error"]["message"]
