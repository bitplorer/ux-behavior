"""MorphState planes + RefState + app.state storage."""

from __future__ import annotations

import pytest

from ux_behavior import (
    AuthorityError,
    Behavior,
    Component,
    DictBackend,
    KeepState,
    MorphState,
    PrefState,
    RefState,
    UiState,
    action,
)


class Panel(Component):
    id = "panel"
    page = UiState("home")
    theme = PrefState("system", key="ui.theme")
    step = KeepState(1)
    tick = RefState(0)

    def render(self):
        return f"<div>{self.page}:{self.step}</div>"

    @action(caps=())
    def go(self, page: str = "home"):
        self.page = page
        return None

    @action(caps=())
    def next_step(self):
        self.step = int(self.step) + 1
        return None

    @action(caps=())
    def bump(self):
        self.tick = int(self.tick) + 1
        return None


def test_session_store_in_memory_backends():
    app = Behavior.boot()
    inst = app.add(Panel)
    inst.page = "shop"
    assert app.state.backend("session").data["panel.page"] == "shop"
    assert inst.page == "shop"
    inst.step = 3
    assert app.state.backend("store").data["panel.step"] == 3


def test_client_uses_key_path():
    app = Behavior.boot()
    inst = app.add(Panel)
    inst.theme = "dark"
    assert app.state.backend("client").data["ui.theme"] == "dark"
    assert inst.theme == "dark"


class SubjectSession:
    """Fake of ChannelSessionBackend: keys are scoped per verified subject."""

    def __init__(self) -> None:
        self.subject = "a"
        self.bag: dict[str, object] = {}  # not .data: plane_get reads .data unscoped

    def get(self, key, default=None):
        return self.bag.get(f"ui.@{self.subject}/{key}", default)

    def set(self, key, value):
        self.bag[f"ui.@{self.subject}/{key}"] = value


def _subject_app():
    app = Behavior.boot()
    session = SubjectSession()
    app.state.use("session", session)
    return app, session, app.add(Panel)


def test_ref_bound_uses_session_plane_not_store():
    app = Behavior.boot()
    inst = app.add(Panel)
    inst.tick = 9
    assert app.state.backend("session").data["panel.tick"] == 9
    assert app.state.backend("store").data.get("panel.tick") is None
    assert inst.tick == 9


def test_ref_is_per_subject():
    _, session, inst = _subject_app()
    inst.tick = 1
    session.subject = "b"
    assert inst.tick == 0
    inst.tick = 2
    session.subject = "a"
    assert inst.tick == 1
    assert session.bag == {"ui.@a/panel.tick": 1, "ui.@b/panel.tick": 2}


def test_ref_not_kept_in_instance_dict():
    _, _, inst = _subject_app()
    inst.tick = 5
    assert "tick" not in vars(inst)


def test_ref_write_stores_per_subject_without_morph():
    app, session, _ = _subject_app()
    assert app.dispatch("panel.bump") == []
    assert session.bag == {"ui.@a/panel.tick": 1}


def test_ref_shared_stays_app_wide():
    class Counter(Component):
        id = "counter"
        hits = RefState(0, shared=True)

        def render(self):
            return ""

    app = Behavior.boot()
    session = SubjectSession()
    app.state.use("session", session)
    inst = app.add(Counter)
    shared = [e for e in app.diagnostics.events if e.code == "REF_SHARED"]
    assert [e.level for e in shared] == ["warn"]
    assert "counter.hits" in shared[0].message
    inst.hits = 3
    session.subject = "b"
    assert inst.hits == 3
    assert session.bag == {}


def test_ref_write_refused_in_preview_like_morph():
    app = Behavior.boot()
    inst = app.add(Panel)
    with app.preview():
        with pytest.raises(AuthorityError, match="preview cannot write session field 'tick'"):
            inst.tick = 1
    assert inst.tick == 0


def test_morph_is_per_subject_and_dirty_per_subject():
    app, session, inst = _subject_app()
    assert app.dispatch("panel.go", page="cart")
    session.subject = "b"
    assert inst.page == "home"
    # b's own change still morphs even though a already holds "cart"
    assert app.dispatch("panel.go", page="cart")
    assert "page" not in vars(inst)


class Base(Component):
    id = "base"
    mode = UiState("login")

    def render(self):
        return self.mode

    @action(caps=())
    def switch(self, mode: str = "signup"):
        self.mode = mode
        return None


class Child(Base):
    id = "child"


def test_inherited_morph_field_still_morphs():
    app = Behavior.boot()
    app.add(Child)
    assert app.dispatch("child.switch")


def test_ref_unbound_keeps_instance_dict():
    inst = Panel()
    inst.tick = 4
    assert inst.tick == 4
    assert vars(inst)["tick"] == 4


def test_host_use_backend():
    app = Behavior.boot()
    custom = DictBackend()
    app.state.use("store", custom)
    inst = app.add(Panel)
    inst.step = 7
    assert custom.data["panel.step"] == 7
    # default memory store bag was not written
    mem = app.state._memory.store
    assert "panel.step" not in mem.data
    assert app.state.report["store"] == "host"
    assert "store" in app.state.locked


def test_dirty_and_ref():
    app = Behavior.boot()
    app.add(Panel)
    assert app.dispatch("panel.go", page="cart")
    assert app.dispatch("panel.next_step")
    assert app.dispatch("panel.bump") == []


def test_morph_backend_param():
    """Explicit MorphState(backend=...) matches Ui/Pref/Keep sugar."""

    class Box(Component):
        id = "box"
        a = MorphState("x")
        b = MorphState("y", backend="client", key="ui.b")
        c = MorphState(0, backend="store")

        def render(self):
            return ""

    app = Behavior.boot()
    inst = app.add(Box)
    inst.a = "A"
    inst.b = "B"
    inst.c = 2
    assert app.state.backend("session").data["box.a"] == "A"
    assert app.state.backend("client").data["ui.b"] == "B"
    assert app.state.backend("store").data["box.c"] == 2
