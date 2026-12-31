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
    async def run_async(self, change: str = "n"):
        if change:
            setattr(self, change, 1)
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


@pytest.mark.parametrize("answer", [None, notify("Saved")], ids=["none", "notice"])
def test_a_ref_state_alone_is_not_painted(answer):
    assert _pairs(_box(answer).dispatch("box.run", change="seen")) == _pairs([answer] if answer else [])


@pytest.mark.parametrize("answer", [None, notify("Saved")], ids=["none", "notice"])
def test_no_changed_state_is_painted_as_the_app_may_have_new_data(answer):
    paint = [("ui.dom", "morph")]
    told = _pairs([answer] if answer else [])
    assert _pairs(_box(answer).dispatch("box.run", change="")) == paint + told
    assert _pairs(asyncio.run(_box(answer).async_dispatch("box.run_async", change=""))) == paint + told


@pytest.mark.parametrize(("change", "painted"), [("", False), ("n", True)])
def test_one_that_an_action_cannot_paint_asks_for_it_only_with_a_changed_state(monkeypatch, change, painted):
    app = _box(None)
    monkeypatch.setattr(type(app.get("box")), "paints_after_action", lambda self: False)
    assert bool(app.dispatch("box.run", change=change)) is painted


def test_a_component_without_a_render_has_nothing_to_paint():
    class Job(Component):
        @action(caps=())
        def run(self):
            pass

    app = Behavior("job")
    app.add(Job)
    assert app.dispatch("job.run") == []


@pytest.mark.parametrize(
    "answer",
    [[], [go("/cart")], [go("/cart"), notify("Saved")], [update("box", "<p id='box'>own</p>"), notify("Saved")]],
    ids=["nothing", "go", "go and a notice", "an own update"],
)
def test_any_other_answer_is_sent_as_it_is(answer):
    assert _box(answer).dispatch("box.run") == answer
