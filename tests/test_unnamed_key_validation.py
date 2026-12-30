"""An unnamed posted key on an action with no ``**kwargs`` is a validation error.

The action does not run. ``is_admin`` and ``role`` never become attributes.
"""

from __future__ import annotations

import pytest

from ux_behavior import Behavior, Component, RefState, ValidationError, action


class Login(Component):
    id = "login"
    seen = RefState(None)

    def render(self):
        return "<form id='login'></form>"

    @action(caps=())
    def submit(self, email: str = "", password: str = ""):
        self.seen = (email, password)
        return []


def _app() -> Behavior:
    app = Behavior.boot()
    app.add(Login)
    return app


def test_unnamed_key_without_kwargs_is_a_validation_error():
    app = _app()
    with pytest.raises(ValidationError, match="unexpected keyword"):
        app.dispatch(
            "login.submit",
            email="ada@atelier.test",
            password="password12",
            is_admin=True,
            role="admin",
        )
    assert app.get("login").seen is None
    assert "VALIDATION_FAILED" in app.diagnostics.summary()["codes"]


async def test_async_unnamed_key_without_kwargs_is_a_validation_error():
    app = _app()
    with pytest.raises(ValidationError, match="unexpected keyword.*is_admin"):
        await app.async_dispatch(
            "login.submit",
            email="ada@atelier.test",
            is_admin=True,
        )
    assert app.get("login").seen is None
