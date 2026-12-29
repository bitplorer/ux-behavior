"""A notice says nothing about the page: what an action changed is painted next to it."""

from __future__ import annotations

import asyncio

import pytest

from ux_behavior import Behavior, Component, MorphState, RefState, action, go, notify, update


class Box(Component):
    id = "box"
    n = MorphState(0)
    seen = RefState(0)

    def render(self):
        return f"<p id='box'>{self.n}</p>"

    @action
    def run(self, change: str = "n"):
        if change:
            setattr(self, change, 1)
        return self.answer

    @action
    async def run_async(self):
        self.n = 1
        return self.answer


def _box(answer):
    app = Behavior.boot()
    app.add(Box).answer = answer
    return app


def _pairs(ops):
    return [op.pair for op in ops]


@pytest.mark.parametrize("answer", [notify("Saved"), [notify("Saved"), notify("Sent")]], ids=["one", "two"])
def test_a_changed_state_is_painted_with_the_notice(answer):
    notices = answer if isinstance(answer, list) else [answer]
    paint = [("ui.dom", "morph")]
    ops = _box(answer).dispatch("box.run")
    assert _pairs(ops) == paint + _pairs(notices) and ">1<" in str(ops[0].payload)
    assert _pairs(asyncio.run(_box(answer).async_dispatch("box.run_async"))) == paint + _pairs(notices)


@pytest.mark.parametrize("change", ["", "seen"])
def test_nothing_to_show_is_not_painted(change):
    assert _pairs(_box(notify("Saved")).dispatch("box.run", change=change)) == [("log", "append")]


@pytest.mark.parametrize(
    "answer",
    [[], [go("/cart")], [go("/cart"), notify("Saved")], [update("box", "<p id='box'>own</p>"), notify("Saved")]],
    ids=["nothing", "go", "go and a notice", "an own update"],
)
def test_any_other_answer_is_sent_as_it_is(answer):
    assert _box(answer).dispatch("box.run") == answer
