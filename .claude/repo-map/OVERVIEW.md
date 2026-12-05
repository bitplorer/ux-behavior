# ux-behavior — OVERVIEW

<!-- mapped: 20907fb | paths: pyproject.toml, README.md, AGENTS.md, DESIGN.md -->
## Purpose
- Product-behavior layer of the UX stack: `Component` + `@action` + MorphState/RefState fields -> a verified `list[Op]` (pyproject.toml:8, DESIGN.md:10, AGENTS.md "One-sentence contract").
- Owns behavior, Morph/Ref, `@action`, validation; must not own HTML construction or wire codecs (AGENTS.md layer table). Cap crypto, transport, session store belong to ux-channel.
- Version 0.4.1 (src/ux_behavior/_version.py:1, pyproject.toml:7).

<!-- mapped: 20907fb | paths: pyproject.toml, .github/workflows/*.yml -->
## Stack
| Item | Value | Cite |
|---|---|---|
| Python | >=3.14 (uses `ForwardRef.evaluate(type_params=)`) | pyproject.toml:11, src/ux_behavior/validate.py:123 |
| Runtime deps | none | pyproject.toml:22 |
| Optional | `channel = ux-channel>=0.1`; `dev = pytest>=8, pytest-asyncio>=0.23` | pyproject.toml:25-26 |
| Build | setuptools>=68, src layout, ships py.typed | pyproject.toml:1-3, 36-40 |
| Tests | pytest, `asyncio_mode=auto`, `pythonpath=src` | pyproject.toml:42-48 |
| Layer contracts | `[tool.codemap.layers]` + `[tool.codemap.layer_rules]` checked by the vendored `scripts/codemap.py` (not import-linter) | pyproject.toml:97-127, scripts/codemap.py:1016-1045 |

<!-- mapped: 20907fb | paths: pyproject.toml, src/ux_behavior/cli.py, src/ux_behavior/__init__.py, src/ux_behavior/wire/__init__.py -->
## Entry points
- CLI `uxbehavior` -> `ux_behavior.cli:main` (pyproject.toml:28-29, src/ux_behavior/cli.py:113): `doctor [--root] [--fail]` (cli.py:117-120), `new component NAME [--id --out --force]` (cli.py:125-130), `new action C.m [--out|--file --force]` (cli.py:132-137).
- Library: `from ux_behavior import ...` (src/ux_behavior/__init__.py:28-57); progressive wire door `from ux_behavior.wire import attach, compose, Result, ...` (src/ux_behavior/wire/__init__.py:20-34).
- Composition root: `Behavior.boot()` -> `add()` -> `attach(asgi)` -> `control()` / `dispatch()` (src/ux_behavior/root.py:79, 116, 317, 307, 312, 491).
- Example script: examples/harbor_cart_pilot.py:84-106 (offline via LocalRuntime).

<!-- mapped: 20907fb | paths: .github/workflows/pytest.yml, AGENTS.md, pyproject.toml -->
## Build / test / lint commands
| Command | Where | Notes |
|---|---|---|
| `pip install -e ".[dev]"` | .github/workflows/pytest.yml:16, AGENTS.md "Tests" | no Makefile in repo |
| `python scripts/codemap.py --check` | pytest.yml:18 | code-map freshness + layer rules |
| `pytest -q --ignore=tests/test_live_channel.py` | pytest.yml:20 | main CI job; ux-channel NOT installed, so channel tests skip |
| `uxbehavior doctor --fail` | pytest.yml:22 | isolation + frozen surface + banned tokens |
| live job: installs fastapi/httpx/uvicorn + ux-channel from git main, runs 3 files | pytest.yml:24-37 | test_b2_forged_cap, test_channel_cap_bypass, test_attach_secret_problem only |
| matrix suite | AGENTS.md "Tests" | test_examples_matrix, test_online_matrix, test_parity_extra, test_every_mode |
- No linter/formatter config (no ruff/mypy sections in pyproject.toml); `tests/test_no_unused_imports.py` is the bloat guard.
- CI: ubuntu-latest only (pytest.yml:9, 26).

<!-- mapped: 20907fb | paths: src/ux_behavior/**/*.py -->
## Modules (one line each)
| Module | Layer | Role |
|---|---|---|
| `__init__.py` | root | frozen `__all__` re-exports (src/ux_behavior/__init__.py:28-57) |
| `_version.py` | core | `__version__` (:1) |
| `action.py` | core | `@action` descriptor (`ActionMethod`/`BoundAction`), `.ui()`/`bind()` attrs (action.py:236, 202, 156, 194, 281) |
| `chrome.py` | core | overlay/select macros -> `kv.set`/`ui.dom.morph` Ops (chrome.py:13-43) |
| `client_risk.py` | core | refuse money-shaped client-plane keys (client_risk.py:10-22) |
| `component.py` | core | `ComponentProtocol` + `Component` base, auto id (component.py:20, 46, 66-70) |
| `diagnostics.py` | core | in-process event log + HINTS catalog (diagnostics.py:20, 115) |
| `domains.py` | core | domain packs + Op stamp (domains.py:8, 76, 133) |
| `errors.py` | core | `BehaviorError`/`AuthorityError`/`ContinuationError`/`ValidationError` (errors.py:6-40) |
| `events.py` | core | `follow_up` + contextvar-scoped continuations (events.py:19-27, 47) |
| `fields.py` | core | `Field` descriptor, `MorphState`/`RefState`/sugar (fields.py:24, 105, 122, 140-165) |
| `ops.py` | core | `Op` dataclass + `update/notify/go/submit_outcome` (ops.py:12-53) |
| `planes.py` | core | `SubjectBags` LRU, `DictBackend`, `MemoryPlanes`, key helpers (planes.py:19, 53, 67, 82) |
| `state_api.py` | core | `StateAPI` host plane policy (`use/reset/report`) (state_api.py:23-119) |
| `validate.py` | core | action arg binding + light type checks (validate.py:66) |
| `root.py` | behavior | `Behavior` composition root: registry, dispatch, trust, planes, continuations, stamp (root.py:78) |
| `local.py` | behavior | `LocalRuntime` test helper (local.py:16) |
| `wire/__init__.py` | wire | door re-exports (wire/__init__.py:20-34) |
| `wire/attach.py` | wire | secret policy, `Channel.boot`, region + `ux_behavior.dispatch` handler (wire/attach.py:194-374) |
| `wire/channel_planes.py` | wire | Channel session/client plane adapters + visitor source (wire/channel_planes.py:10, 24, 35, 72) |
| `wire/control.py` | wire | control attrs: Cap mint via Channel or offline attrs (wire/control.py:62) |
| `wire/compose.py` | wire | fold items to Channel wire ops, XOR law, nav-last (wire/compose.py:42, 90) |
| `wire/result.py` | wire | fluent `Result` builder over compose (wire/result.py:24) |
| `wire/events.py` | wire | `client_event` CustomEvent wire op (wire/events.py:13) |
| `wire/drivers.py` | wire | soft `channel.use(effects|search)` (wire/drivers.py:8) |
| `cli.py` | tooling | `uxbehavior` argparse CLI (cli.py:113) |
| `isolation.py` | tooling | doctor: import scan, banned tokens, frozen surface, stamp hygiene (isolation.py:96-181) |

<!-- mapped: 20907fb | paths: AGENTS.md, DESIGN.md, docs/adr/README.md -->
## Laws
| Law | Statement | Enforcement |
|---|---|---|
| Isolation | Only `ux_behavior/wire/*` may import `ux_channel`/`cek_*` (DESIGN.md:141, AGENTS.md "Isolation Law") | isolation.py:92-114 (doctor), pyproject.toml:125 |
| Cold import | `import ux_behavior` loads no Channel/CEK/wire (DESIGN.md:142) | root.py:307-315 lazy imports; layer_exceptions pyproject.toml:76-81 |
| XOR | one Result: `morph(T)` XOR `scene.enter(T, html=)` (DESIGN.md:143) | wire/compose.py:90-105 |
| Frozen public surface | `__all__` == FROZEN_PUBLIC; no `compose`/`lower` on top level (AGENTS.md "Public surface") | isolation.py:17-48, 135-147; tests/test_public_api.py |
| Caps | `caps=()` is explicit public opt-out; protected actions need trust (DESIGN.md:147) | root.py:388-406 |
| Pair identity / stamp | Op `(ns,name)`, name one token; undeclared pairs refused (DESIGN.md:148) | domains.py:20-24, root.py:599-611 |
| No sixth product / no synonyms | AGENTS.md "What not to invent"; DESIGN.md:145 | isolation.py:50-89 banned names/tokens |
| ADRs | docs/adr/README.md:6-11 points to DESIGN.md as the only binding ADR | — |

<!-- mapped: 20907fb | paths: pyproject.toml, src/ux_behavior/**/*.py -->
## ARCHITECTURE
```
                +-------------------------------------------------+
  root          | ux_behavior/__init__.py  (frozen __all__)       |
                +-------------------------+-----------------------+
                                          | imports
  tooling  +-----------------+            v
  cli.py --| isolation.py    |--> root, core        (tooling -> core, root)
           +-----------------+
                +-------------------------------------------------+
  wire          | wire/attach  channel_planes  control  compose   |  ONLY layer that
  (door)        | result  events  drivers                         |  imports ux_channel
                +-------------------------+-----------------------+
                     | wire -> behavior, core      ^ lazy (layer_exceptions)
                     v                             |  root.attach/control
                +-------------------------------------------------+
  behavior      | root.Behavior (registry, dispatch, trust,       |
                |   planes, RefState bags, continuations, stamp)  |
                | local.LocalRuntime                              |
                +-------------------------+-----------------------+
                                          | behavior -> core
                                          v
                +-------------------------------------------------+
  core (pure)   | fields  planes  state_api  action  validate     |
                | ops  chrome  events  domains  diagnostics       |
                | errors  client_risk  component  _version        |
                +-------------------------------------------------+
                                          |
  external      ux-channel (Channel.boot, Cap mint/verify, state(ch) session
  (optional)    store Memory/File/Redis, ClientPlane)  <- only via wire/*
```
- Layer map and allowed edges: pyproject.toml:97-127 (core=[], behavior=[core], wire=[behavior,core], tooling=[core,root], root=[behavior,core]).
- Accepted exceptions: root -> wire.attach / wire.control, lazy (pyproject.toml:76-81, root.py:308, 313).

<!-- mapped: 20907fb | paths: src/ux_behavior/fields.py, src/ux_behavior/root.py, src/ux_behavior/planes.py, src/ux_behavior/wire/channel_planes.py -->
## State: where each value physically lives (summary; detail in API.md / RISKS.md)
| Kind | Unattached (offline) | Attached to ux-channel |
|---|---|---|
| MorphState `session` (default, `UiState`) | `StateAPI._memory.session` DictBackend, per process, app-wide (state_api.py:28, planes.py:67-79) | Channel session store `ch.state` key `ui.@{subject}/{cid}.{field}` (channel_planes.py:24-32; ux-channel ssr_state.py:508); store = Memory (default) / File (`UXCOMPOSE_STATE_STORE`) / Redis (`REDIS_URL`) (ux-channel host/channel.py:295, 384-403) |
| MorphState `client` (`PrefState`) | memory DictBackend per process | server mirror `SubjectBags` in `ChannelClientBackend._mirror` (per process, per subject) + `signal.set` op queued on Channel `ClientPlane._pending` (channel_planes.py:45-59; ux-channel state_planes.py:140,197) |
| MorphState `store` (`KeepState`) | memory DictBackend per process, app-wide | unchanged: still process memory unless Host `app.state.use("store", ...)` (channel_planes.py:108) |
| RefState (default) | instance `__dict__` (fields.py:102) | per subject in `Behavior._refs: SubjectBags(cap=4096)` (root.py:106, 166-203, planes.py:27); no subject -> read instance seed, write raises (root.py:168-170, 196-201) |
| RefState `shared=True` | instance `__dict__` | instance `__dict__` (bypasses Behavior: fields.py:82, 94, 102) |
| Plain attributes | instance `__dict__` on the one shared component instance (root.py:318-321, 347) | same |

<!-- mapped: 20907fb | paths: src/ux_behavior/fields.py, src/ux_behavior/root.py, src/ux_behavior/wire/*.py, ux-channel python/src/ux_channel/host/{ssr_state,state_api,state_planes,channel}.py -->
## Two processes: ui worker renders page GETs, channel worker runs actions
Assumes both processes boot the same app and `attach()` with the same secret; page GET runs outside any verified Cap context. Full reasoning and citations in RISKS.md "Two-process state matrix".
| State kind | Page GET in ui worker after action ran in channel worker |
|---|---|
| MorphState session | correct value ONLY if (a) Cap was minted with `sub=` (stock `app.control()` does not: wire/control.py:95 -> write raises NoSessionSubject 401), (b) Channel store is shared (Redis/File; default Memory is per process: ux-channel host/channel.py:295), and (c) host paints the GET inside `reading_as(subject)` (ux-channel ssr_state.py:83-96, 503-504). Otherwise: field default (ssr_state.py:209-210). |
| MorphState client | always the field default: mirror is per process and keyed by verified subject only (channel_planes.py:48-52); fallback is instance `__dict__`/default (fields.py:89). |
| MorphState store | stale default (each process has its own DictBackend; root.py:156-160) unless Host installed a shared store backend. |
| RefState (non-shared) | stale seed/default: lives in the channel worker's `SubjectBags`; GET has no verified subject and `channel_visitor` ignores `reading_as` (channel_planes.py:13-19, root.py:168-170, fields.py:89). |
| RefState shared=True | the ui worker's own instance `__dict__` value (usually seed), never the channel worker's (fields.py:82, 102). |
| Plain attributes / continuations / diagnostics | per process; GET shows ui worker's own copy; continuations live in a request contextvar (events.py:25-27). |
