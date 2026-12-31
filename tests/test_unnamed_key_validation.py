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
    app = Behavior()
    app.add(Login)
    return app


def test_unnamed_key_without_kwargs_is_a_validation_error():
    app = _app()
    with pytest.raises(ValidationError, match="Load the page again"):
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
    with pytest.raises(ValidationError, match="Load the page again"):
        await app.async_dispatch(
            "login.submit",
            email="ada@atelier.test",
            is_admin=True,
        )
    assert app.get("login").seen is None


def test_the_visitor_reads_a_sentence_and_the_log_says_what_was_wrong():
    class Order(Component):
        id = "order"

        @action
        def place(self, count: int, price: float = 1.0, note: str = ""):
            return []

    app = Behavior()
    app.add(Order)

    def refused(**sent):
        with pytest.raises(ValidationError) as caught:
            app.dispatch("order.place", **sent)
        return caught.value, app.diagnostics.events[-1].message

    err, logged = refused(count=1, mail="x")
    assert str(err) == "This did not work. Load the page again."
    assert "order.place: " in logged and "'mail'. It takes: count, price, note" in logged
    err, logged = refused(count="x", price="y", note=3)
    assert err.fields == {"count": "Write a whole number.", "price": "Write a number.", "note": "Check this value."}
    assert "'count': expected int, got str; 'price': expected float, got str" in logged
    err, logged = refused()
    assert err.fields == {"count": "Fill this in."} and "'count' is missing" in logged


def test_an_action_as_text_says_how_to_write_it():
    with pytest.raises(TypeError, match=r"\*\*bind\(self.submit\)"):
        f"<button onclick='{Login().submit}'>"
    assert "submit" in repr(Login().submit)  # logs and tracebacks still show it


@action(caps=())
def refresh_all():
    return []


@pytest.mark.parametrize("taken, says", [(Login.submit, "Login.submit is not text: .*bind(self.submit), or .*bind(x.submit)"),
                                         (refresh_all, "refresh_all is not text: .*bind(refresh_all)$")])
def test_an_action_without_its_component_as_text_says_it_too(taken, says):
    with pytest.raises(TypeError, match=says.replace("(", r"\(").replace(")", r"\)")):
        f"<button onclick='{taken}'>"
    assert taken.__name__ in repr(taken)
