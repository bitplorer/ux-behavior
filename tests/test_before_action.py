"""``_before_action`` runs before every action of a component, however it starts."""
import asyncio
from dataclasses import dataclass

import pytest

from ux_behavior import AuthorityError, Behavior, Component, RefState, ValidationError, action, follow_up
from ux_valio import StringValidator


class Desk(Component):
    open = False
    ran = RefState(0)

    def _before_action(self):
        if not Desk.open:
            raise AuthorityError("closed")

    def render(self):
        return "<div id='desk'></div>"

    @action
    def write(self):
        self.ran += 1

    @action
    async def later(self):
        self.ran += 1


class Hall(Component):
    def render(self):
        return "<div id='hall'></div>"

    @action
    def through(self):
        self._behavior.get("desk").write()

    @action
    def then(self):
        follow_up("written", "desk.write")


WAYS = {
    "dispatch": lambda app: app.dispatch("desk.write"),
    "async action": lambda app: asyncio.run(app.async_dispatch("desk.later")),
    "sync action, async": lambda app: asyncio.run(app.async_dispatch("desk.write")),
    "verified": lambda app: app.dispatch_verified("desk.write", {}),
    "another action": lambda app: app.dispatch("hall.through"),
    "a follow-up": lambda app: (app.dispatch("hall.then"), app.emit("written")),
    "a call": lambda app: app.get("desk").write(),
}


@pytest.mark.parametrize("way", WAYS)
def test_it_refuses_the_action_and_lets_it_run(way, monkeypatch):
    app = Behavior.boot()
    app.add(Desk)
    app.add(Hall)
    with pytest.raises(AuthorityError, match="closed"):
        WAYS[way](app)
    assert app.get("desk").ran == 0
    monkeypatch.setattr(Desk, "open", True)
    WAYS[way](app)
    assert app.get("desk").ran == 1


@pytest.mark.parametrize("values", [{"count": "many"}, {"count": 1, "mail": "x"}, {}, {"count": 1, "note": "too long"}])
def test_who_may_call_comes_before_what_they_sent(values, monkeypatch):
    read = []

    @dataclass
    class Note:
        note: str = StringValidator(max_length=3)

        @note.pre_validate
        def seen(self, value):
            read.append(value)
            return value

    class Safe(Desk):
        @action
        def add(self, count: int, form: Note): ...

        @action
        async def add_later(self, count: int, form: Note): ...

    app = Behavior.boot()
    app.add(Safe)
    app.diagnostics.events.clear()  # without ux-channel the start leaves a note
    for call in (
        lambda: app.dispatch("safe.add", **values),
        lambda: asyncio.run(app.async_dispatch("safe.add_later", **values)),
    ):
        with pytest.raises(AuthorityError, match="closed"):
            call()
        assert read == [] and not app.diagnostics.events
        monkeypatch.setattr(Desk, "open", True)
        with pytest.raises(ValidationError):
            call()
        assert bool(read) is ("note" in values)
        monkeypatch.undo()
        read.clear()
        app.diagnostics.events.clear()
