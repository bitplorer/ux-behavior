# ux-behavior — API

<!-- mapped: 20907fb | paths: src/ux_behavior/__init__.py, src/ux_behavior/isolation.py -->
## Public exports (`ux_behavior.__all__`, src/ux_behavior/__init__.py:28-57)
| Name | Defined | Kind |
|---|---|---|
| `Behavior` | root.py:78 | composition root class |
| `Component`, `ComponentProtocol` | component.py:46, 20 | base class / runtime-checkable Protocol |
| `MorphState`, `RefState`, `UiState`, `PrefState`, `KeepState` | fields.py:105, 122, 140, 149, 159 | factory funcs returning `Field` |
| `DictBackend` | planes.py:53 | memory plane backend |
| `StateAPI` | state_api.py:23 | host plane policy |
| `action`, `bind` | action.py:281, 194 | decorator / attrs helper |
| `Op`, `update`, `notify`, `go`, `submit_outcome` | ops.py:12, 27, 32, 37, 42 | Ops |
| `open`, `close`, `select`, `confirm` | chrome.py:13, 23, 33, 41 | chrome macros (shadow builtin `open` on star-import) |
| `follow_up`, `Continuation` | events.py:47, 37 | continuations |
| `BehaviorError`, `AuthorityError`, `ContinuationError`, `ValidationError` | errors.py:6, 17, 21, 25 | errors |
| `__version__` | _version.py:1 | "0.4.1" |
- Frozen by `FROZEN_PUBLIC` (isolation.py:17-48); banned names (isolation.py:50-78).
- `Behavior` methods (not exports): `boot`, `add`, `get`, `components`, `actions`, `refresh`, `dispatch`, `async_dispatch`, `submit`, `async_submit`, `emit`, `async_emit`, `dispatch_verified`, `async_dispatch_verified`, `trust`, `preview`, `use`, `domain`, `region`, `attach`, `control`, `state`, `diagnostics`, `stamp`, `continuations`, `cores_available`, `plane_get/plane_set/ref_get/ref_set` (root.py:116-611).

## Wire door (`ux_behavior.wire.__all__`, src/ux_behavior/wire/__init__.py:20-34)
`attach`, `attach_info`, `attach_secret_problem`, `debug_requests_dev`, `DEBUG_TRUTHY`, `present`, `probe` (wire/attach.py:194, 51, 162, 79, 23, 47, 40); `compose`, `lower`, `as_selector`, `Conflict` (wire/compose.py:42, 31, 22, 18); `Result` (wire/result.py:24); `client_event` (wire/events.py:13). Not exported but imported by path: `wire.control.control_attrs/resolve_action_name` (wire/control.py:62, 22), `wire.channel_planes.*` (wire/channel_planes.py:10-110), `local.LocalRuntime` (local.py:16).

<!-- mapped: 20907fb | paths: src/ux_behavior/wire/attach.py, src/ux_behavior/root.py -->
## Env vars / config
| Name | Read at | Effect |
|---|---|---|
| `UX_CHANNEL_SECRET` | wire/attach.py:128 | Channel secret (first choice after `secret=`) |
| `UX_BEHAVIOR_SECRET` | wire/attach.py:129 | fallback secret |
| `REDIS_URL` | wire/attach.py:134, 245 | `ChannelConfig.production(secret).with_redis(url)`; requires explicit secret (attach.py:135-139) |
| `DEBUG` in {1,true,yes,on} | wire/attach.py:23, 79-85 | allows per-process random dev secret (attach.py:88-94, 145-150) |
| `UXCOMPOSE_STATE_STORE` (indirect, ux-channel) | ux-channel host/channel.py:399-403 | FileStateStore for session values when no REDIS_URL |
| `Behavior(...)` flags | root.py:81-98 | `strict_caps=True`, `client_risk=True`, `strict_control=False`, `strict_attach=False`, `developer_hints=False` |
| `attach(...)` kwargs | wire/attach.py:194-203 | `secret`, `path="/ux-channel"`, `region`, `uid`, `channel_planes=True` |
| `SubjectBags(cap=4096)` | planes.py:27 | LRU size for RefState and client mirror; not configurable via API (only `app._refs.cap`, tests/test_planes.py:214) |

<!-- mapped: 20907fb | paths: src/ux_behavior/wire/*.py, src/ux_behavior/action.py -->
## Wire protocol / routes registered
| Item | Value | Cite |
|---|---|---|
| Mount | `Channel.boot(asgi, config=cfg, path=path)`; default `/ux-channel` (routes owned by ux-channel) | wire/attach.py:199, 246 |
| Channel action | `ux_behavior.dispatch` (async; sync fallback), `refresh=[slot]`, `idempotent=False`, returns `None` | wire/attach.py:316-321, 332-353 |
| Region | uid `app.root` default, paints `behavior._region_render()` via `__render__(pretty=False)` or `str()` | wire/attach.py:16, 276-291 |
| Payload keys | `ux_action` (verb), `_trusted` dropped+logged; form/data merged, args win | wire/attach.py:17, 176-191 |
| Live control attrs | `wire.control(dispatch, trust={**args, ux_action}).as_ux_dom()` (no `sub=`) | wire/control.py:92-98 |
| Offline control attrs | `data_action`, `data_args` (sorted JSON), `data_cap=""` | wire/control.py:51-59 |
| bind/.ui attrs | `data-ux-action`, `data-channel-action`, `data-channel-args` (JSON, values str), `data-ux-arg-{k}` | action.py:179-190 |
| Op wire shapes | `{op:"morph",target,html,morph:"idiomorph"}`, `{op:"navigate",href}`, `{op:"log.append",...}`, `{op:"dispatch",name,target?,detail?,bubbles}` | wire/compose.py:31-39, wire/result.py:42, 48, wire/events.py:27-37 |
| Behavior Op pairs (stamp) | `kv.set/delete`, `log.append`, `ui.dom.morph/restore`, `nav.push` (+effects/search packs) | domains.py:8-17, 61-73 |
| Error mapping | `AuthorityError` -> `ActionError("unauthorized","not authorized")` (401) | wire/attach.py:29-37 |
- No JS ships in this repo; the client runtime is ux-channel's (`ux-channel.js`, referenced wire/events.py:4-5).

<!-- mapped: 20907fb | paths: src/ux_behavior/fields.py, src/ux_behavior/root.py, src/ux_behavior/planes.py, src/ux_behavior/state_api.py -->
## MorphState vs RefState (definitions, semantics, physical location)
| Aspect | MorphState | RefState |
|---|---|---|
| Factory | `MorphState(default, backend="session"|"client"|"store"|PlaneBackend, key, type, validate)` -> `Field(plane=backend)` (fields.py:105-119) | `RefState(default, type, validate, shared=False)` -> `Field(plane="ref")` (fields.py:122-137) |
| Sugar | `UiState`=session, `PrefState`=client, `KeepState`=store (fields.py:140-165) | — |
| Analogy | useState: dirty -> auto-morph (fields.py:3) | useRef: never auto-morphs (fields.py:4-6) |
| Dirty projection | included via `getattr` (root.py:69-71) | excluded (root.py:67-68) |
| Read path | `Field.__get__` -> `behavior.plane_get(plane, inst, fld)` (fields.py:85-86) -> backend; dict backends return MISSING if absent (root.py:156-160), others `backend.get(key, fld.default)` (root.py:161); MISSING -> `inst.__dict__.get(name, default)` (fields.py:87-89) | `behavior.ref_get` (fields.py:83-84): subject from `_visitor()`; none -> MISSING -> instance seed (root.py:168-170); else `SubjectBags.bag(subject)[cid.field]`, first read deep-copies the instance seed (root.py:171-185) |
| Write path | type guard + validate (fields.py:67-76, 92) -> `plane_set` (fields.py:95-98): preview refuses session/store (root.py:206-209); client risk check (root.py:211-212); no backend -> RuntimeError (root.py:213-222); `backend.set(key, v)` (root.py:223). Never mirrored into `inst.__dict__` once bound | `ref_set` (fields.py:99-100): no `_visitor` installed -> returns False -> `inst.__dict__` (root.py:193-194, fields.py:102); visitor installed but no subject -> `AuthorityError` (root.py:195-201); else bag write (root.py:202) |
| Key | session/store `{cid}.{name}`; client `key=` or name (fields.py:168-172, planes.py:82-88) | `{cid}.{name}` inside the subject bag (root.py:172, 202) |
| `shared=True` | n/a | `Field.__get__/__set__` skip Behavior entirely -> `inst.__dict__` (fields.py:82, 94, 102); one value per process for all visitors; `REF_SHARED` warn at `add` (root.py:332-341) |
| Unbound (no `_behavior`) | `inst.__dict__` (fields.py:89, 102) | `inst.__dict__` |

### Where each value physically lives
| Kind | Process memory object | Shared across processes? |
|---|---|---|
| MorphState session, offline | `StateAPI._memory.session.data` dict (state_api.py:28, planes.py:68) | no |
| MorphState session, attached | ux-channel `ch.state` via `st.session(key).set` -> `ch.draft.set("ui.@{subject}/{key}")` (channel_planes.py:24-32; ux-channel host/state_api.py:68-80, host/ssr_state.py:224-248, 487-511, host/outcomes.py:159-163). `ch.state` = MemoryStateStore default (ux-channel host/channel.py:292-295), RedisStateStore if `REDIS_URL` (:384-388), FileStateStore if `UXCOMPOSE_STATE_STORE` (:399-403) | only with Redis/File |
| MorphState client, attached | server mirror `ChannelClientBackend._mirror: SubjectBags` (channel_planes.py:45, 54-57) + op appended to `ChannelState.client._pending` list (channel_planes.py:59; ux-channel host/state_planes.py:140, 196-198); browser only if something drains `_pending` via `ChannelState.done()` (ux-channel host/state_api.py:111-122) — ux-behavior never calls it | no |
| MorphState store | `StateAPI._memory.store.data` unless Host `state.use("store", ...)` (state_api.py:39-61, 90-96); attach never replaces it (channel_planes.py:108) | only with Host backend |
| MorphState custom backend | `Field.custom_backend` object (fields.py:59-62, root.py:146-149) | backend-defined |
| RefState, offline / pre-attach | component instance `__dict__` (fields.py:102) | no |
| RefState, attached, with subject | `Behavior._refs: SubjectBags(cap=4096)` OrderedDict LRU under `threading.Lock` (root.py:106, planes.py:19-44) | no |
| RefState `shared=True` | component instance `__dict__` (fields.py:102) | no |

<!-- mapped: 20907fb | paths: src/ux_behavior/wire/attach.py, src/ux_behavior/wire/channel_planes.py -->
## wire/attach.py — how a Behavior attaches to ux-channel
1. Stores `region`/`uid` (attach.py:206-209); idempotent if `_wire` set (:211-215); `asgi=None` -> warn, None (:217-220).
2. `from ux_channel import Channel` or `CHANNEL_MISSING` (raise only if `strict_attach`) (:222-233).
3. `_attach_secret(secret, None, store_dev=True)`: explicit > `UX_CHANNEL_SECRET` > `UX_BEHAVIOR_SECRET`; public constant refused; REDIS_URL needs explicit secret; no secret without DEBUG refused; validated through `ChannelConfig` + `CapService` (:112-159, 235-242).
4. `Channel.boot(asgi, config=_channel_config(...), path)`; dev config = `ChannelConfig.development(secret, allow_memory_stores=True)` (:103-109, 244-256).
5. Planes BEFORE handlers: `try_install_channel_planes` fails closed -> `PLANES_INSTALL_FAILED` + raise (:258-274).
6. Region slot + `ux_behavior.dispatch` handler; async preferred, sync fallback (:276-353). Sets `behavior._dispatch`, `_wire`, `_region_uid` (:321, 353, 355-356).
7. Soft driver registration (:360-372, wire/drivers.py:8-42).

## wire/channel_planes.py and `channel_visitor()`
- `channel_visitor()` returns a closure reading `ux_channel.host.context.current_verified().subject` (channel_planes.py:10-21). It does NOT read ux-channel's `reading_as` contextvar (ux-channel host/ssr_state.py:77-96), so page GETs have no subject (documented shortcut channel_planes.py:13-14).
- `ChannelSessionBackend.get/set` -> `st.session(key, default).get(default)` / `.set(value)` (channel_planes.py:24-32). ux-channel resolves the subject itself (verified Cap subject, then `reading_as` for reads) (ux-channel host/ssr_state.py:500-508); no subject: read returns default copy (:206-211), write raises `NoSessionSubject` (401) (:200-204, 54-74).
- `ChannelClientBackend` (channel_planes.py:35-69): `get` -> per-subject mirror or MISSING; `set` -> mirror (if subject) + `st.client.set(key, value)`; push failure warns `CLIENT_PLANE_PUSH_FAILED` when diagnostics exist.
- `try_install_channel_planes` (channel_planes.py:72-110): requires `ssr_state.NoSessionSubject` (:81-86); `state(ch, allow=("ui.theme","ui.density"))` (:91); installs `behavior._visitor` (:92-93) — this is what makes RefState per visitor; installs session/client backends only if Host did not lock those planes (:95-106); `store` untouched (:108).

## Client mirror
- Server-side only: `ChannelClientBackend._mirror` (`SubjectBags`, per process, LRU 4096) holds the last value each subject set (channel_planes.py:45, 56-57). Reads without a subject return MISSING -> field default (channel_planes.py:49-52, fields.py:89).
- Toward the browser: `ClientPlane.set` builds a `signal_set(path, value)` op and appends it to a single per-Channel `_pending` list (ux-channel host/state_planes.py:174-198). Nothing in ux-behavior or in the stock dispatch path drains it (only `ChannelState.done()` does: ux-channel host/state_api.py:113), and the handler returns `None` (wire/attach.py:319). See RISKS.md.
- No JS in this repo; `bind()` only emits data attributes (action.py:156-191).

<!-- mapped: 20907fb | paths: src/ux_behavior/**/*.py -->
## Internal calls (main edges)
- `root` -> `fields.plane_storage_key`, `planes.SubjectBags/MISSING`, `state_api.StateAPI`, `validate.bind_action_args`, `events._arm/_disarm/_begin/_end`, `domains.default_table`, `diagnostics.Diagnostics`, `client_risk.check_client_write`, `ops.update` (root.py:19-36).
- `root.attach/control` -> lazy `wire.attach.attach`, `wire.control.control_attrs` (root.py:307-315).
- `fields.Field.__get__/__set__` -> `Behavior.plane_get/plane_set/ref_get/ref_set` (fields.py:78-102).
- `wire.attach` -> `root._FRAMEWORK_TRUST/_IGNORED_TRUST_LOG` (wire/attach.py:14), `wire.channel_planes`, `wire.drivers` (lazy, :260, :361).
- `wire.control` -> `action._action_instance/_action_verb_name/_is_action/_unwrap_action_fn`, `wire.attach.UX_ACTION_KEY` (wire/control.py:13-19).
- `wire.result` -> `wire.compose` (wire/result.py:21); `wire.compose` -> `ops.Op` (compose.py:12).
- `local` -> `root.Behavior` (local.py:13); `cli` -> `isolation.doctor` (cli.py:53); `isolation` -> `ux_behavior`, `domains` (isolation.py:151, 173).

<!-- mapped: 20907fb | paths: src/ux_behavior/wire/*.py -->
## ux_channel symbols imported by ux-behavior (all inside the door)
| Symbol | Import site | Use |
|---|---|---|
| `ux_channel.ActionError` | src/ux_behavior/wire/attach.py:35 | 401 mapping |
| `ux_channel.ChannelConfig` (`.production().with_redis()`, `.development(secret=, allow_memory_stores=True)`, `.secret`) | wire/attach.py:105-109, 156 | config |
| `ux_channel.CapService` | wire/attach.py:152 | secret validation |
| `ux_channel.Channel` (`.boot`, `.region`, `.on`, `.control(...).as_ux_dom()`, `.use`) | wire/attach.py:223, 246, 291, 316, 332; wire/control.py:95; wire/drivers.py:24-25 | live wire |
| `ux_channel.host.context.current_verified` | wire/channel_planes.py:16 | visitor subject |
| `ux_channel.state` (`st.session(k, d).get/.set`, `st.client.set`) | wire/channel_planes.py:78, 29, 32, 59, 91 | planes |
| `ux_channel.host.ssr_state` (`NoSessionSubject` presence check) | wire/channel_planes.py:79, 82 | version gate |
| `ux_channel.protocol.ops.dispatch` | wire/events.py:25 | client_event |

<!-- mapped: 20907fb | paths: pyproject.toml, ux-compose src/**, ux-channel python/src/**, ux-motion ux_motion/**, ux-valio ux_valio/** -->
## External usage
### Dependencies and pins
- Runtime: none (pyproject.toml:22). Extra `channel`: `ux-channel>=0.1` unpinned upper (pyproject.toml:26). CI live job installs ux-channel from git `main` unpinned (.github/workflows/pytest.yml:35).
- Consumer pin: ux-compose pins `ux-behavior @ git+...@f12321fa` (ux-compose/pyproject.toml:26) — 2 commits behind 20907fb, i.e. before #24 "keep RefState per visitor" (git log 20907fb).

### Sibling repos importing ux_behavior (`git grep origin/main`)
| Repo (origin/main) | Hits |
|---|---|
| ux-channel 97e5e7b | none |
| ux-motion 738c9ba | none |
| ux-valio a2f6fab | none |
| ux-compose 3c4befa | see below |

| ux-compose site | ux_behavior symbol |
|---|---|
| ux-compose/src/ux_compose/app.py:85, 92 | `Behavior`, `Behavior.boot(name, strict_caps=)` |
| ux-compose/src/ux_compose/app.py:119-120 | private `behavior._wire` reset to None |
| ux-compose/src/ux_compose/app.py:238, 266, 271, 283 | `Behavior.add`, `.trust()`, `.dispatch()`, `.control()` |
| ux-compose/src/ux_compose/component.py:22-27, 146 | `Component`, `MorphState`, `RefState`, `action`; `Component.__init__` |
| ux-compose/src/ux_compose/helpers.py:15-16 | `bind`, `notify`, `update`, `ux_behavior.ops.Op` |
| ux-compose/src/ux_compose/doctor.py:408 | `ux_behavior.wire.attach_secret_problem` |
| ux-compose/src/ux_compose/doctor.py:579; scaffold.py:123 | `ux_behavior.wire.debug_requests_dev` |
| ux-compose/src/ux_compose/surfaces.py:95, 98, 113 | private markers `_ux_behavior_action`, `_ux_behavior_caps` |
| ux-compose/src/ux_compose/wire/boot.py:44-45, 163 | private `behavior._wire` set directly; `Behavior.attach(asgi, ...)`; sets `behavior.strict_attach = True` (:162) |
| ux-compose/src/ux_compose/wire/caps.py:377 | `Behavior.dispatch_verified(name, payload)` |
| ux-compose/src/ux_compose/wire/boot.py:78, 95 | uses ux-channel `reading_as` for page GETs (fixes MorphState session reads, not RefState) |
