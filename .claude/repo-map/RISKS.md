# ux-behavior — RISKS

<!-- mapped: 20907fb | paths: src/ux_behavior/**/*.py, ux-channel python/src/ux_channel/host/**, ux-compose src/ux_compose/wire/boot.py -->
## Ranked risks
| # | Sev | Risk | Evidence |
|---|---|---|---|
| 1 | High | Stock `app.control()` mints Caps with no `sub=`, so in an attached app every write to the DEFAULT MorphState plane (session) and every RefState write fails with 401. Only hosts that mint with `ch.control(..., sub=)` themselves (ux-compose does) get working per-visitor state. | wire/control.py:92-95 (no `sub`); fields.py:108 (default `backend="session"`); ux-channel host/ssr_state.py:200-204 (`NoSessionSubject`); root.py:195-201; CHANGELOG.md:27-30; tests/test_refstate_wire.py:43 |
| 2 | High | Per-process in-memory state breaks multi-process: RefState lives in `Behavior._refs` SubjectBags (LRU 4096, process-local); page GETs never see it (no subject; `channel_visitor` ignores `reading_as`). Session MorphState only works across processes with Redis/File store AND `reading_as`. See matrix below. | planes.py:19-44; root.py:106, 166-185; wire/channel_planes.py:10-21; ux-channel host/channel.py:292-295 |
| 3 | High | KeepState / `backend="store"` defaults to one process-memory dict keyed `{cid}.{field}` with no subject: every visitor in a process reads and writes the SAME value (cross-visitor data leak), and other processes never see it. `attach()` does not replace it. | state_api.py:28, 90-96; planes.py:66-79; fields.py:168-172; wire/channel_planes.py:108 |
| 4 | High | Client plane (PrefState): each write appends a `signal.set` op to ONE `ClientPlane._pending` list per Channel; ux-behavior never drains it (only `ChannelState.done()` does) and the handler returns None -> unbounded growth, prefs never reach the browser, and any host `st.done()` / `client.flush()` would ship visitor A's ops to visitor B. Server mirror is per subject per process; page GET reads default. | wire/channel_planes.py:54-59, 48-52; ux-channel host/state_planes.py:140, 196-207; ux-channel host/state_api.py:111-122; wire/attach.py:319 |
| 5 | High | Ops returned by actions are discarded on the wire: the handler awaits `async_dispatch` and returns None; only region `app.root` is repainted. `notify`, `go`, `open/close/select` kv ops, validation `-error` morphs never reach the client in stock attach. | wire/attach.py:300-302, 316-319, 340, 351; root.py:408-419; docs/reference/WIRE.md:110 (admits) vs docs/internals/ARCHITECTURE.md:73 |
| 6 | High | One component instance per Behavior serves all visitors: plain attributes (non-Field) and `RefState(shared=True)` are process-wide shared mutable state (cross-visitor leak in one process, divergence across processes). Example code teaches plain attributes. | root.py:318-321, 347; fields.py:82, 94, 102; examples/harbor_cart_pilot.py:37-39, 51-56 |
| 7 | Med | `Diagnostics.events` list grows forever: info events on every `control()` mint, every continuation, every validation failure, every `trust()` enter/exit. Memory leak in long-running workers. | diagnostics.py:118, 140; wire/control.py:97; root.py:262, 267, 409, 434 |
| 8 | Med | Default attach store is memory: no `REDIS_URL` -> `ChannelConfig.development(..., allow_memory_stores=True)` and Channel `MemoryStateStore`, so session MorphState is per process; docs claim "sqlite or Redis". | wire/attach.py:107-109; ux-channel host/channel.py:292-295, 399-403; docs/reference/STATE.md:58; CHANGELOG.md:33 |
| 9 | Med | ux-compose binds `behavior._wire` directly for a pre-built/headless Channel, skipping `try_install_channel_planes`: session/client stay on shared memory planes and `_visitor` is unset (RefState app-wide). Private-attribute coupling. ux-compose also pins ux-behavior at f12321f, before #24. | ux-compose/src/ux_compose/wire/boot.py:40-45, 141-144, 170-178; ux-compose/pyproject.toml:26; wire/attach.py:258-274 |
| 10 | Med | `@action(caps=...)` names are never compared with anything: `_require_caps` only checks "has caps and trusted"; the wire passes `_FRAMEWORK_TRUST` for every Channel-verified call; `strict_caps=False` lets protected actions run untrusted without raising. | root.py:388-406; wire/attach.py:301, 340 |
| 11 | Med | `control()` silently degrades to offline attrs (no Cap) on mint failure or missing handler unless `strict_control=True`; `attach()` returns None (app keeps running offline) on missing ux-channel or `Channel.boot` failure unless `strict_attach=True`. | wire/control.py:81-90, 99-115; wire/attach.py:222-233, 247-256; root.py:88-89 |
| 12 | Med | In-place mutation of a MorphState value (`self.items.append(x)`) is not detected by dirty projection (shallow snapshot compares the same object) and, with a store that returns copies (Redis), is not persisted. | root.py:60-72, 442-443; wire/channel_planes.py:28-32 (PLAUSIBLE: depends on store returning copies) |
| 13 | Med | Continuations are scoped to the contextvars context of the request that armed them; no wire route for `emit`, so a follow-up cannot be emitted by a later HTTP request or another worker. | events.py:22-27, 133-156; wire/attach.py:316; tests/test_follow_up.py:142 |
| 14 | Low | `uxbehavior doctor --root PATH` crashes: argparse passes `str`, `doctor` calls `.rglob` on it. Untested. | cli.py:118, 55; isolation.py:177-178; tests/test_cli.py (no `--root`) |
| 15 | Low | Client-risk regex is unanchored: `cent` matches `ui.accent`, `percent`, `recent`; `pay`, `sku`, `total` similar -> legit prefs refused. Lines 23-28 are unreachable (same regex already raised). | client_risk.py:10-13, 18-28 |
| 16 | Low | Doctor import scan: skips any file whose absolute path contains `/wire/` (a checkout under a `wire` directory disables the scan); only line-start `import`/`from` is checked (`importlib.import_module("ux_channel")` passes). | isolation.py:92-93, 101-113 |
| 17 | Low | Per-process DEBUG dev secret: with `--workers>1`/`--reload` and no secret, Caps minted in one process fail in another (documented hint only). | wire/attach.py:88-94, 145-150; diagnostics.py:27-30 |
| 18 | Low | RefState LRU eviction silently resets a visitor to the seed; seed must be deep-copyable (RuntimeError on first read otherwise). | planes.py:40-41; root.py:174-184 |
| 19 | Low | `trust()` grant is inherited by tasks spawned inside the block for their lifetime. | root.py:252-267 |

<!-- mapped: 20907fb | paths: src/ux_behavior/fields.py, src/ux_behavior/root.py, src/ux_behavior/planes.py, src/ux_behavior/state_api.py, src/ux_behavior/wire/*.py, ux-channel python/src/ux_channel/host/{ssr_state,state_api,state_planes,outcomes,channel}.py -->
## Two-process state matrix (ui worker renders page GETs; channel worker runs actions)
Setup assumed: both processes import the same app, `Behavior.boot()`, `add()`, `attach(asgi)` with the same `UX_CHANNEL_SECRET` (otherwise Caps minted by the ui worker are rejected by the channel worker: wire/attach.py:88-94, 135-150). The page GET runs outside any Channel dispatch, so `current_verified()` is None. Action Cap minted with `sub=S` unless noted.

| State kind | Where the action's write lands (channel worker) | What the page GET shows (ui worker) | Why (citations) |
|---|---|---|---|
| MorphState session (`MorphState()`, `UiState`) | `ch.state` key `ui.@S/{cid}.{field}`; MemoryStateStore by default, Redis with `REDIS_URL`, File with `UXCOMPOSE_STATE_STORE` | Correct value via the ux-channel session store ONLY if store is shared (Redis/File) AND the host wraps the GET in `reading_as(S)` (ux-compose does). Memory store, or no `reading_as`: field default. With stock `app.control()` (no `sub=`) the write itself fails 401, so GET shows default. | channel_planes.py:28-32; ux-channel host/ssr_state.py:206-211, 224-248, 487-511, 83-96; host/outcomes.py:159-163; host/channel.py:292-295, 384-403; root.py:161 (non-dict backend returns `fld.default`, not MISSING); wire/control.py:95 |
| MorphState client (`PrefState`) | channel worker's `_mirror` bag for S + queued `signal.set` op in its `ClientPlane._pending` (never drained) | Field default. The mirror is per process and is read only with a verified subject; GET has none -> MISSING -> `inst.__dict__`/default. Same result even in a single process. | channel_planes.py:45-59; fields.py:87-89; ux-channel host/state_planes.py:196-198; host/state_api.py:113 |
| MorphState store (`KeepState`, `backend="store"`) | channel worker's `StateAPI._memory.store.data["{cid}.{field}"]` (app-wide, not per visitor) | Stale default (ui worker has its own empty dict -> MISSING -> instance/default). Correct only if Host did `app.state.use("store", shared_backend)` in both processes. | state_api.py:28, 90-96; root.py:156-160; fields.py:87-89; channel_planes.py:108 |
| MorphState custom `backend=obj` | whatever `obj.set` does | whatever `obj.get(key, default)` returns (correct if obj is shared, e.g. DB) | fields.py:59-62; root.py:146-149, 161 |
| RefState (non-shared) | channel worker `Behavior._refs.bag(S)["{cid}.{field}"]` (in-process LRU 4096). No subject -> AuthorityError 401, nothing stored | Stale seed/default: GET has no subject (`channel_visitor` reads `current_verified` only, not `reading_as`) -> `ref_get` MISSING -> instance `__dict__` seed. Same even in one process. | channel_planes.py:10-21; root.py:166-185, 193-203; fields.py:83-89; planes.py:19-44 |
| RefState `shared=True` | channel worker component instance `__dict__` | ui worker's own instance `__dict__` (seed, or whatever the ui worker itself last wrote); never the channel worker's value | fields.py:82, 94, 102; root.py:332-341 |
| Plain instance attributes | channel worker's shared component instance | ui worker's own instance (seed) | root.py:318-321; examples/harbor_cart_pilot.py:37-39 |
| Continuations (`follow_up`) | request contextvar of that dispatch only | n/a; not visible to any other request or process | events.py:22-27, 141-147 |
| Diagnostics / armed caps / `_components` | per process | per process | diagnostics.py:118; root.py:99 |
| Action response itself | Channel repaints region `app.root` in the channel worker inside the verified context (session/Ref/client mirror read as S there), so the action response looks right; the next full page GET from the ui worker can show older values ("flip-flop") | — | wire/attach.py:276-291, 316 |

<!-- mapped: 20907fb | paths: src/ux_behavior/**/*.py, tests/**/*.py, .github/workflows/pytest.yml -->
## Untested areas
- Real ux-channel plane path (`ChannelSessionBackend` against `state(ch)`, NoSessionSubject on session write): only fakes in tests/test_channel_planes.py:43-60; tests/test_refstate_wire.py and tests/test_live_channel.py need ux-channel and are not run in either CI job (.github/workflows/pytest.yml:20, 37).
- `wire/drivers.py:8-42` (no direct test).
- `doctor --root` (cli.py:118); `cli.py` error branches for bad names (cli.py:67-69, 84-89).
- Multi-process behaviour of any plane (no test spawns two workers).
- `ClientPlane._pending` growth / drain (no test).
- Windows: CI is ubuntu only (pytest.yml:9, 26).

## Dead / write-only code
- `client_risk.py:23-28` unreachable branch.
- `StateAPI.get/set/has` unused in src/tests (state_api.py:103-115); `DictBackend.has` (planes.py:62-63).
- `behavior._channel_state` write-only (wire/channel_planes.py:109); `behavior._driver_report` write-only (wire/drivers.py:18).
- `Diagnostics.has_warnings` unused (diagnostics.py:190); HINTS key `ATTACH_FAILED` never emitted (diagnostics.py:25).
- `Result.explain` alias (wire/result.py:65-67); redundant MISSING check (root.py:162-163).

## TODO / FIXME
- No TODO/FIXME/XXX/HACK in src/tests/scripts. Three documented `shortcut:` markers: fields.py:101, planes.py:22-24, wire/channel_planes.py:13-14.

## Security smells
- Store plane shared across visitors (risk 3); client `_pending` cross-visitor risk (risk 4); shared component instance (risk 6).
- Caps names not enforced (risk 10); silent offline degrade (risk 11).
- Session MorphState values persist in the Channel store (Redis/File) — no secrets in MorphState (docs/reference/STATE.md:58-59).
- Good: payload `_trusted` dropped and logged (root.py:50-57, wire/attach.py:176-191); trust sentinel by identity (root.py:41-44, 272-286); public dev secret refused (wire/attach.py:21, 132-133); 401 hides field names (wire/attach.py:29-37); `developer_hints=False` default hides bypass recipes (root.py:90, diagnostics.py:129-132); `data-ux-arg-*` names restricted to identifiers (action.py:142-153).

## OS-portability hazards
- `_in_wire_door` substring match on normalized path (isolation.py:92-93) — path-dependent result.
- CLI writes with explicit utf-8 (cli.py:49, 95, 99) and doctor reads utf-8 (isolation.py:103, 124): OK.
- CI never runs on Windows/macOS (pytest.yml:9).

<!-- mapped: 20907fb | paths: docs/**/*.md, CHANGELOG.md, AGENTS.md, src/ux_behavior/**/*.py -->
## Doc / code drift
| Doc claim | Code reality |
|---|---|
| docs/reference/WIRE.md:44-49: region (6), dispatch handler (7), then planes (8) | planes installed before region and handler (wire/attach.py:258-274 then 276-353) |
| docs/reference/WIRE.md:82: `PLANES_*_FALLBACK` warn | removed; attach raises `PLANES_INSTALL_FAILED` (wire/attach.py:262-272; CHANGELOG.md:35-41) |
| docs/internals/ARCHITECTURE.md:73: "list[Op] returned to Channel/Host for apply" | handler returns None; Ops dropped (wire/attach.py:319) |
| docs/internals/ARCHITECTURE.md:101: "plane fallback" degraded path | no fallback; fails closed (wire/channel_planes.py:72-86) |
| docs/reference/STATE.md:58, CHANGELOG.md:33: session values stored in "sqlite or Redis" | default Channel store is MemoryStateStore (ux-channel host/channel.py:292-295; wire/attach.py:109) |
| docs/reference/STATE.md:83: `type=int` "via isinstance check after resolving annotations" | Field guard is exact `type(value) is type_guard` (fields.py:68-69); isinstance is for action args (validate.py:151-152) |
| docs/reference/STATE_DEEP.md:98: "Behavior also mirrors locally for offline reads" | mirror is per verified subject; no subject -> MISSING -> default (wire/channel_planes.py:48-52) |
| diagnostics.py:97 hint `TRUST_OFF`: "strict_caps restored" | `trust()` never touches `strict_caps` (root.py:252-267) |
| Assumption that pyproject has import-linter contracts | layer contracts are `[tool.codemap.layers/layer_rules]` checked by scripts/codemap.py:1016-1045 (pyproject.toml:97-127) |
