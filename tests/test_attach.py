"""wire.attach — soft when Channel missing."""

from __future__ import annotations

import pytest

from ux_behavior import Behavior
from ux_behavior.wire import attach, attach_info, present, probe


def test_probe_keys():
    p = probe()
    assert "ux_dom" in p
    assert "ux_channel" in p


def test_attach_without_asgi_returns_none():
    app = Behavior.boot(title="Shop")
    assert attach(app, None) is None


def test_attach_info():
    app = Behavior.boot(title="Shop")
    info = attach_info(app)
    assert info["title"] == "Shop"
    assert info["attached"] is False
    assert isinstance(present(), bool)


@pytest.mark.parametrize("path", ["/ux-channel", "/other"])
def test_attach_mounts_at_the_given_path(monkeypatch, path):
    pytest.importorskip("ux_channel")
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    monkeypatch.delenv("REDIS_URL", raising=False)
    asgi = fastapi.FastAPI()
    assert attach(Behavior.boot(title="Shop"), asgi, secret="only-for-tests-0123456789-abcdefghijklmnop", path=path) is not None
    assert TestClient(asgi).get(f"{path}/health").status_code == 200
