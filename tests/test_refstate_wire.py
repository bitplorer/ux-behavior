"""What the client reads when an action refuses: a RefState write, or the posted values."""
from __future__ import annotations

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")

from fastapi import FastAPI

from ux_behavior import AuthorityError, Behavior, Component, MorphState, RefState, ValidationError, action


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

    @action(caps=())
    def sign_in(self, email: str = ""):
        raise ValidationError("Check the fields", fields={"email": "No account"})


def _attached():
    app = Behavior.boot(title="Refused")
    app.add(Login)
    app.region(lambda: "<div id='app.root'>ok</div>", uid="app.root")
    return app, app.attach(FastAPI(), secret="only-for-tests-0123456789-abcdefghijklmnop")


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
async def test_page_get_paints_the_refstate_seed_after_the_visitor_wrote():
    """Contract (docs/reference/STATE.md): a fresh page GET shows the seed."""
    from ux_channel.host.ssr_state import reading_as

    app, ch = _attached()
    login = app.get("login")
    r = await _dispatch(ch, {"ux_action": "login.type_pw", "pw": "alice-pw"}, sub="alice")
    assert r.ok, r
    with reading_as("alice"):  # how ux-compose binds a page GET's visitor
        assert login.password == ""
        with pytest.raises(AuthorityError):
            login.password = "forged"  # reading_as is not a verified Cap
    assert "password" not in vars(login)
    # the value is still there for alice's next action in this process
    assert app._refs.bag("alice")["login.password"] == "alice-pw"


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
@pytest.mark.parametrize("typed, message, fields", [
    ({"email": "a@b.co"}, "Check the fields", {"email": ["No account"]}),
    ({"email": 5}, "invalid action arguments", {"email": ["expected str, got int"]}),
    ({"is_admin": "1"}, "got an unexpected keyword argument 'is_admin'", {}),
])
async def test_refused_values_are_a_failed_result_with_their_fields(typed, message, fields):
    app, ch = _attached()
    result = await _dispatch(ch, {"ux_action": "login.sign_in", **typed})
    assert (result.ok, result.error.code, result.meta["http_status"]) == (False, "validation", 422)
    assert (result.error.message, result.error.fields or {}) == (message, fields)
    codes = app.diagnostics.summary()["codes"]
    assert "VALIDATION_FAILED" in codes and "DISPATCH_FAILED" not in codes


@pytest.mark.asyncio
async def test_missing_plane_backend_is_internal_not_unauthorized(monkeypatch):
    app, ch = _attached()
    monkeypatch.setattr(app.state, "backend", lambda plane: None)  # misconfigured host
    result = await _dispatch(ch, {"ux_action": "login.set_mode", "mode": "signup"})
    assert result.ok is False
    assert result.error.code == "internal", result
    assert result.meta["http_status"] != 401
    assert "PLANE_NO_BACKEND" in app.diagnostics.summary()["codes"]
