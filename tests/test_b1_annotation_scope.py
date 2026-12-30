"""Every argument of an action is checked against the type of its parameter."""

from __future__ import annotations

from typing import Annotated, Any, List, Literal, NewType, Optional, TypedDict

import pytest

from ux_behavior import Behavior, Component, RefState, ValidationError, action

type Alias = list[str]
type Nested = dict[str, Nested]
UserId = NewType("UserId", str)


class Row:
    pass


class Shape(TypedDict):
    n: int


class Box(Component):
    id = "box"
    got = RefState(None)

    def render(self):
        return "<div id='box'></div>"

    @action(caps=())
    def plain(self, x):
        self.got = x

    @action(caps=())
    def anything(self, x: Any):
        self.got = x

    @action(caps=())
    def number(self, x: int):
        self.got = x

    @action(caps=())
    def union(self, x: str | int):
        self.got = x

    @action(caps=())
    def flag(self, x: bool | int):
        self.got = x

    @action(caps=())
    def optional(self, x: Optional[Annotated[str, "a title"]]):
        self.got = x

    @action(caps=())
    def choice(self, x: Literal["a", 1]):
        self.got = x

    @action(caps=())
    def items(self, x: list[str]):
        self.got = x

    @action(caps=())
    def numbers(self, x: list[float]):
        self.got = x

    @action(caps=())
    def old_list(self, x: List):
        self.got = x

    @action(caps=())
    def alias(self, x: Alias):
        self.got = x

    @action(caps=())
    def named(self, x: UserId):
        self.got = x

    @action(caps=())
    def table(self, x: dict[str, list[int]]):
        self.got = x

    @action(caps=())
    def quoted(self, x: list["Row"]):
        self.got = x

    @action(caps=())
    def open_list(self, x: list):
        self.got = x

    @action(caps=())
    def open_dict(self, x: dict | None):
        self.got = x


ROW = Row()
OBJECT = {"k": "v"}


@pytest.mark.parametrize(
    "name, good, bad",
    [
        ("plain", ["t", 1, 1.5, True, None], [OBJECT, ["t"], (), ROW]),
        ("anything", ["t", None], [OBJECT, ["t"]]),
        ("number", [3], ["3", None, True, False, OBJECT]),
        ("union", ["t", 1], [None, 1.5, True, OBJECT, ["t"]]),
        ("flag", [True, False, 1], ["t", 1.5]),
        ("optional", ["t", None], [1, OBJECT, ["t"]]),
        ("choice", ["a", 1], ["b", True, 1.0, OBJECT]),
        ("items", [[], ["t"]], ["t", [1], ["t", OBJECT], OBJECT]),
        ("numbers", [[1, 2.5]], [[True], ["1"], 1]),
        ("old_list", [[OBJECT]], [OBJECT]),
        ("alias", [["t"]], [[OBJECT], "t"]),
        ("named", ["t"], [1, OBJECT]),
        ("table", [{}, {"a": [1]}], [{"a": 1}, {"a": ["1"]}, {"a": [1, True]}, {1: [1]}, []]),
        ("quoted", [[ROW]], [[OBJECT], ROW]),
        ("open_list", [[OBJECT]], [OBJECT, "t"]),
        ("open_dict", [OBJECT, None], [[OBJECT], "t"]),
    ],
)
def test_an_argument_that_does_not_fit_its_type_is_refused(name, good, bad):
    app = Behavior.boot()
    box = app.add(Box)
    for value in good:
        app.dispatch(f"box.{name}", x=value)
        assert box.got is value
    box.got = None
    for value in bad:
        with pytest.raises(ValidationError) as refused:
            app.dispatch(f"box.{name}", x=value)
        assert list(refused.value.fields) == ["x"]
        assert box.got is None


@pytest.mark.parametrize("hint", ["NotDefined", "list[NotDefined]", "tuple[int, int]", "Nested", "'not a type'", "3", "(int, str)", "Shape"])
def test_a_type_that_cannot_be_checked_is_refused_at_the_definition(hint):
    def save(self, n: int, x=None): ...

    save.__annotations__["x"] = hint
    with pytest.raises(TypeError, match="save: the type of 'x' cannot be checked"):
        action(save)
