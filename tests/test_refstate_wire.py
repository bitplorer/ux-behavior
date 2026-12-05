"""A refused RefState write reaches the client as unauthorized, no field name."""
from __future__ import annotations

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")

from fastapi import FastAPI

from ux_behavior import AuthorityError, Behavior, Component, MorphState, RefState, action


class Login(Component):
    id = "login"
    password = RefState("")
    mode = MorphState("signin")

    def render(self):
        return "<div id='login'></div>"

    @action(caps=())
    def type_pw(self, pw: str = ""):
        self.password = pw
        return []

    @action(caps=())
    def set_mode(self, mode: str = "signup"):
        self.mode = mode
        return []


def _attached():
    app = Behavior.boot(title="Refused")
    app.add(Login)
    app.region(lambda: "<div id='app.root'>ok</div>", uid="app.root")
    return app, app.attach(FastAPI(), secret="s" * 40)


async def _dispatch(ch, args, sub=None):
    from ux_channel import Principal
    from ux_channel.protocol.types import Intent

    if sub is None:
        cap = ch.mint("ux_behavior.dispatch", args)  # what app.control() mints: no sub=
    else:
        ch.registry.auth_resolver = lambda request: Principal(id=sub)
        cap = ch.mint("ux_behavior.dispatch", args, sub=sub)
    return await ch.registry.async_dispatch(
        Intent(action="ux_behavior.dispatch", args=args, cap=cap)
    )


@pytest.mark.asyncio
async def test_page_get_reads_the_visitors_own_refstate():
    from ux_channel.host.ssr_state import reading_as

    app, ch = _attached()
    login = app.get("login")
    for who in ("alice", "bob"):
        r = await _dispatch(ch, {"ux_action": "login.type_pw", "pw": f"{who}-pw"}, sub=who)
        assert r.ok, r
    with reading_as("alice"):  # a page GET: no verified Cap
        assert login.password == "alice-pw"
    with reading_as("bob"):
        assert login.password == "bob-pw"
    assert login.password == ""  # no visitor: the seed


@pytest.mark.asyncio
async def test_known_limit_page_get_in_another_process_paints_the_seed():
    """Known limit (docs/reference/STATE.md): RefState bags are process memory.

    Under ux-compose serve dev the action runs in the channel process and the
    page GET in the ui process; each Behavior here stands for one of them.
    """
    from ux_channel.host.ssr_state import reading_as

    channel_app, ch = _attached()
    ui_app, _ = _attached()
    r = await _dispatch(ch, {"ux_action": "login.type_pw", "pw": "alice-pw"}, sub="alice")
    assert r.ok, r
    with reading_as("alice"):
        assert channel_app.get("login").password == "alice-pw"
        assert ui_app.get("login").password == ""  # the seed, not alice's value


@pytest.mark.asyncio
async def test_reading_as_cannot_write_refstate():
    from ux_channel.host.ssr_state import reading_as

    app, ch = _attached()
    login = app.get("login")
    r = await _dispatch(ch, {"ux_action": "login.type_pw", "pw": "alice-pw"}, sub="alice")
    assert r.ok, r
    with reading_as("alice"):
        assert login.password == "alice-pw"
        with pytest.raises(AuthorityError):
            login.password = "forged"  # reading_as is not a verified Cap
        assert login.password == "alice-pw"
    assert "password" not in vars(login)


@pytest.mark.asyncio
async def test_no_subject_ref_write_is_unauthorized_without_field_name():
    app, ch = _attached()
    result = await _dispatch(ch, {"ux_action": "login.type_pw", "pw": "hunter2"})
    assert result.ok is False
    assert result.error.code == "unauthorized", result
    assert result.error.message == "not authorized"
    assert result.meta["http_status"] == 401
    assert "password" not in repr(result)
    assert "hunter2" not in repr(result)
    assert "password" not in vars(app.get("login"))


@pytest.mark.asyncio
async def test_missing_plane_backend_is_internal_not_unauthorized(monkeypatch):
    app, ch = _attached()
    monkeypatch.setattr(app.state, "backend", lambda plane: None)  # misconfigured host
    result = await _dispatch(ch, {"ux_action": "login.set_mode", "mode": "signup"})
    assert result.ok is False
    assert result.error.code == "internal", result
    assert result.meta["http_status"] != 401
    assert "PLANE_NO_BACKEND" in app.diagnostics.summary()["codes"]
