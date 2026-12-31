"""attach(asgi, name=value) sets a field of ux-channel's ChannelConfig (ux-compose#211)."""

from __future__ import annotations

import time
import types
from dataclasses import fields

import pytest

from ux_behavior import Behavior, Component, action

ux_channel = pytest.importorskip("ux_channel")
fastapi = pytest.importorskip("fastapi")
testclient = pytest.importorskip("fastapi.testclient")

DISPATCH = "ux_behavior.dispatch"
ARGS = {"ux_action": "shelf.add"}


class Shelf(Component):
    id = "shelf"

    def render(self):
        return "<div id='shelf'></div>"

    @action(caps=())
    def add(self): ...


@pytest.fixture(params=["production", "dev"])
def env(request, monkeypatch: pytest.MonkeyPatch):
    for name in ("UX_BEHAVIOR_SECRET", "REDIS_URL", "DEBUG"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    if request.param == "dev":
        monkeypatch.setenv("DEBUG", "1")
    return request.param


def _live(**settings):
    """The Channel, and a call that posts one action with a Cap minted now."""
    asgi, app = fastapi.FastAPI(), Behavior.boot(strict_attach=True)
    app.add(Shelf)
    channel = app.attach(asgi, **settings)
    intent = {"v": "1", "action": DISPATCH, "args": ARGS, "cap": channel.mint(DISPATCH, ARGS)}
    client = testclient.TestClient(asgi)
    return channel, lambda: client.post(
        "/ux-channel/action", json=intent, headers={"X-Channel": "1"}
    ).status_code


def test_an_app_sets_its_call_limit(env, monkeypatch: pytest.MonkeyPatch):
    # The budget refills with time, so the limiter's clock stands still.
    stopped = types.SimpleNamespace(**{**vars(time), "monotonic": lambda: 1000.0})
    monkeypatch.setattr("ux_channel.security.ratelimit.time", stopped)
    _, call = _live(rate_limit_per_minute=60, rate_limit_burst=2)
    assert [call() for _ in range(3)] == [200, 200, 429]


def test_an_app_sets_the_life_of_its_caps(env):
    channel, call = _live(max_cap_age=5000)
    clock, start = channel.registry._caps.host.caps, time.time()
    clock.now_fn = lambda: start + 4900  # past both defaults, 900 and 3600
    assert call() == 200
    clock.now_fn = lambda: start + 5100
    assert call() == 401


def test_settings_apply_with_redis_too():
    from ux_behavior.wire.attach import _channel_config

    config = _channel_config("only-for-tests-0123456789-abcdefghijklmnop", {"REDIS_URL": "redis://cache"}, max_cap_age=1800)
    assert (config.max_cap_age, config.environment) == (1800, "production")


def test_two_stores_in_the_environment_are_refused(env, monkeypatch, tmp_path):
    monkeypatch.setenv("REDIS_URL", "redis://cache")
    monkeypatch.setenv("UX_CHANNEL_SECRET", "only-for-tests-0123456789-abcdefghijklmnop")
    monkeypatch.setenv("UX_CHANNEL_STATE_FILE", str(tmp_path / "state.sqlite"))
    app = Behavior.boot(strict_attach=True)
    with pytest.raises(ValueError, match="REDIS_URL and UX_CHANNEL_STATE_FILE"):
        app.attach(fastapi.FastAPI())


# Without strict_attach a failed boot returns None; a wrong setting raises there too.
@pytest.mark.parametrize(
    ("setting", "error"),
    [
        ({"rate_limit": 600}, TypeError),
        ({"allow_memory_stores": True}, TypeError),
        ({"redis_url": "redis://other"}, TypeError),
        ({"webrtc_use_redis": False}, TypeError),
        ({"environment": "development"}, TypeError),
        ({"previous_secrets": ("old",)}, TypeError),
        ({"session_ttl_s": -1}, ValueError),
        # ChannelConfig takes it; Channel(...) does not.
        ({"rate_limit_per_minute": "600"}, TypeError),
    ],
    ids=lambda value: next(iter(value)) if isinstance(value, dict) else "",
)
def test_a_wrong_setting_raises(env, setting, error):
    app = Behavior.boot()
    name = next(iter(setting))
    with pytest.raises(error, match=None if name == "rate_limit_per_minute" else name):
        app.attach(fastapi.FastAPI(), **setting)
    assert app.attach(fastapi.FastAPI()) is not None  # nothing was half attached


def test_a_setting_only_production_refuses_raises_there(env):
    app, setting = Behavior.boot(), {"push_open": True}
    if env == "dev":
        assert app.attach(fastapi.FastAPI(), **setting).config.push_open
    else:
        with pytest.raises(ValueError, match="push_open"):
            app.attach(fastapi.FastAPI(), **setting)


def test_a_second_attach_cannot_change_a_setting(env):
    app, asgi = Behavior.boot(), fastapi.FastAPI()
    channel = app.attach(asgi, max_cap_age=1800)
    assert app.attach(asgi) is app.attach(asgi, max_cap_age=1800) is channel
    with pytest.raises(ValueError, match="max_cap_age"):
        app.attach(asgi, max_cap_age=60, region=str)
    assert app._region_render is None  # a refused call changes nothing


def test_the_settings_attach_keeps_are_names_of_channel_config():
    from ux_behavior.wire import OWN_SETTINGS

    assert OWN_SETTINGS <= {f.name for f in fields(ux_channel.ChannelConfig)}
