"""An id names one component, and a button names the component that answers."""

from __future__ import annotations

import pytest

from ux_behavior import Behavior, Component, action, bind


class Box(Component):
    id = "box"

    def render(self):
        return ""

    @action
    def ask(self, key: str = ""):
        return None


class Other(Box):
    id = "box"


@pytest.mark.parametrize("second", [Box, Other, Box()], ids=["class", "another class", "object"])
def test_an_id_that_is_taken_is_refused_and_the_first_stays(second):
    app = Behavior.boot()
    first = app.add(Box)
    with pytest.raises(ValueError, match="two components have the id 'box': Box and .*another id"):
        app.add(second)
    assert app.get("box") is first


def test_the_same_object_can_be_added_again():
    app = Behavior.boot()
    box = app.add(Box())
    assert app.add(box) is box


def test_two_of_a_kind_have_an_id_each_and_a_button_reaches_its_own():
    app = Behavior.boot()
    one, two = Box(), Box()
    two.id = "second"
    app.add(one), app.add(two)
    assert bind(one.ask, key="a")["data-ux-action"] == "box.ask"
    assert bind(two.ask, key="a")["data-ux-action"] == "second.ask"


@pytest.mark.parametrize("attrs", [lambda: bind(Box.ask, key="a"), lambda: Box.ask.ui(key="a")], ids=["bind", "ui"])
def test_the_action_of_a_class_is_refused(attrs):
    with pytest.raises(TypeError, match=r"Box\.ask is the action of a class.*bind\(x\.ask\)"):
        attrs()
