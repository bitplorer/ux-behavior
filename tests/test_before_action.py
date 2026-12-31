"""``_before_action`` runs before every action of a component, however it starts."""
from __future__ import annotations

import asyncio

import pytest

from ux_behavior import AuthorityError, Behavior, Component, RefState, action, follow_up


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
