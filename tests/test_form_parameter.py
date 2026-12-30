"""A parameter whose type is a dataclass with ux-valio fields: the caller sends the fields, the action gets the form."""

import gc
import subprocess
import sys
import weakref
from dataclasses import dataclass, make_dataclass
from types import ModuleType
from typing import Any, Union

import pytest

pytest.importorskip("ux_valio")  # CI installs it; ux-behavior does not need it

from ux_behavior import Behavior, Component, ValidationError, action  # noqa: E402
from ux_behavior.validate import action_signature, bind_action_args  # noqa: E402
from ux_valio import BooleanValidator, EmailValidator, FieldError, IntegerValidator, StringValidator  # noqa: E402

got: list = []


@dataclass
class Joining:
    email: str = EmailValidator()
    age: int = IntegerValidator(min_value=18, default=18)
    nick: str | None = StringValidator(max_length=5)


class Letter(Component):
    id = "letter"

    def render(self):
        return ""

    @action(caps=())
    def join(self, form: Joining, source: str = "page"):
        got.append((form, source))

    @action(caps=())
    async def later(self, form: "Joining"):
        got.append(form)


@pytest.fixture
def app():
    got.clear()
    app = Behavior.boot(strict_caps=False)
    app.add(Letter)
    return app


def test_the_action_gets_the_checked_form(app):
    app.dispatch("letter.join", email=" Ada@Example.com ", age=40, source="mail")
    app.dispatch("letter.join", args={"email": "b@example.com"})
    assert got == [(Joining("ada@example.com", 40), "mail"), (Joining("b@example.com"), "page")]


async def test_an_async_action_gets_it_too(app):
    await app.async_dispatch("letter.later", email="b@example.com")
    assert got == [Joining("b@example.com")]


@pytest.mark.parametrize("sent, fields", [
    ({}, {"email"}),
    ({"email": "zz", "age": 3, "nick": "zzzzzz"}, {"email", "age", "nick"}),
    ({"email": ["a@example.com"], "age": "18"}, {"email", "age"}),
    ({"email": "a@example.com", "source": 5}, {"source"}),
    ({"email": "zz", "source": 5}, {"email", "source"}),
])
def test_a_refusal_names_every_field_and_runs_nothing(app, sent, fields):
    with pytest.raises(ValidationError) as caught:
        app.dispatch("letter.join", **sent)
    assert set(caught.value.fields) == fields
    assert "zz" not in str(caught.value.fields)
    assert got == []


@pytest.mark.parametrize("name", ["form", "evil"])
def test_a_name_that_is_no_field_is_refused(app, name):
    with pytest.raises(ValidationError):
        app.dispatch("letter.join", **{"email": "a@example.com", name: {"email": "a@example.com"}})
    assert got == []


def test_a_box_that_is_not_checked_is_false():
    @dataclass
    class Boxes:
        news: bool = BooleanValidator()
        sound: bool = BooleanValidator(default=True)
        terms: bool = BooleanValidator(in_choice=(True,), message="Accept the terms.")
        asked: bool | None = BooleanValidator()

    @action(caps=())
    def save(self, form: Boxes): ...

    assert bind_action_args(save, {"terms": True})["form"] == Boxes(False, False, True, None)
    assert bind_action_args(save, {"terms": True, "sound": None})["form"].sound is False
    assert bind_action_args(save, {"terms": True, "news": True})["form"].news is True
    with pytest.raises(ValidationError) as caught:
        bind_action_args(save, {})
    assert caught.value.fields == {"terms": "Accept the terms."}


def test_a_refusal_without_a_text_is_still_a_refusal():
    @dataclass
    class Pair:
        one: str = StringValidator()

        def __post_init__(self):
            raise FieldError

    @action(caps=())
    def keep(self, form: Pair = None, source: str = "page"): ...

    with pytest.raises(ValidationError) as caught:
        bind_action_args(keep, {"one": "b", "source": 5})
    assert str(caught.value) and set(caught.value.fields) == {"source"}


def test_a_call_keeps_no_component_and_a_reloaded_action_has_its_new_rules():
    def define(low):
        @dataclass
        class Age:
            age: int = IntegerValidator(min_value=low)

        class Card(Component):
            id = "card"

            def render(self):
                return ""

            @action(caps=())
            def save(self, form: Age): ...

        return Card

    card = define(18)()
    assert bind_action_args(card.save, {"age": 18})
    gone = weakref.ref(card)
    del card
    gc.collect()
    assert gone() is None
    with pytest.raises(ValidationError):
        bind_action_args(define(21)().save, {"age": 18})


def test_a_caller_sees_the_fields(app):
    params = action_signature(app.get("letter").join).parameters
    assert list(params) == ["source", "email", "age", "nick"]
    assert params["age"].annotation == Union[int, Any]


def test_a_button_carries_a_field_and_not_the_form(app):
    letter = app.get("letter")
    assert "a@example.com" in str(letter.join.ui(email="a@example.com"))
    with pytest.raises(TypeError, match="form"):
        letter.join.ui(form="x")


@pytest.mark.parametrize("ann", [Joining | None, list[Joining]])
def test_a_form_inside_another_type_is_refused_where_it_is_written(ann):
    def join(self, form: ann): ...

    with pytest.raises(TypeError, match=r"join: 'form' has the form Joining .* Write form: Joining$"):
        action(join)


def test_a_form_that_saves_or_shares_a_name_is_refused_where_it_is_written():
    @dataclass
    class Saving:
        email: str = EmailValidator()

        @email.post_set
        def save(self, value): ...

    with pytest.raises(TypeError, match="post_set"):
        @action
        def join(self, form: Saving): ...
    with pytest.raises(TypeError, match=r"both have \['email'\]"):
        @action
        def join(self, form: Joining, email: str = ""): ...


@pytest.mark.parametrize("name", ["principal", "ctx", "_note", "ux_action"])
def test_a_field_that_no_caller_can_fill_is_refused_where_it_is_written(name):
    form = make_dataclass("Asking", [("email", str, EmailValidator()), (name, str, StringValidator())])

    with pytest.raises(TypeError, match=rf"join: the form Asking has the field {name!r}.* Give it another name"):
        @action
        def join(self, form: form): ...

    @action  # beside a form the name keeps its meaning
    def ask(self, form: Joining, principal: Any = None, ctx: Any = None): ...


def test_ux_behavior_does_not_load_ux_valio():
    code = "import sys, ux_behavior; from ux_behavior import action\n@action\ndef a(self, n: int = 0): ...\nassert 'ux_valio' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_an_older_ux_valio_without_forms_changes_nothing(monkeypatch):
    monkeypatch.setitem(sys.modules, "ux_valio", ModuleType("ux_valio"))

    @action
    def count(self, n: int = 0): ...

    assert bind_action_args(count, {"n": 2}) == {"n": 2}
