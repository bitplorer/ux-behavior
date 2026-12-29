"""An action writes state fields, by assignment. Anything else would be everybody's, or lost."""

from __future__ import annotations

import asyncio
import copy
import functools
import json
import threading

import pytest

from ux_behavior import Behavior, Component, MorphState, RefState, action


class Cart(Component):
    id = "cart"
    SIZES = ["s", "m"]
    lines = MorphState([])
    counts = MorphState({"oak": [1]})
    rows = MorphState([{"id": "a", "qty": 1}])
    pairs = MorphState(({"qty": 1},))
    board = RefState([], shared=True)
    scratch = RefState([])
    typed = MorphState([], type=list)
    _full = MorphState(False)

    def __init__(self):
        super().__init__()
        self.label = "Cart"

    def render(self):
        return ""

    @property
    def full(self):
        return self._full

    @full.setter
    def full(self, value):
        self._full = value

    @action(caps=())
    def run(self):
        return self.do(self)

    @action(caps=())
    async def run_async(self):
        return await self.do(self)


def _run(do, *, also=()):
    app = Behavior.boot()
    cart = Cart()
    cart.do = do  # code at the start of the app may assign
    app.add(cart)
    for other in also:
        app.add(other)
    app.dispatch("cart.run")
    return cart


@pytest.mark.parametrize("name", ["last", "label", "_private", "SIZES"])
def test_an_action_cannot_assign_what_is_not_a_state_field(name):
    with pytest.raises(AttributeError, match=rf"Cart\.{name} is not a state field \(check the spelling\).*MorphState\(\.\.\.\)"):
        _run(lambda self: setattr(self, name, "ann"))


def test_an_action_cannot_delete_it_either_nor_write_a_slot():
    class Slotted(Cart):
        id = "cart"
        __slots__ = ("last",)

    with pytest.raises(AttributeError, match="Cart.label is not a state field"):
        _run(lambda self: delattr(self, "label"))
    app = Behavior.boot()
    cart = Slotted()
    cart.do = lambda self: setattr(self, "last", "ann")
    app.add(cart)
    with pytest.raises(AttributeError, match="Slotted.last is not a state field"):
        app.dispatch("cart.run")


def test_nor_on_another_component():
    class Other(Component):
        id = "other"

        def render(self):
            return ""

    other = Other()
    with pytest.raises(AttributeError, match="Other.last"):
        _run(lambda self: setattr(other, "last", "ann"), also=[other])
    other.last = "at the start"


def test_a_property_a_new_component_and_a_copy_are_free():
    made = []

    def do(self):
        self.full = True
        new = Cart()
        new.label = "mine"
        new.scratch = self.lines
        assert type(new.scratch) is list
        paint = copy.copy(self)
        paint.label = "for this paint"
        assert type(paint.lines) is list
        made.append((new, paint))

    cart = _run(do)
    assert cart.full is True and cart.label == "Cart"


def test_an_async_action_and_a_task_that_it_starts_are_held_to_it():
    seen = []

    async def later(self):
        try:
            self.last = "ann"
        except AttributeError:
            seen.append("task")

    async def do(self):
        await asyncio.create_task(later(self))
        self.last = "ann"

    app = Behavior.boot()
    cart = Cart()
    cart.do = do
    app.add(cart)
    with pytest.raises(AttributeError, match="Cart.last"):
        asyncio.run(app.async_dispatch("cart.run_async"))
    assert seen == ["task"]
    cart.last = "after the action"


def test_an_action_does_not_hold_up_code_outside_of_it():
    inside, go_on = threading.Event(), threading.Event()

    def do(self):
        inside.set()
        assert go_on.wait(30)

    app = Behavior.boot()
    cart = Cart()
    cart.do = do
    app.add(cart)
    running = threading.Thread(target=app.dispatch, args=("cart.run",))
    running.start()
    assert inside.wait(30)
    cart.label = "from a timer"
    go_on.set()
    running.join()
    assert cart.label == "from a timer"


IN_PLACE = {
    "append": lambda self: self.lines.append("x"),
    "extend": lambda self: self.lines.extend(["x"]),
    "insert": lambda self: self.lines.insert(0, "x"),
    "remove": lambda self: self.lines.remove("x"),
    "pop": lambda self: self.lines.pop(),
    "clear": lambda self: self.lines.clear(),
    "sort": lambda self: self.lines.sort(),
    "reverse": lambda self: self.lines.reverse(),
    "__setitem__": lambda self: self.lines.__setitem__(slice(0), ["x"]),
    "__delitem__": lambda self: self.lines.__delitem__(slice(0)),
    "__imul__": lambda self: self.lines.__imul__(2),
    "shared list": lambda self: self.board.append("x"),
    "dict set": lambda self: self.counts.__setitem__("elm", 1),
    "dict update": lambda self: self.counts.update(elm=1),
    "dict pop": lambda self: self.counts.pop("oak"),
    "dict popitem": lambda self: self.counts.popitem(),
    "dict clear": lambda self: self.counts.clear(),
    "dict setdefault": lambda self: self.counts.setdefault("elm", 1),
    "dict del": lambda self: self.counts.__delitem__("oak"),
}
INSIDE = {
    "a list in a dict": lambda self: self.counts["oak"].append(2),
    "a dict in a list": lambda self: self.rows[0].update(qty=2),
    "a dict in a copied list": lambda self: list(self.rows)[0].update(qty=2),
    "a dict in a tuple": lambda self: self.pairs[0].update(qty=2),
}


@pytest.mark.parametrize("do", IN_PLACE.values(), ids=IN_PLACE)
def test_a_change_in_place_raises_with_the_line_to_write(do):
    with pytest.raises(RuntimeError, match=r"Cart\.(\w+) is changed in place, which is not kept\. Assign a new one: self\.\1 = "):
        _run(do)


@pytest.mark.parametrize("do", INSIDE.values(), ids=INSIDE)
def test_a_change_inside_of_a_value_says_how_to_copy_all_of_it(do):
    with pytest.raises(RuntimeError, match=r"Copy it.* (\w+) = copy\.deepcopy\(self\.\1\); \.\.\.; self\.\1 = \1$"):
        _run(do)


def test_every_way_that_makes_a_new_value_works():
    def do(self):
        self.lines += ["b", "a"]
        self.lines = [*self.lines, "c"]
        self.counts |= {"elm": 1}
        self.counts = {**self.counts, "oak": [*self.counts["oak"], 2]}
        self.typed = self.lines
        rows = copy.deepcopy(self.rows)
        rows[0]["qty"] = 2
        self.rows = rows
        own = list(self.lines)
        own.sort()
        assert sorted(self.lines) == own == ["a", "b", "c"]
        for again in (self.lines.copy(), copy.copy(self.lines), copy.deepcopy(self.counts)["oak"]):
            again.append("x")
        assert json.dumps(self.counts) == '{"oak": [1, 2], "elm": 1}'
        self.scratch = ["kept"]
        self.scratch.append("in this process")

    cart = _run(do)
    assert cart.lines == cart.typed == ["b", "a", "c"]
    assert cart.rows == [{"id": "a", "qty": 2}]
    assert cart.scratch == ["kept", "in this process"]
    kept = [cart.lines, cart.typed, cart.counts, cart.counts["oak"]]
    assert {type(value) for value in kept} == {list, dict}  # what is stored is ordinary


def test_a_loop_over_a_field_converts_it_once_and_sees_a_new_value():
    def do(self):
        assert self.rows is self.rows
        self.lines = [1]
        assert self.lines == [1] and type(self.lines[0]) is int
        self.lines = [True]
        assert self.lines[0] is True
        self.lines = []
        assert self.lines == []

    _run(do)


def test_a_list_that_a_thread_of_the_action_assigns_is_an_ordinary_one():
    async def do(self):
        lines = self.lines
        await asyncio.get_running_loop().run_in_executor(None, setattr, self, "typed", lines)

    app = Behavior.boot()
    cart = Cart()
    cart.do = do
    app.add(cart)
    asyncio.run(app.async_dispatch("cart.run_async"))
    assert type(cart.typed) is list


def test_a_cached_property_is_refused():
    def go(self):
        return None

    body = {"render": lambda self: "", "go": action(go), "total": functools.cached_property(lambda self: 1)}
    with pytest.raises(TypeError, match=r"Bag\.total is a cached_property.*@property"):
        type(Component)("Bag", (Component,), body)


def test_a_value_is_stored_as_the_object_that_was_given():
    mine = [{"a": (1, [2])}]
    assert _run(lambda self: setattr(self, "scratch", mine)).scratch is mine


@pytest.mark.parametrize("value", [[], {}, set()], ids=["list", "dict", "set"])
def test_a_class_with_actions_takes_no_list_as_an_attribute(value):
    def go(self):
        return None

    body = {"render": lambda self: "", "go": action(go)}
    with pytest.raises(TypeError, match=r"Bag\.items is one \w+ that all visitors share.*MorphState"):
        type(Component)("Bag", (Component,), {**body, "items": value})
    type(Component)("Bag", (Component,), {**body, "ITEMS": value, "_SEAMS": value})
    type(Component)("Plain", (Component,), {"render": lambda self: "", "items": value})
