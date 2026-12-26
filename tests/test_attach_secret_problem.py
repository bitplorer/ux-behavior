"""attach_secret_problem(env) answers, before boot, whether attach() refuses the secret.

One implementation: attach() raises with the message this function returns.
The length rules belong to ux-channel; these tests never restate them.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import time
import types
import warnings
from pathlib import Path

import pytest

import ux_behavior.wire as wire
from ux_behavior import Behavior, Component, action
from ux_behavior.wire import attach_secret_problem

HAS_CHANNEL = importlib.util.find_spec("ux_channel") is not None
needs_channel = pytest.mark.skipif(not HAS_CHANNEL, reason="ux-channel not installed")

PUBLIC_DEV = "dev-secret-key-32chars-minimum!!!!"
STRONG = "s" * 48
SECRET_VARS = ("UX_CHANNEL_SECRET", "UX_BEHAVIOR_SECRET", "REDIS_URL", "DEBUG")

# (id, env, problem expected). Policy refusals need no ux-channel.
POLICY_REFUSED = [
    ("missing", {}),
    ("missing-debug-empty", {"DEBUG": ""}),
    ("missing-debug-0", {"DEBUG": "0"}),
    ("missing-debug-false", {"DEBUG": "false"}),
    ("missing-debug-y", {"DEBUG": "y"}),
    ("missing-debug-enabled", {"DEBUG": "enabled"}),
    ("dev-denylist", {"UX_CHANNEL_SECRET": PUBLIC_DEV}),
    ("dev-denylist-behavior-var", {"UX_BEHAVIOR_SECRET": PUBLIC_DEV}),
    ("dev-denylist-debug", {"UX_CHANNEL_SECRET": PUBLIC_DEV, "DEBUG": "1"}),
    ("redis-no-secret", {"REDIS_URL": "redis://localhost:6379/0"}),
    ("redis-no-secret-debug", {"REDIS_URL": "redis://localhost:6379/0", "DEBUG": "1"}),
    ("redis-no-secret-debug-on", {"REDIS_URL": "redis://x", "DEBUG": " ON "}),
]
# Refused only by ux-channel's own validators.
LENGTH_REFUSED = [
    ("short-1", {"UX_CHANNEL_SECRET": "x"}),
    ("short-7", {"UX_CHANNEL_SECRET": "a" * 7}),
    ("short-8", {"UX_CHANNEL_SECRET": "a" * 8}),
    ("short-15", {"UX_CHANNEL_SECRET": "a" * 15}),
    ("short-31", {"UX_CHANNEL_SECRET": "a" * 31}),
    ("short-15-debug", {"UX_CHANNEL_SECRET": "a" * 15, "DEBUG": "1"}),
    ("short-15-behavior-var", {"UX_BEHAVIOR_SECRET": "a" * 15}),
    ("short-redis", {"UX_CHANNEL_SECRET": "a" * 20, "REDIS_URL": "redis://x"}),
]
ACCEPTED = [
    ("strong", {"UX_CHANNEL_SECRET": STRONG}),
    ("strong-behavior-var", {"UX_BEHAVIOR_SECRET": STRONG}),
    ("strong-16-debug", {"UX_CHANNEL_SECRET": "a" * 16, "DEBUG": "1"}),
    ("debug-1", {"DEBUG": "1"}),
    ("debug-true", {"DEBUG": "true"}),
    ("debug-yes-padded", {"DEBUG": " Yes "}),
    ("debug-on", {"DEBUG": "on"}),
    ("strong-debug-0", {"UX_CHANNEL_SECRET": STRONG, "DEBUG": "0"}),
    ("channel-var-wins", {"UX_CHANNEL_SECRET": STRONG, "UX_BEHAVIOR_SECRET": "x"}),
]
ALL_CASES = (
    [(i, e, True) for i, e in POLICY_REFUSED]
    + [(i, e, True) for i, e in LENGTH_REFUSED]
    + [(i, e, False) for i, e in ACCEPTED]
)


def _ids(cases):
    return [c[0] for c in cases]


def test_name_is_on_the_wire_door():
    assert "attach_secret_problem" in wire.__all__
    assert wire.attach_secret_problem is attach_secret_problem


@pytest.mark.parametrize(("case", "env"), POLICY_REFUSED, ids=_ids(POLICY_REFUSED))
def test_policy_refusal_returns_message(case: str, env: dict[str, str]):
    problem = attach_secret_problem(env)
    assert isinstance(problem, str) and problem


def test_messages_name_the_rule():
    assert "public dev secret" in attach_secret_problem({"UX_CHANNEL_SECRET": PUBLIC_DEV})
    assert "REDIS_URL" in attach_secret_problem({"REDIS_URL": "redis://x", "DEBUG": "1"})
    assert "UX_CHANNEL_SECRET" in attach_secret_problem({})


def test_explicit_secret_overrides_env():
    assert attach_secret_problem({}, secret=PUBLIC_DEV) is not None
    if HAS_CHANNEL:
        assert attach_secret_problem({}, secret=STRONG) is None


def test_env_mapping_ignores_process_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("UX_CHANNEL_SECRET", STRONG)
    assert attach_secret_problem({}) is not None


def test_default_reads_process_env(monkeypatch: pytest.MonkeyPatch):
    for name in SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    assert attach_secret_problem() is not None
    monkeypatch.setenv("UX_CHANNEL_SECRET", PUBLIC_DEV)
    assert "public dev secret" in attach_secret_problem()


@pytest.mark.skipif(HAS_CHANNEL, reason="ux-channel installed")
def test_without_channel_secret_is_not_accepted():
    problem = attach_secret_problem({"UX_CHANNEL_SECRET": STRONG})
    assert problem and "ux_channel" in problem


@needs_channel
@pytest.mark.parametrize(("case", "env"), LENGTH_REFUSED, ids=_ids(LENGTH_REFUSED))
def test_length_refusal_carries_ux_channel_message(case: str, env: dict[str, str]):
    problem = attach_secret_problem(env)
    assert isinstance(problem, str) and problem
    assert "ux_channel" in problem


@needs_channel
@pytest.mark.parametrize(("case", "env"), ACCEPTED, ids=_ids(ACCEPTED))
def test_accepted_returns_none(case: str, env: dict[str, str]):
    assert attach_secret_problem(env) is None


@needs_channel
@pytest.mark.parametrize(("case", "env", "refused"), ALL_CASES, ids=_ids(ALL_CASES))
def test_attach_refuses_exactly_when_problem(
    monkeypatch: pytest.MonkeyPatch, case: str, env: dict[str, str], refused: bool
):
    fastapi = pytest.importorskip("fastapi")
    if "REDIS_URL" in env and not refused:
        pytest.skip("accepted REDIS_URL config needs a live Redis")
    for name in SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    problem = attach_secret_problem()
    assert (problem is not None) is refused

    app = Behavior.boot(strict_attach=True)
    if refused:
        with pytest.raises(RuntimeError) as info:
            app.attach(fastapi.FastAPI())
        assert str(info.value) == problem
        codes = [e.code for e in app.diagnostics.events if e.level == "error"]
        assert codes == ["ATTACH_SECRET_REQUIRED"]
    else:
        assert app.attach(fastapi.FastAPI()) is not None


@needs_channel
@pytest.mark.parametrize(
    ("env", "environment"),
    [
        ({"UX_CHANNEL_SECRET": STRONG}, "production"),
        ({"UX_BEHAVIOR_SECRET": STRONG, "DEBUG": "0"}, "production"),
        ({"UX_CHANNEL_SECRET": STRONG, "DEBUG": "1"}, "development"),
        ({"DEBUG": "1"}, "development"),
    ],
    ids=["secret", "debug-0", "secret-debug", "debug"],
)
def test_debug_decides_which_settings_channel_boots_with(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], environment: str
):
    fastapi = pytest.importorskip("fastapi")
    for name in SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config = Behavior.boot(strict_attach=True).attach(fastapi.FastAPI()).config
    assert config.environment == environment
    assert config.expose_internal_errors is config.trace_http is (environment == "development")


@pytest.fixture
def production(monkeypatch: pytest.MonkeyPatch):
    for name in SECRET_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("UX_CHANNEL_SECRET", STRONG)


@needs_channel
def test_the_memory_store_warning_appears_once(production):
    fastapi = pytest.importorskip("fastapi")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Behavior.boot(strict_attach=True).attach(fastapi.FastAPI())
    assert len([w for w in caught if "allow_memory_stores" in str(w.message)]) == 1


@needs_channel
def test_every_secret_in_the_docs_is_accepted():
    root = Path(__file__).parents[1]
    found = []
    for page in [root / "README.md", *root.glob("docs/**/*.md")]:
        text = page.read_text(encoding="utf-8")
        for name, value in re.findall(r"export (UX_\w+_SECRET)=(\$\(.+\)|\S+)", text):
            if code := re.fullmatch(r"\$\(python3? -c '(.+)'\)", value):
                value = subprocess.check_output([sys.executable, "-c", code[1]], text=True)
            found.append((page.name, attach_secret_problem({name: value.strip().strip("\"'")})))
    assert found and [problem for _, problem in found if problem] == []


class Shelf(Component):
    id = "shelf"

    def render(self):
        return "<div id='shelf'></div>"

    @action(caps=())
    def add(self): ...


@needs_channel
@pytest.mark.xfail(strict=True, reason="bitplorer/ux-channel#252: all visitors share one budget per action")
def test_two_visitors_do_not_take_each_others_budget(production, monkeypatch: pytest.MonkeyPatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    # The budget refills with time, so the limiter's clock stands still.
    stopped = types.SimpleNamespace(**{**vars(time), "monotonic": lambda: 1000.0})
    monkeypatch.setattr("ux_channel.security.ratelimit.time", stopped)
    asgi, app = fastapi.FastAPI(), Behavior.boot(strict_attach=True)
    app.add(Shelf)
    channel = app.attach(asgi)
    args = {"ux_action": "shelf.add"}
    intent = {"v": "1", "action": "ux_behavior.dispatch", "args": args, "cap": channel.mint("ux_behavior.dispatch", args)}

    def status(address: str) -> int:
        client = TestClient(asgi, client=(address, 1))
        return client.post("/ux-channel/action", json=intent, headers={"X-Channel": "1"}).status_code

    burst = channel.config.rate_limit_burst
    assert [status("192.0.2.1") for _ in range(burst + 1)] == [200] * burst + [429]
    assert status("192.0.2.2") == 200


@pytest.mark.parametrize(
    "env",
    [{"DEBUG": "1"}, {"UX_CHANNEL_SECRET": STRONG}, {}, {"UX_CHANNEL_SECRET": "x"}],
    ids=["debug", "strong", "missing", "short"],
)
def test_check_leaves_module_state_unchanged(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str]
):
    attach_module = importlib.import_module("ux_behavior.wire.attach")

    monkeypatch.setattr(attach_module, "_process_dev_secret", None)
    before = dict(vars(attach_module))
    attach_secret_problem(env)
    attach_secret_problem(env)
    assert dict(vars(attach_module)) == before
    assert attach_module._process_dev_secret is None


def test_check_reuses_existing_dev_secret_without_replacing_it(
    monkeypatch: pytest.MonkeyPatch,
):
    attach_module = importlib.import_module("ux_behavior.wire.attach")

    existing = "dev-" + "e" * 32
    monkeypatch.setattr(attach_module, "_process_dev_secret", existing)
    attach_secret_problem({"DEBUG": "1"})
    assert attach_module._process_dev_secret == existing
