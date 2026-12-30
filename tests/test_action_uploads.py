"""``@action(uploads=...)``: the files an action takes, kept for the host that registers it."""

from __future__ import annotations

import pytest

from ux_behavior import Behavior, Component, MorphState, ValidationError, action

RULE = object()


class File:
    pass


class Album(Component):
    id = "album"
    got = MorphState(())

    def render(self) -> str:
        return "<p id='album'></p>"

    @action(uploads=RULE)
    def add(self, files: list[File]):
        self.got = tuple(type(file).__name__ for file in files)

    @action
    def look(self):
        return None


def test_the_rule_is_on_the_action_as_it_was_given():
    assert Album.add._ux_behavior_uploads is RULE
    assert Album().add._ux_behavior_uploads is RULE
    assert Album().look._ux_behavior_uploads is None


def test_the_files_are_one_checked_argument():
    app = Behavior.boot()
    app.add(Album)
    app.dispatch("album.add", files=[File(), File()])
    assert app.get("album").got == ("File", "File")
    with pytest.raises(ValidationError):
        app.dispatch("album.add", files=["name.txt"])
