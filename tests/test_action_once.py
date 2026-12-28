"""``@action(once=True)``: each Cap that control() mints for the action works one time."""

from __future__ import annotations

import asyncio
import json

import pytest

pytest.importorskip("ux_channel")
pytest.importorskip("fastapi")

from fastapi import FastAPI
from ux_channel import Intent

from ux_behavior import Behavior, Component, ValidationError, action


class Order(Component):
    id = "order"
    placed = 0

    def render(self) -> str:
        return "<p id='order'></p>"

    @action(once=True)
    def place(self):
        type(self).placed += 1

    @action(once=True)
    def pay(self, amount: str = ""):
        if amount == "0":
            raise ValidationError("Check the amount", fields={"amount": "At least 1"})
        type(self).placed += 1

    @action(caps=())
    def look(self):
        return None


def test_the_mark_is_on_the_action():
    assert Order.place._ux_behavior_once is True
    assert Order().place._ux_behavior_once is True
    assert Order().look._ux_behavior_once is False


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setattr(Order, "placed", 0)
    app = Behavior.boot()
    app.add(Order)
    app.region(lambda: "<div></div>", uid="app.root")
    app.attach(FastAPI(), secret="only-for-tests-0123456789-abcdefghijklmnop")
    app.strict_control = True
    return app


def _send(app, attrs, **form):
    attrs = {name.replace("-", "_"): value for name, value in attrs.items()}
    return asyncio.run(app._wire.registry.async_dispatch(Intent(
        action=attrs["data_channel_action"],
        args=json.loads(attrs["data_channel_args"]),
        cap=attrs["data_channel_cap"],
        form=form,
    )))


@pytest.mark.parametrize("by", ["name", "method"])
def test_a_cap_of_a_once_action_works_one_time(app, by):
    attrs = app.control("order.place" if by == "name" else app.get("order").place)
    assert _send(app, attrs).ok
    assert not _send(app, attrs).ok
    assert Order.placed == 1


def test_refused_values_bring_a_new_cap_for_one_corrected_call(app):
    attrs = {name.replace("-", "_"): value for name, value in app.control("order.pay").items()}
    refused = _send(app, attrs, amount="0")
    assert refused.error.message == "Check the amount"
    attrs["data_channel_cap"] = refused.meta["once_cap"]
    assert [_send(app, attrs, amount="5").ok for _ in range(2)] == [True, False]
    assert Order.placed == 1


def test_other_caps_stay_reusable(app):
    attrs = app.control("order.look")
    assert _send(app, attrs).ok and _send(app, attrs).ok


def test_a_cap_minted_before_the_component_is_added_works_one_time(monkeypatch):
    monkeypatch.setattr(Order, "placed", 0)
    app = Behavior.boot()
    app.region(lambda: "<div></div>", uid="app.root")
    app.attach(FastAPI(), secret="only-for-tests-0123456789-abcdefghijklmnop")
    attrs = app.control("order.place")
    app.add(Order)
    assert [_send(app, attrs).ok for _ in range(3)] == [True, False, False]
    assert Order.placed == 1
