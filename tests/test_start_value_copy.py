"""A start value is copied, so what one visitor changes in place never reaches the next one."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from test_channel_planes import _install_fake_channel
from ux_behavior import Behavior, Component, DictBackend, KeepState, MorphState, PrefState, RefState, UiState
from ux_behavior.wire.channel_planes import try_install_channel_planes

KINDS = {
    "session": UiState,
    "client": PrefState,
    "store": KeepState,
    "ref": RefState,
    "shared": lambda value: MorphState(value, shared=True),
}


def _page(kind: str, given: str) -> type[Component]:
    """A component whose field starts with a list in a dict, from the class or from its constructor."""

    class Page(Component):
        id = "page"
        found = KINDS[kind]({"rows": ["oak"]} if given == "class" else None)

        def __init__(self) -> None:
            super().__init__()
            if given == "constructor":
                self.found = {"rows": ["oak"]}

    return Page


@pytest.mark.parametrize("given", ["class", "constructor"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_next_visitor_gets_the_start_value(kind, given, monkeypatch):
    as_visitor = _install_fake_channel(monkeypatch)
    app = Behavior()
    app.state.use("session", DictBackend())
    try_install_channel_planes(app, SimpleNamespace(state={}))
    page = app.add(_page(kind, given))

    as_visitor("ann")
    page.found["rows"].append("of Ann")
    as_visitor("bob")
    assert page.found == {"rows": ["oak"]}
    page.found["rows"].append("of Bob")
    as_visitor(None)  # a page that is loaded
    assert page.found == {"rows": ["oak"]}


@pytest.mark.parametrize("given", ["class", "constructor"])
@pytest.mark.parametrize("kind", [kind for kind in KINDS if kind != "ref"])  # that one is for the whole app here
def test_without_a_channel_the_next_page_gets_the_start_value(kind, given):
    page = Behavior().add(_page(kind, given))
    page.found["rows"].append("of the first page")
    assert page.found == {"rows": ["oak"]}

@pytest.mark.parametrize("bound", [False, True], ids=["no app", "no channel"])
@pytest.mark.parametrize("kind", KINDS)
def test_the_class_keeps_its_start_value(kind, bound):
    cls = _page(kind, "class")
    for _ in range(2):  # the second one is the next app, or the next page that makes its own
        page = Behavior().add(cls) if bound else cls()
        assert page.found == {"rows": ["oak"]}
        page.found["rows"].append("changed")


def test_a_constructor_may_change_a_start_value_in_place():
    class Page(Component):
        id = "page"
        rows = UiState([])

        def __init__(self) -> None:
            super().__init__()
            self.rows.append("oak")

    app = Behavior()
    assert (app.add(Page).rows, Page().rows) == (["oak"], ["oak"])
