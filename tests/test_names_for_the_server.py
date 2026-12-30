"""Through attach(): ``ctx``, ``principal`` and names that start with ``_`` are for the server, not for the visitor."""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from ux_channel import Principal  # noqa: E402

from ux_behavior import Behavior, Component, action  # noqa: E402

JSON = {"content-type": "application/ux-channel+json", "accept": "application/ux-channel+json", "x-channel": "1"}
SERVER = {"ctx": "zz", "principal": "zz", "_row": 7}
got: list = []


class Card(Component):
    id = "card"

    def render(self):
        return "<p id='card'></p>"

    @action(caps=())
    def save(self, name: str = "", ctx: Any = None, principal: Any = None, _row: int = 0):
        got.append((name, ctx, principal, _row))

    @action(caps=())
    def pack(self, args: dict | None = None):
        got.append(args)


@pytest.fixture
def app():
    got.clear()
    app = Behavior.boot()
    app.add(Card)
    app.region(lambda: "<div></div>", uid="app.root")
    app.asgi = FastAPI()
    app.attach(app.asgi, secret="only-for-tests-0123456789-abcdefghijklmnop")
    app.client = TestClient(app.asgi, base_url="http://localhost", headers={"origin": "http://localhost"})
    return app


def button(app, name="card.save", **signed):
    attrs = {key.replace("_", "-"): value for key, value in app.control(name, **signed).items()}
    return {"action": attrs["data-channel-action"], "args": json.loads(attrs["data-channel-args"]), "cap": attrs["data-channel-cap"]}


def send(app, intent, form):
    answer = app.client.post("/ux-channel/action", json={"v": "1", **intent, "form": form}, headers=JSON)
    assert answer.status_code == 200, answer.text
    return answer


@pytest.mark.parametrize("typed", [SERVER, {"args": SERVER}, {**SERVER, "args": SERVER}], ids=["plain", "packed", "both"])
def test_a_visitor_cannot_fill_what_is_for_the_server(app, typed):
    assert send(app, button(app), {"name": "Ada", **typed}).json()["ok"] is True
    assert got == [("Ada", None, None, 0)]


def test_nor_in_a_batch(app):
    intents = [{"v": "1", **button(app), "form": {"name": "Ada", **typed}} for typed in (SERVER, {"args": SERVER})]
    assert app.client.post("/ux-channel/batch", json={"v": "1", "intents": intents}, headers=JSON).status_code == 200
    assert got == [("Ada", None, None, 0)] * 2


def test_nor_with_a_plain_form_post(app):
    intent = button(app)
    data = {"_ux_action": intent["action"], "_ux_args": json.dumps(intent["args"]), "_ux_cap": intent["cap"], "name": "Ada"}
    app.client.post("/ux-channel/action", data=data | SERVER, follow_redirects=False)
    assert got == [("Ada", None, None, 0)]


def test_what_the_author_put_into_the_button_still_arrives(app):
    assert send(app, button(app, _row=5), {"name": "Ada", "_row": 7}).json()["ok"] is True
    assert got == [("Ada", None, None, 5)]


def test_a_dict_that_the_action_asks_for_stays_whole(app):
    assert send(app, button(app, "card.pack"), {"args": SERVER}).json()["ok"] is True
    assert got == [SERVER]


def test_nor_when_signed_in(app):
    app._wire.registry.auth_resolver = lambda request: Principal(id="ada")
    assert send(app, button(app), {"name": "Ada", **SERVER, "args": SERVER}).json()["ok"] is True
    assert got == [("Ada", None, None, 0)]
