"""shared=True in the Channel's state store, and stored values that no longer fit ``type=``."""

from __future__ import annotations

import logging
import threading

import pytest

pytest.importorskip("ux_channel")

from ux_channel import Channel
from ux_channel.host.stores import MemoryStateStore

from ux_behavior import AuthorityError, Behavior, Component, MorphState, RefState, action
from ux_behavior.wire.channel_planes import try_install_channel_planes

SECRET = "test-only-0123456789-abcdefghijklm"


class Room(Component):
    id = "room"
    lines = RefState(("hello",), shared=True)
    guests = RefState(0, shared=True)

    def render(self):
        return ""


class CountingStore(MemoryStateStore):
    reads = 0

    def get(self, key, default=None):
        self.reads += key.startswith("shared/")
        return super().get(key, default)


def _worker(store, cls=Room):
    """One process of an app: its own Behavior, the store that all of them have."""
    app = Behavior.boot()
    app.add(cls)
    try_install_channel_planes(app, Channel.boot(secret=SECRET, state=store))
    return app.get(cls.id)


def test_every_worker_sees_the_value_and_a_restart_keeps_it():
    store = MemoryStateStore()
    one, two = _worker(store), _worker(store)
    assert one.lines == two.lines == ("hello",)
    one.lines = (*one.lines, "Ann is here")
    two.guests = 1
    assert list(two.lines) == ["hello", "Ann is here"]
    assert (one.guests, list(_worker(store).lines)) == (1, ["hello", "Ann is here"])


def test_a_change_in_place_changes_nothing():
    class Board(Component):
        id = "board"
        rows = RefState([], shared=True)

    board = _worker(MemoryStateStore(), Board)
    board.rows.append("lost")  # the start value
    assert board.rows == []
    board.rows = ["kept"]
    board.rows.append("lost")
    assert board.rows == ["kept"]


def test_it_has_no_end():
    store = MemoryStateStore()
    ends = []
    put = store._put
    store._put = lambda key, payload, ttl_s=None: ends.append((key, ttl_s)) or put(key, payload, ttl_s)
    _worker(store).guests = 1
    assert ends == [("shared/room", None)]


def test_a_paint_reads_the_store_once_and_sees_its_own_write():
    store = CountingStore()
    room = _worker(store)
    vars(room)["_ux_reads"] = {}  # as a host that paints on a copy does
    assert (room.lines, room.guests, room.lines, store.reads) == (("hello",), 0, ("hello",), 1)
    room.guests = 5
    assert (room.guests, store.reads) == (5, 1)


def test_what_the_store_cannot_keep_raises_at_the_write():
    room = _worker(MemoryStateStore())
    with pytest.raises(RuntimeError, match="'guests' is shared.*module variable"):
        room.guests = threading.Lock()
    assert room.guests == 0


def test_a_value_from_before_attach_is_the_start_value():
    app = Behavior.boot()
    room = app.add(Room)
    room.guests = 7
    try_install_channel_planes(app, Channel.boot(secret=SECRET, state=MemoryStateStore()))
    assert room.guests == 7


def test_a_preview_does_not_change_it_for_everyone():
    room = _worker(MemoryStateStore())
    with room._behavior.preview(), pytest.raises(AuthorityError, match="preview"):
        room.guests = 1


def test_a_stored_value_that_no_longer_fits_gives_the_start_value(caplog):
    class Before(Component):
        id = "form"
        step = RefState("one", shared=True)

    class Now(Component):
        id = "form"
        step = RefState(1, shared=True, type=int)

    store = MemoryStateStore()
    _worker(store, Before).step = "private text"
    with caplog.at_level(logging.WARNING, "ux_behavior"):
        form = _worker(store, Now)
        assert (form.step, form.step) == (1, 1)
    assert [r.getMessage() for r in caplog.records if r.name == "ux_behavior"] == [
        "Now.step: a stored value is no int, so the start value is used. Did the field change its type?"
    ]
    assert "private text" not in caplog.text
    form.step = 2
    assert form.step == 2


@pytest.mark.parametrize("kind, start, stored, read", [
    (tuple, (), ["a"], ("a",)),
    (int, None, None, None),
    (bool, False, 3, False),
    (int, 0, True, 0),
    (dict, {}, {"a": 1}, {"a": 1}),
])
def test_what_fits(kind, start, stored, read):
    class Form(Component):
        id = "form"
        value = MorphState(start, type=kind)

    form = Behavior.boot().add(Form)
    form._behavior.state.backend("session").set("form.value", stored)
    assert form.value == read and type(form.value) is type(read)


class Wall(Component):
    id = "wall"
    lines = MorphState([], shared=True)
    likes = MorphState(0, shared=True)
    silent = RefState(0, shared=True)

    def render(self):
        return f"<p id='wall'>{self.lines} {self.likes}</p>"

    @action
    def say(self, text: str):
        self.lines = [*self.lines, text]

    @action
    def count(self):
        self.silent += 1


def test_a_shared_morph_state_paints_and_every_worker_has_it():
    store = MemoryStateStore()
    one, two = _worker(store, Wall), _worker(store, Wall)
    painted = one._behavior.dispatch("wall.say", text="hello")
    assert "hello" in str(painted[0].payload)
    assert two.lines == ["hello"]
    assert one._behavior.dispatch("wall.count") == []  # a RefState stays silent
    assert two.silent == 1


def test_the_check_for_a_change_reads_the_store_once():
    store = CountingStore()
    wall = _worker(store, Wall)
    wall._behavior.dispatch("wall.count")
    assert store.reads == 3  # before, the action's own, after
    assert "_ux_reads" not in vars(wall)


@pytest.mark.parametrize("other", [{"backend": "client"}, {"backend": "store"}, {"key": "x"}])
def test_shared_has_no_other_place(other):
    with pytest.raises(TypeError, match="leave out backend= and key="):
        MorphState(0, shared=True, **other)
