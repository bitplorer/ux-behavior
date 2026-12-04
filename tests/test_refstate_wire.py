"""A refused RefState write reaches the client as unauthorized, no field name."""
from __future__ import annotations

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")

from fastapi import FastAPI

from ux_behavior import Behavior, Component, RefState, action


class Login(Component):
    id = "login"
    password = RefState("")

    def render(self):
        return "<div id='login'></div>"

    @action(caps=())
    def type_pw(self, pw: str = ""):
        self.password = pw
        return []


@pytest.mark.asyncio
async def test_no_subject_ref_write_is_unauthorized_without_field_name():
    from ux_channel.protocol.types import Intent

    app = Behavior.boot(title="Refused")
    app.add(Login)
    app.region(lambda: "<div id='app.root'>ok</div>", uid="app.root")
    ch = app.attach(FastAPI(), secret="s" * 40)
    args = {"ux_action": "login.type_pw", "pw": "hunter2"}
    cap = ch.mint("ux_behavior.dispatch", args)  # what app.control() mints: no sub=
    result = await ch.registry.async_dispatch(
        Intent(action="ux_behavior.dispatch", args=args, cap=cap)
    )
    assert result.ok is False
    assert result.error.code == "unauthorized", result
    assert result.meta["http_status"] == 401
    assert "password" not in repr(result)
    assert "hunter2" not in repr(result)
    assert "password" not in vars(app.get("login"))
