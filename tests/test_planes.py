"""MorphState planes + RefState + app.state storage."""

from __future__ import annotations

import os
import subprocess
import sys
import threading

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
from ux_behavior.planes import SubjectBags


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


def _subject_app(component=Panel):
    """Session plane and RefState both keyed by ``session.subject``."""
    app = Behavior.boot()
    session = SubjectSession()
    app.state.use("session", session)
    app._visitor = lambda: session.subject  # what wire/channel_planes installs
    return app, session, app.add(component)


def test_ref_is_per_subject_in_process():
    _, session, inst = _subject_app()
    inst.tick = 1
    session.subject = "b"
    assert inst.tick == 0
    inst.tick = 2
    session.subject = "a"
    assert inst.tick == 1
    assert session.bag == {}  # never in the session store


def test_ref_not_kept_in_instance_dict():
    _, _, inst = _subject_app()
    inst.tick = 5
    assert "tick" not in vars(inst)


def test_ref_write_per_subject_without_morph():
    app, session, inst = _subject_app()
    assert app.dispatch("panel.bump") == []
    session.subject = "b"
    assert inst.tick == 0


class Basket(Component):
    id = "basket"
    lines = RefState(None)

    def __init__(self):
        super().__init__()
        self.lines = ["seed"]

    def render(self):
        return ""


def test_ref_in_place_mutation_is_per_subject_and_keeps_object():
    _, session, inst = _subject_app(Basket)
    lock = threading.Lock()  # not copyable, not JSON
    inst.lines.append(lock)
    assert inst.lines[-1] is lock  # same object back: no copy, no store
    session.subject = "b"
    assert inst.lines == ["seed"]


def test_ref_init_seed_seen_by_new_subject_and_not_mutated():
    _, session, inst = _subject_app(Basket)
    inst.lines.append("a-only")
    assert vars(inst)["lines"] == ["seed"]
    session.subject = "b"
    assert inst.lines == ["seed"]


def test_ref_without_visitor_is_app_wide():
    """Plain host (no Channel subject): today's attribute, write succeeds."""
    app = Behavior.boot()
    inst = app.add(Panel)
    assert app.dispatch("panel.bump") == []
    assert inst.tick == 1
    assert vars(inst)["tick"] == 1
    with app.preview():
        inst.tick = 2  # ref writes are not plane writes
    assert inst.tick == 2


def test_ref_write_without_subject_after_attach_raises():
    app = Behavior.boot()
    inst = app.add(Panel)
    inst.tick = 5  # before attach: seeds the starting value
    who = {"subject": None}
    app._visitor = lambda: who["subject"]  # what attach installs
    with pytest.raises(AuthorityError, match="per visitor"):
        inst.tick = 9  # e.g. an app.control() Cap without sub=
    assert vars(inst)["tick"] == 5
    who["subject"] = "a"
    assert inst.tick == 5  # starts from the seed, not from a no-subject write


def test_ref_read_without_subject_after_attach_cannot_mutate_seed():
    app = Behavior.boot()
    inst = app.add(Basket)
    who = {"subject": None}
    app._visitor = lambda: who["subject"]  # what attach installs
    inst.lines.append("page-get")  # e.g. render() on a page GET
    assert inst.lines == ["seed"]
    who["subject"] = "a"
    assert inst.lines == ["seed"]  # a new visitor still copies the clean seed


def test_subject_bags_survive_threads():
    old_interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # force thread switches inside bag()
    bags = SubjectBags(cap=2)
    errors = []

    def hammer(n):
        try:
            for i in range(20000):
                bags.bag(str((i + n) % 5))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=hammer, args=(n,)) for n in range(8)]
    try:
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    finally:
        sys.setswitchinterval(old_interval)
    assert errors == []
    assert len(bags) == 2


def test_ref_seed_that_cannot_be_copied_names_field_and_fix():
    class Pool(Component):
        id = "pool"
        conn = RefState(None)

        def __init__(self):
            super().__init__()
            self.conn = threading.Lock()  # a lock or DB client

        def render(self):
            return ""

    _, _, inst = _subject_app(Pool)
    with pytest.raises(RuntimeError, match=r"'conn'.*shared=True"):
        inst.conn


def test_ref_subjects_are_bounded_lru():
    app, session, inst = _subject_app()
    app._refs.cap = 2
    for who in ("a", "b", "c"):
        session.subject = who
        inst.tick = 7
    assert len(app._refs) == 2
    session.subject = "a"  # evicted: starts from the seed again
    assert inst.tick == 0


def test_ref_shared_stays_app_wide():
    class Counter(Component):
        id = "counter"
        hits = RefState(0, shared=True)

        def render(self):
            return ""

    _, session, inst = _subject_app(Counter)
    shared = [e for e in inst._behavior.diagnostics.events if e.code == "REF_SHARED"]
    assert [e.level for e in shared] == ["info"]
    assert "counter.hits" in shared[0].message
    inst.hits = 3
    session.subject = "b"
    assert inst.hits == 3
    assert len(inst._behavior._refs) == 0


def test_ref_shared_is_not_printed_to_stderr():
    # A fresh interpreter: no pytest log capture, so logging's default stderr applies.
    code = (
        "from ux_behavior import Behavior, Component, RefState\n"
        "class Kit(Component):\n"
        "    id = 'kit'\n"
        "    hits = RefState(0, shared=True)\n"
        "    def render(self): return ''\n"
        "app = Behavior.boot()\n"
        "app.add(Kit)\n"
        "assert 'REF_SHARED' in app.diagnostics.summary()['codes']\n"
    )
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}  # pytest's pythonpath=src
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert run.returncode == 0, run.stderr
    assert "REF_SHARED" not in run.stderr


def test_underscore_and_shadowed_fields_do_not_morph():
    class Base(Component):
        id = "hidden"
        mode = UiState("a")

        def render(self):
            return ""

    class Hidden(Base):
        _secret = MorphState(0)

        @property
        def mode(self):  # shadows the base Field
            return "fixed"

        @action(caps=())
        def poke(self):
            self._secret = int(self._secret) + 1
            return None

    app = Behavior.boot()
    app.add(Hidden)
    assert app.dispatch("hidden.poke") == []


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


def test_a_backend_without_a_value_gives_the_instance_seed():
    """A backend that answers with the default it is given, as Channel's session does."""

    class Answers:
        def __init__(self):
            self.values = {}

        def get(self, key, default=None):
            return self.values.get(key, default)

        def set(self, key, value):
            self.values[key] = value

    class Badge(Component):
        id = "badge"
        name = MorphState("Ada")
        tags = MorphState(["oak"])

        def render(self):
            return ""

    app = Behavior.boot()
    app.state.use("session", Answers())
    badge = Badge()
    badge.name = "Grace"
    app.add(badge)
    assert badge.name == "Grace"
    badge.name = "Oak"
    assert badge.name == "Oak"
    badge.tags.append("one visitor's")
    assert badge.tags == ["oak"]  # every visitor starts from it


def test_the_start_value_is_copied_only_when_nothing_is_stored():
    import copy

    copies = []

    class Rows(list):
        def __deepcopy__(self, memo):
            copies.append(1)
            return Rows(self)

    class Store:
        """Copies what it returns, the default too, as Channel's stores do."""

        def __init__(self):
            self.data_by_key = {}

        def get(self, key, default=None):
            return copy.deepcopy(self.data_by_key.get(key, default))

        def set(self, key, value):
            self.data_by_key[key] = value

    class Board(Component):
        id = "board"
        rows = MorphState(Rows(["oak"]))

        def render(self):
            return ""

    app = Behavior.boot()
    app.state.use("session", Store())
    app.add(Board())
    board = app.get("board")
    assert board.rows == ["oak"]
    assert len(copies) == 1
    board.rows = ["ash"]
    assert board.rows == ["ash"]
    assert len(copies) == 1
