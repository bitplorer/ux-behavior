"""Characterization of documented public usage.

Pins the stories in START_HERE, the README, tutorials 01–07, the Harbor
cart pilot, and the cookbook paths that match that contract.

Does not lock wire-secret fallbacks, browser-chosen trusted dispatch,
shared visitor planes, or other side effects that are not the documented
author path.
"""

from __future__ import annotations

import ast
import asyncio
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

import pytest

import ux_behavior
from ux_behavior.root import _FRAMEWORK_TRUST
from ux_behavior import (
    AuthorityError,
    Behavior,
    Component,
    ContinuationError,
    DictBackend,
    KeepState,
    MorphState,
    Op,
    PrefState,
    RefState,
    ValidationError,
    UiState,
    action,
    bind,
    close,
    confirm,
    follow_up,
    go,
    notify,
    open,
    select,
    submit_outcome,
    update,
)
from ux_behavior.fields import Field
from ux_behavior.isolation import doctor
from ux_behavior.local import LocalRuntime
from ux_behavior.wire import Conflict, Result


def test_cold_import_does_not_load_channel_or_cek():
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    src = str(root / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    script = (
        "import sys\n"
        "import ux_behavior\n"
        "assert 'ux_behavior' in sys.modules\n"
        "assert 'ux_channel' not in sys.modules\n"
        "assert not any(name.startswith('cek_') for name in sys.modules)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_doctor_reports_no_violations():
    assert doctor() == []


def test_start_here_cart_badge_dispatch_and_registry():
    class CartBadge(Component):
        id = "cart.badge"
        count = MorphState(0)

        def render(self):
            return f"<button id='cart.badge'>{self.count}</button>"

        @action(caps=())
        def add(self, sku: str = ""):
            self.count = int(self.count) + 1
            return [notify("Added")]

    app = Behavior.boot(title="Cart")
    app.add(CartBadge)
    ops = app.dispatch("cart.badge.add", sku="tee")
    assert [op.pair for op in ops] == [("ui.dom", "morph"), ("log", "append")]
    assert ">1<" in str(ops[0].payload)
    assert ops[1].payload["message"] == "Added"
    assert app.get("cart.badge").count == 1
    assert list(app.components().keys()) == ["cart.badge"]
    copied = app.components()
    copied.clear()
    assert list(app.components().keys()) == ["cart.badge"]


def test_readme_public_add_returns_notify_and_bumps_count():
    class Cart(Component):
        id = "cart"
        count = MorphState(0)

        def render(self):
            return f"<div id='cart'>{self.count}</div>"

        @action(caps=())
        def add(self, sku: str = ""):
            self.count = int(self.count) + 1
            return [notify("Added")]

    app = Behavior.boot("Shop", strict_caps=True)
    app.add(Cart)
    ops = app.dispatch("cart.add", sku="tee")
    assert [op.fq for op in ops] == ["ui.dom.morph", "log.append"]
    assert app.get("cart").count == 1
    assert app.actions("cart") == ["cart.add"]


def test_tutorial_01_return_none_morphs_dirty_counter():
    class Counter(Component):
        id = "counter"
        n = MorphState(0)

        def render(self):
            return f"<div id='counter'><span>{self.n}</span></div>"

        @action(caps=())
        def inc(self):
            self.n = int(self.n) + 1
            return None

    app = Behavior.boot(title="Demo")
    app.add(Counter)
    ops = app.dispatch("counter.inc")
    assert len(ops) == 1
    assert ops[0].pair == ("ui.dom", "morph")
    assert ops[0].payload["target"] == "counter"
    assert "1" in str(ops[0].payload["patch"])
    ops2 = app.dispatch("counter.inc")
    assert "2" in str(ops2[0].payload["patch"])
    assert app.get("counter").n == 2
    assert "counter.inc" in app.actions()


def test_tutorial_02_planes_ref_silence_and_host_store():
    class Workspace(Component):
        id = "ws"
        page = MorphState("home")
        menu_open = UiState(False)
        theme = PrefState("system", key="ui.theme")
        draft = KeepState("")
        render_ticks = RefState(0)

        def render(self):
            self.render_ticks = int(self.render_ticks or 0) + 1
            return (
                f"<section id='ws' data-page='{self.page}' data-theme='{self.theme}'>"
                f"<p>menu={'open' if self.menu_open else 'closed'}</p>"
                f"<pre>{self.draft}</pre>"
                f"</section>"
            )

        @action(caps=())
        def go(self, page: str = "home"):
            self.page = page
            self.menu_open = False
            return None

        @action(caps=())
        def set_theme(self, theme: str = "system"):
            self.theme = theme
            return None

        @action(caps=())
        def save_draft(self, text: str = ""):
            self.draft = text
            return None

        @action(caps=())
        def touch_ref_only(self):
            self.render_ticks = int(self.render_ticks or 0) + 1
            return None

    app = Behavior.boot()
    ws = app.add(Workspace)
    ops = app.dispatch("ws.go", page="settings")
    assert ops and ops[0].pair == ("ui.dom", "morph")
    assert ws.page == "settings"
    assert ws.menu_open is False

    app.dispatch("ws.set_theme", theme="dark")
    assert app.state.backend("client").data.get("ui.theme") == "dark"

    app.dispatch("ws.save_draft", text="hello")
    assert app.state.backend("store").data.get("ws.draft") == "hello"

    assert app.dispatch("ws.touch_ref_only") == []
    assert int(ws.render_ticks) >= 1

    kv = DictBackend()
    app.state.use("store", kv)
    app.dispatch("ws.save_draft", text="persisted")
    assert kv.data["ws.draft"] == "persisted"
    assert app.state.report["store"] == "host"
    assert app.state.is_locked("store") is True


def test_client_plane_refuses_money_shaped_write():
    class Cart(Component):
        id = "cart"
        price = MorphState(0, backend="client", key="cart.price")

        def render(self):
            return f"<div id='cart'>{self.price}</div>"

        @action(caps=())
        def set_price(self, price: int = 0):
            self.price = price
            return None

    app = Behavior.boot()
    app.add(Cart)
    with pytest.raises(AuthorityError, match="client plane"):
        app.dispatch("cart.set_price", price=10)


def test_tutorial_03_explicit_ops_chrome_and_stamp():
    class Panel(Component):
        id = "panel"
        page = MorphState("home")

        def render(self):
            return f"<div id='panel'>{self.page}</div>"

        @action(caps=())
        def explicit(self):
            return [update("ws", "<div id='ws'>hi</div>"), notify("saved")]

        @action(caps=())
        def navigate(self):
            return [go("/cart")]

        @action(caps=())
        def chrome(self):
            return list(open("modal.help"))

        @action(caps=())
        def after_submit(self):
            return submit_outcome("form.box", "<p>ok</p>", message="Done")

        @action(caps=())
        def unstamped(self):
            return [Op("orders", "place", {})]

        @action(caps=())
        def toast(self):
            return [Op("ui.notice", "push", {"message": "hi"})]

    app = Behavior.boot()
    app.add(Panel)

    ops = app.dispatch("panel.explicit")
    assert [op.pair for op in ops] == [("ui.dom", "morph"), ("log", "append")]
    assert ops[0].payload == {"target": "ws", "patch": "<div id='ws'>hi</div>"}

    nav = app.dispatch("panel.navigate")
    assert nav[0].pair == ("nav", "push")
    assert nav[0].payload["href"] == "/cart"

    chrome = app.dispatch("panel.chrome")
    _assert_stamped_chrome(chrome)

    outcome = app.dispatch("panel.after_submit")
    assert [op.pair for op in outcome] == [("ui.dom", "morph"), ("log", "append")]
    assert outcome[0].payload["target"] == "form.box"
    assert outcome[1].payload["message"] == "Done"

    with pytest.raises(PermissionError, match="session stamp"):
        app.dispatch("panel.unstamped")
    with pytest.raises(PermissionError):
        app.dispatch("panel.toast")

    app.use("effects")
    app.domain("orders", "1", [("orders", "place")])
    toasted = app.dispatch("panel.toast")
    assert toasted[0].fq == "ui.notice.push"
    placed = app.dispatch("panel.unstamped")
    assert placed[0].fq == "orders.place"


def test_chrome_close_select_and_confirm_are_stamped_ops():
    class Hud(Component):
        id = "hud"

        def render(self):
            return "<div id='hud'></div>"

        @action(caps=())
        def shut(self):
            return list(close())

        @action(caps=())
        def tab(self):
            return list(select("orders.tabs", "shipped"))

        @action(caps=())
        def ask(self):
            return list(confirm("Delete?", body="Cannot undo."))

    app = Behavior.boot()
    app.add(Hud)
    _assert_stamped_chrome(app.dispatch("hud.shut"))
    _assert_stamped_chrome(app.dispatch("hud.tab"))
    _assert_stamped_chrome(app.dispatch("hud.ask"))


def test_tutorial_04_typed_args_submit_and_exact_field_type():
    class Profile(Component):
        id = "profile"
        name = MorphState("")
        age = MorphState(0, type=int)

        def render(self):
            return f"<div id='profile'>{self.name}</div>"

        @action(caps=())
        def save(self, name: str = ""):
            self.name = name
            return None

        @action(caps=())
        def set_age(self, age: int = 0):
            self.age = age
            return None

    app = Behavior.boot()
    inst = app.add(Profile)
    saved = app.dispatch("profile.save", name="Ada")
    assert inst.name == "Ada"
    assert "Ada" in str(saved[0].payload["patch"])

    with pytest.raises(ValidationError) as bad:
        app.dispatch("profile.save", name=123)
    assert bad.value.fields == {"name": "expected str, got int"}
    assert inst.name == "Ada"

    via_submit = app.submit("profile.save", {"name": "Grace"})
    assert inst.name == "Grace"
    assert via_submit[0].pair == ("ui.dom", "morph")

    with pytest.raises(TypeError, match="no coerce"):
        inst.age = "1"


def test_tutorial_05_protected_action_needs_trust_door():
    class Orders(Component):
        id = "orders"
        menu_open = MorphState(False)

        def render(self):
            return f"<div id='orders'>{self.menu_open}</div>"

        @action(caps=())
        def open_menu(self):
            self.menu_open = True
            return None

        @action(caps=("orders.write",))
        def place(self, sku: str = ""):
            return [notify("placed")]

    app = Behavior.boot()
    app.add(Orders)
    app.dispatch("orders.open_menu")
    assert app.get("orders").menu_open is True

    with pytest.raises(AuthorityError) as caught:
        app.dispatch("orders.place", sku="x")
    assert caught.value.hint == ""
    assert any(event.code == "CAP_REQUIRED" for event in app.diagnostics.events)

    with app.trust():
        trusted = app.dispatch("orders.place", sku="x")
    assert trusted[-1].payload["message"] == "placed"
    assert app.strict_caps is True

    again = app.dispatch("orders.place", sku="y", _trusted=_FRAMEWORK_TRUST)
    assert again[-1].fq == "log.append"


def test_tutorial_06_follow_up_emit_with_fixed_args():
    class Orders(Component):
        id = "orders"
        status = MorphState("idle")

        def render(self):
            return f"<div id='orders'>{self.status}</div>"

        @action(caps=())
        def start_checkout(self, order_id: int = 0):
            follow_up("paid", "orders.confirm", order_id=order_id)
            self.status = "awaiting_payment"
            return [notify("Pay now")]

        @action(caps=())
        def confirm(self, order_id: int = 0):
            self.status = f"paid:{order_id}"
            return None

    app = Behavior.boot()
    app.add(Orders)
    app.dispatch("orders.start_checkout", order_id=1)
    assert "paid" in app.continuations
    assert app.continuations["paid"].action == "orders.confirm"
    assert app.get("orders").status == "awaiting_payment"

    ops = app.emit("paid")
    assert app.get("orders").status == "paid:1"
    assert ops and ops[0].pair == ("ui.dom", "morph")

    with pytest.raises(RuntimeError, match="during Behavior.dispatch"):
        follow_up("other", "orders.confirm")
    with pytest.raises(ContinuationError, match="no continuation"):
        app.emit("missing")


def test_tutorial_06_args_from_emit_maps_id_to_order_id():
    """Tutorial 06: emit(id=99) fills confirm(order_id=...) via args_from."""

    class Orders(Component):
        id = "orders"
        status = MorphState("idle")

        def render(self):
            return f"<div id='orders'>{self.status}</div>"

        @action(caps=())
        def start_checkout(self, order_id: int = 0):
            follow_up(
                "paid",
                "orders.confirm",
                args_from={"order_id": "id"},
            )
            self.status = "awaiting_payment"
            return [notify("Pay now")]

        @action(caps=())
        def confirm(self, order_id: int = 0):
            self.status = f"paid:{order_id}"
            return None

    app = Behavior.boot()
    app.add(Orders)
    app.dispatch("orders.start_checkout", order_id=1)
    app.emit("paid", id=99)
    assert app.get("orders").status == "paid:99"


def test_tutorial_07_async_action_uses_async_dispatch():
    class Saver(Component):
        id = "saver"
        ok = MorphState(False)

        def render(self):
            return f"<div id='saver'>{self.ok}</div>"

        @action(caps=())
        async def save(self):
            self.ok = True
            return None

    app = Behavior.boot()
    app.add(Saver)
    with pytest.raises(TypeError, match="async_dispatch"):
        app.dispatch("saver.save")

    ops = asyncio.run(app.async_dispatch("saver.save"))
    assert app.get("saver").ok is True
    assert ops[0].pair == ("ui.dom", "morph")
    assert "True" in str(ops[0].payload["patch"])


def test_bind_and_ui_match_and_reject_unknown_kwargs():
    class Cart(Component):
        id = "cart"
        count = MorphState(0)

        def render(self):
            return f"<div id='cart'>{self.count}</div>"

        @action(caps=())
        def add(self, sku: str = ""):
            self.count = int(self.count) + 1
            return [notify(f"Added {sku}")]

    app = Behavior.boot("Shop")
    cart = app.add(Cart)
    attrs = bind(cart.add, sku="tee")
    assert attrs == cart.add.ui(sku="tee")
    assert attrs["data-ux-action"] == "cart.add"
    assert attrs["data-channel-action"] == "cart.add"
    assert "tee" in attrs["data-channel-args"]
    assert attrs["data-ux-arg-sku"] == "tee"
    with pytest.raises(TypeError, match="unexpected kwarg"):
        cart.add.ui(nope="x")


def test_control_offline_names_the_action_without_a_cap():
    class Cart(Component):
        id = "cart"

        def render(self):
            return "<div id='cart'></div>"

        @action(caps=())
        def add(self, sku: str = ""):
            return []

    app = Behavior.boot("Shop")
    app.add(Cart)
    attrs = app.control("cart.add", sku="tee")
    assert attrs["data_action"] == "cart.add"
    assert "tee" in attrs["data_args"]
    assert attrs["data_cap"] == ""
    assert any(event.code == "CONTROL_OFFLINE" for event in app.diagnostics.events)


def test_preview_blocks_session_and_store_writes():
    class Draft(Component):
        id = "draft"
        page = MorphState("home")
        note = KeepState("")

        def render(self):
            return f"<div id='draft'>{self.page}</div>"

        @action(caps=())
        def edit(self, page: str = "home"):
            self.page = page
            return None

        @action(caps=())
        def save_note(self, text: str = ""):
            self.note = text
            return None

    app = Behavior.boot()
    app.add(Draft)
    with app.preview():
        with pytest.raises(AuthorityError, match="preview cannot write"):
            app.dispatch("draft.edit", page="away")
        with pytest.raises(AuthorityError, match="preview cannot write store"):
            app.dispatch("draft.save_note", text="secret")
    assert app.get("draft").page == "home"
    assert app.get("draft").note == ""
    assert app.is_preview is False


def _assert_stamped_chrome(ops: list) -> None:
    """open/close/select/confirm dispatch as stamped kv and ui.dom.morph ops."""
    pairs = [op.pair for op in ops]
    assert pairs
    assert set(pairs) <= {("kv", "set"), ("kv", "delete"), ("ui.dom", "morph")}
    assert any(pair[0] == "kv" for pair in pairs)
    assert ("ui.dom", "morph") in pairs


def test_refresh_and_unknown_component():
    class Box(Component):
        id = "box"
        n = MorphState(3)

        def render(self):
            return f"<div id='box'>{self.n}</div>"

    app = Behavior.boot()
    app.add(Box)
    ops = app.refresh("box")
    assert len(ops) == 1
    assert ops[0].payload["target"] == "box"
    assert ">3<" in str(ops[0].payload["patch"])
    with pytest.raises(KeyError, match="unknown component id 'missing'"):
        app.get("missing")


def test_harbor_cart_pilot_matches_its_author_flow():
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(
        "harbor_cart_pilot", root / "examples" / "harbor_cart_pilot.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    app = Behavior.boot(title="Harbor pilot")
    app.add(module.Cart)
    runtime = LocalRuntime.bind(app)

    added = runtime.call("cart", "add", id="linen-01", qty=1)
    assert any(op.fq == "log.append" and "linen-01" in op.payload["message"] for op in added)
    assert app.get("cart").lines == [{"id": "linen-01", "qty": 1}]

    runtime.call("cart", "add", id="linen-01", qty=2)
    assert app.get("cart").lines == [{"id": "linen-01", "qty": 3}]

    promo = runtime.call("cart", "promo_apply", code="harbor10")
    assert app.get("cart").promo == "HARBOR10"
    assert any(op.payload.get("message") == "HARBOR10 applied" for op in promo)
    assert any(op.pair == ("ui.dom", "morph") and op.payload["target"] == "cart" for op in promo)

    unknown = runtime.call("cart", "promo_apply", code="nope")
    assert app.get("cart").promo == ""
    assert any(op.payload.get("message") == "Code not recognised" for op in unknown)

    shown = runtime.call("cart", "show")
    assert shown == [go("/cart")]

    runtime.call("cart", "remove", id="linen-01")
    assert app.get("cart").lines == []


def test_start_here_result_orders_navigate_last_and_rejects_xor():
    scene = type(
        "Scene",
        (),
        {
            "play": lambda self: {
                "ok": True,
                "ops": [
                    {
                        "op": "transition.play",
                        "plan": {
                            "kind": "plan",
                            "root": {
                                "kind": "track",
                                "target": "#view",
                                "html": "<section id='view'>x</section>",
                            },
                        },
                    }
                ],
            }
        },
    )()
    with pytest.raises(Conflict, match="XOR"):
        Result().morph("#view", "<section/>").motion(scene).build()

    quiet = type(
        "Scene",
        (),
        {
            "play": lambda self: {
                "ok": True,
                "ops": [
                    {
                        "op": "transition.play",
                        "plan": {
                            "kind": "plan",
                            "root": {"kind": "track", "target": "#view", "role": "enter"},
                        },
                    }
                ],
            }
        },
    )()
    ops = (
        Result()
        .navigate("/cart")
        .morph("#view", "<p>ok</p>")
        .motion(quiet)
        .build()
    )
    assert [op["op"] for op in ops] == ["morph", "transition.play", "navigate"]
    assert ops[-1]["href"] == "/cart"


def test_single_op_return_is_normalized_to_a_list():
    class Box(Component):
        id = "box"

        def render(self):
            return "<div id='box'></div>"

        @action(caps=())
        def ping(self):
            return notify("hi")

    app = Behavior.boot()
    app.add(Box)
    paint, *ops = app.dispatch("box.ping")
    assert paint.pair == ("ui.dom", "morph") and ops == [notify("hi")]


def test_the_button_of_the_bind_snippet_keeps_its_args_in_a_browser():
    """The block of SNIPPETS.md builds its HTML by hand, so it must escape."""
    text = (Path(__file__).parents[1] / "docs/guides/SNIPPETS.md").read_text(encoding="utf-8")
    block = text.split('<a id="beh-bind"></a>')[1].split("```python\n")[1].split("```")[0]
    ns: dict = {"__name__": "snippet"}
    exec(block, ns)
    seen: dict = {}

    class Page(HTMLParser):
        def handle_starttag(self, tag, attrs):
            seen.update(attrs)

    Page().feed(ns["cart"].render())
    parts = {k: str(v) for k, v in ns["bind"](ns["cart"].add, sku="tee").items()}
    assert json.loads(seen["data-channel-args"]) == {"sku": "tee"}
    assert seen == {"id": "cart", **parts}


HOSTILE = "\"'<i>"


class _Row(str):
    """A list entry that is text and also a dict; the examples use both."""

    def __getitem__(self, key):
        return 1 if key == "qty" else HOSTILE


def _hostile(value, flag: bool):
    if isinstance(value, bool):
        return flag
    if isinstance(value, str):
        return HOSTILE
    return (_Row(HOSTILE),) if isinstance(value, (tuple, list)) else value


def _painting_examples():
    root = Path(__file__).parents[1]
    for path in sorted([*root.glob("*.md"), *root.glob("docs/**/*.md"), *root.glob("examples/*.py")]):
        text = path.read_text(encoding="utf-8")
        blocks = [text] if path.suffix == ".py" else re.findall(r"```python\n(.*?)```", text, re.S)
        # Later blocks of a page are fragments that lean on the first one's imports.
        ns: dict = {**vars(ux_behavior), "__name__": "example"}
        for block in blocks:
            if "(Component):" not in block or "</" not in block:
                continue
            for node in ast.parse(block).body:
                component = isinstance(node, ast.ClassDef)
                if component or isinstance(node, (ast.Import, ast.ImportFrom)):
                    exec(compile(ast.Module([node], []), str(path), "exec"), ns)
                if component and "render" in vars(ns[node.name]):
                    yield pytest.param(ns[node.name], id=f"{path.stem}-{node.name}")


@pytest.mark.parametrize("flag", [True, False])
@pytest.mark.parametrize("component", _painting_examples())
def test_the_examples_escape_the_text_they_paint(component, flag):
    """People copy these; text from an action or a database must stay text."""
    values = {**vars(component), **vars(component())}
    fields = {
        name: _hostile(value.default if isinstance(value, Field) else value, flag)
        for name, value in values.items()
        if isinstance(value, (Field, str, list, tuple)) and name != "id" and not name.startswith("__")
    }
    painted = object.__new__(component)
    vars(painted).update(fields)
    html = painted.render()
    assert HOSTILE not in html


def _pages_with_actions():
    root = Path(__file__).parents[1]
    for path in sorted([*root.glob("*.md"), *root.glob("docs/**/*.md")]):
        text = path.read_text(encoding="utf-8")
        blocks = [b for b in re.findall(r"```python\n(.*?)```", text, re.S) if "(Component):" in b]
        # KILL_UX_APP is history with old names, REFERENCE shows a class with "..." in it
        if blocks and path.stem not in ("KILL_UX_APP", "REFERENCE"):
            yield pytest.param(blocks, id=path.stem)


@pytest.mark.parametrize("blocks", _pages_with_actions())
def test_the_actions_of_the_examples_run(blocks):
    """Twice: a component can break itself in the first run."""
    app = Behavior.boot("Docs")
    # HOST_SEARCH and the components "results" and "preview" are the reader's own.
    ns: dict = {**vars(ux_behavior), "__name__": "example", "HOST_SEARCH": lambda q: [q]}
    shown = {}  # two examples of a page may show the same component: the last one runs
    for node in ast.parse("\n".join(blocks)).body:
        if isinstance(node, (ast.ClassDef, ast.Import, ast.ImportFrom)):
            exec(compile(ast.Module([node], []), "example", "exec"), ns)
        if isinstance(node, ast.ClassDef) and issubclass(ns[node.name], Component):
            if "render" not in vars(ns[node.name]):
                ns[node.name].render = lambda self: ""
            shown[ns[node.name].id] = ns[node.name]
    for cls in shown.values():
        app.add(cls)
    with app.trust():
        for name in app.actions() * 2:
            component, method = name.rsplit(".", 1)
            params = inspect.signature(getattr(app.get(component), method).__func__).parameters
            args = {p.name: "a" for p in params.values() if p.default is p.empty and p.name != "self"}
            try:
                asyncio.run(app.async_dispatch(name, **args))
            except ValidationError:
                pass  # the action read its arguments and refused them
            except KeyError as exc:
                assert re.search("unknown component id '(results|preview)'", str(exc)), name


def _actions_that_build_a_url():
    root = Path(__file__).parents[1]
    for path in sorted([*root.glob("*.md"), *root.glob("docs/**/*.md")]):
        for block in re.findall(r"```python\n(.*?)```", path.read_text(encoding="utf-8"), re.S):
            if "@action" not in block or "go(" not in block:
                continue
            body = ast.parse(block).body
            loose = [node for node in body if isinstance(node, ast.FunctionDef)]
            if loose:  # an action shown without its class
                body = [node for node in body if node not in loose]
                body += ast.parse("class Loose(Component):\n    id = 'loose'").body
                body[-1].body += loose
            for cls in (node for node in body if isinstance(node, ast.ClassDef)):
                for func in (node for node in cls.body if isinstance(node, ast.FunctionDef)):
                    calls = [n for n in ast.walk(func) if isinstance(n, ast.Call) and ast.unparse(n.func) == "go"]
                    if any(not isinstance(call.args[0], ast.Constant) for call in calls):
                        yield pytest.param(body, cls.name, func.name, id=f"{path.stem}-{cls.name}-{func.name}")


@pytest.mark.parametrize(("body", "cls", "method"), _actions_that_build_a_url())
def test_the_examples_keep_a_value_whole_in_a_url(body, cls, method):
    class Results(Component):  # the reader's own
        id = "results"

        def render(self):
            return ""

        @action(caps=())
        def reload(self):
            return None

    ns: dict = {**vars(ux_behavior), "__name__": "example"}
    exec(compile(ast.Module(body, []), "example", "exec"), ns)
    if "render" not in vars(ns[cls]):
        ns[cls].render = lambda self: ""
    app = Behavior.boot("Docs")
    app.add(Results)
    app.add(ns[cls])
    params = inspect.signature(getattr(app.get(ns[cls].id), method).__func__).parameters
    args = {name: f"{name}&x=1/#? é" for name, p in params.items() if isinstance(p.default, str)}
    with app.trust():
        ops = app.dispatch(f"{ns[cls].id}.{method}", **args)
    (href,) = [op.payload["href"] for op in ops if op.fq == "nav.push"]
    url = urlsplit(href)
    values = {*map(unquote, url.path.split("/")), *(value for _, value in parse_qsl(url.query))}
    assert args and set(args.values()) <= values
