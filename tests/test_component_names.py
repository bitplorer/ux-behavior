"""A state field or action is never replaced silently by another definition."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Protocol

import pytest

from ux_behavior import Behavior, Component, MorphState, RefState, action


def test_a_field_and_an_action_with_one_name_are_refused():
    with pytest.raises(TypeError, match=r"Modal: 'open' is defined twice, as state field and as action"):

        class Modal(Component):
            open = MorphState(False)

            @action(caps=())
            def open(self):
                self.open = True

    with pytest.raises(TypeError, match=r"'open' is defined twice, as action and as state field"):

        class Drawer(Component):
            @action(caps=())
            def open(self):
                return None

            open = RefState(False)


def test_a_field_or_action_defined_twice_is_refused():
    with pytest.raises(TypeError, match="'save' is defined twice, as action and as action"):

        class Form(Component):
            @action(caps=("form.write",))
            def save(self):
                return None

            @action(caps=())
            def save(self):
                return None

    with pytest.raises(TypeError, match="'total' is defined twice, as state field and as plain property"):

        class Cart(Component):
            total = MorphState(0)

            @property
            def total(self):
                return 1

    with pytest.raises(TypeError, match="'save' is defined twice, as action and as plain function"):

        class Plain(Component):
            @action(caps=())
            def save(self):
                return None

            def save(self):
                return None

    with pytest.raises(TypeError, match="'load' is defined twice, as plain function and as action"):

        class Loads(Component):
            def load(self):
                return None

            @action(caps=())
            def load(self):
                return None


@pytest.mark.parametrize("name", ["id", "render", "bind_behavior"])
def test_the_names_of_the_base_are_reserved(name):
    with pytest.raises(TypeError, match=f"{name!r} is defined twice"):
        type(Component)("Bad", (Component,), {name: action(caps=())(lambda self: None)})
    with pytest.raises(TypeError, match=f"{name!r} is defined twice"):
        type(Component)("Bad", (Component,), {name: MorphState("")})


class Dialog:
    """A plain mixin."""

    open = MorphState(False)


class Opens:
    @action(caps=())
    def open(self):
        return None


def test_a_clash_with_a_base_or_mixin_is_refused():
    with pytest.raises(TypeError, match="Mixed: 'open' is defined twice"):

        class Mixed(Dialog, Component):
            @action(caps=())
            def open(self):
                return None

    with pytest.raises(TypeError, match="Both: 'open' is defined twice"):

        class Both(Dialog, Opens, Component):
            pass

    with pytest.raises(TypeError, match="Pinned: 'open' is defined twice"):

        class Pinned(Dialog, Component):
            open = True  # one value for every visitor

    with pytest.raises(TypeError, match="NotAnAction: 'open' is defined twice"):

        class NotAnAction(Opens, Component):
            def open(self):  # forgot @action
                return None


def test_overrides_on_purpose_keep_working():
    class Base(Component):
        limit = 3
        mode = MorphState("a")
        note = MorphState("")

        def render(self):
            return f"{self.mode}{self.limit}"

        def hook(self):
            return None

        @action(caps=())
        def save(self):
            self.mode = "saved"

        @action(caps=())
        def reset(self):
            return None

    class Child(Base):
        id = "child"
        mode = MorphState("b")
        limit = MorphState(5)
        reset = None

        @property
        def note(self):
            return "fixed"

        @action(caps=())
        def hook(self):
            return None

        @action(caps=())
        def save(self):
            super().save()
            self.mode += "!"

        def plain(self):
            return None

        plain = action(caps=())(plain)

    class Again(Child):
        @action(caps=())
        def reset(self):
            return None

        note = MorphState("")

    app = Behavior.boot()
    app.add(Again)
    assert "again.reset" in app.actions("again")
    child = app.add(Child)
    assert app.actions("child") == ["child.hook", "child.plain", "child.save"]
    app.dispatch("child.save")
    assert (child.mode, child.limit, child.note) == ("saved!", 5, "fixed")


def test_a_component_can_inherit_an_abc_and_a_protocol():
    class Priced(Protocol):
        def price(self) -> int: ...

    class Host(ABC):
        @abstractmethod
        def rows(self): ...

    class Table(Component, Priced, Host):
        def price(self) -> int:
            return 1

        def rows(self):
            return []

    assert Table().price() == 1

    class Unfinished(Component, Host):
        pass

    with pytest.raises(TypeError, match="abstract"):
        Unfinished()


def test_an_action_cannot_be_assigned_on_the_shared_instance():
    class Menu(Component):
        @action(caps=())
        def open(self):
            self.open = True

    app = Behavior.boot()
    app.add(Menu)
    for _ in range(2):
        with pytest.raises(AttributeError, match="Menu.open is an action and cannot be assigned"):
            app.dispatch("menu.open")
