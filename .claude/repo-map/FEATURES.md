# ux-behavior — FEATURES

<!-- mapped: 20907fb | paths: src/ux_behavior/**/*.py, tests/**/*.py -->
## Feature -> files -> tests
| Feature | Source | Tests |
|---|---|---|
| Component base, auto id, protocol | src/ux_behavior/component.py:20-99 | tests/test_refresh.py, tests/resilience/test_ownership_isolation.py |
| `@action` decorator, sync/async, return normalization | src/ux_behavior/action.py:24-52, 236-309 | tests/test_dispatch.py, test_async_validate.py, test_bound_action_positional.py, test_instance_payload.py |
| UI binding attrs `.ui()` / `bind()` | action.py:140-199 | tests/test_action_ui.py |
| Registry `add/get/components/actions` | src/ux_behavior/root.py:317-386 | test_dispatch.py, test_characterization_documented_usage.py |
| Dispatch pipeline (sync/async, submit, verified) | root.py:491-577 | test_dispatch.py, test_dispatch_verified.py, test_every_mode.py, test_submit_positional.py, test_wire_payload_keys.py, test_payload_reserved_keys.py |
| Arg binding + type checks | src/ux_behavior/validate.py:66-159 | test_bind_action_args.py, test_b1_annotation_scope.py, test_b1_omitted_default.py, test_unnamed_key_validation.py, test_posted_keys_dropped.py |
| Validation errors -> `{action}.{field}-error` morphs | root.py:408-419, errors.py:25-40 | test_async_validate.py |
| Dirty projection (auto-morph on `return None`) | root.py:60-72, 441-443, 362-370 | test_dispatch.py, test_client_dirty.py, test_morph_ref.py |
| MorphState planes + sugar | src/ux_behavior/fields.py:24-165 | test_planes.py, test_morph_ref.py, test_client_dirty.py |
| RefState per visitor + `shared=True` | fields.py:122-137, root.py:166-203, planes.py:19-44 | test_planes.py:128-238, test_channel_planes.py:106-122, test_refstate_wire.py (needs ux-channel; not run in CI) |
| Host plane policy `app.state.use/reset/report` | src/ux_behavior/state_api.py:23-119 | test_state_api.py |
| Client-plane money guard | src/ux_behavior/client_risk.py:10-28, root.py:211-212 | test_async_validate.py |
| Preview mode (no session/store writes) | root.py:206-209, 241-250 | test_async_validate.py, test_planes.py:152-154 |
| Caps + trust (`trust()`, `_trusted` sentinel) | root.py:40-57, 252-286, 388-406 | test_b3_trusted_payload.py, test_trust_scope.py, test_verified_concurrency.py, test_channel_cap_bypass.py |
| Continuations `follow_up` / `emit` | src/ux_behavior/events.py:19-167, root.py:467-489, 579-597 | test_follow_up.py, test_trust_scope.py |
| Domain stamp | src/ux_behavior/domains.py:8-138, root.py:288-299, 599-611 | test_domains.py |
| Chrome macros open/close/select/confirm | src/ux_behavior/chrome.py:13-43 | test_examples_matrix.py, test_parity_extra.py |
| Diagnostics catalog | src/ux_behavior/diagnostics.py:20-200 | test_diagnostics.py |
| Live attach to ux-channel | src/ux_behavior/wire/attach.py:194-374 | test_attach.py, test_attach_sync_fallback.py, test_b2_attach_secret.py, test_b2_forged_cap.py, test_live_channel.py (CI ignores) |
| Secret policy + preflight | wire/attach.py:79-173 | test_attach_secret_problem.py, test_b2_attach_secret.py, test_wire_debug.py |
| Channel plane adapters | src/ux_behavior/wire/channel_planes.py:10-110 | test_channel_planes.py (fake ux_channel modules) |
| control() attrs (Cap mint / offline) | src/ux_behavior/wire/control.py:22-115 | test_live_channel.py, test_characterization_documented_usage.py |
| compose / lower / Result (XOR, nav-last) | src/ux_behavior/wire/compose.py:18-120, wire/result.py:24-67 | test_compose.py, test_result.py |
| client_event | src/ux_behavior/wire/events.py:13-37 | test_client_event.py |
| Domain drivers | src/ux_behavior/wire/drivers.py:8-42 | none direct (see RISKS.md) |
| LocalRuntime | src/ux_behavior/local.py:16-41 | test_local.py |
| CLI doctor / scaffold | src/ux_behavior/cli.py:52-140, isolation.py:96-181 | test_cli.py, test_doctor.py, test_public_api.py |
| HTTP parity (stdlib server, no Channel) | tests only | test_online_matrix.py, test_parity_extra.py |

<!-- mapped: 20907fb | paths: src/ux_behavior/{component,fields,action,root,validate,events}.py, src/ux_behavior/wire/{attach,control,channel_planes}.py -->
## Workflow 1: define component -> render -> client event -> action -> state change -> ops back (live)
1. Author subclasses `Component`, declares fields (`MorphState`, `RefState`) as class-level `Field` descriptors (fields.py:64-65 `__set_name__`), methods with `@action(caps=...)` -> `ActionMethod` (action.py:281-309). `id` auto = class name lower (component.py:66-70).
2. `app = Behavior.boot()` probes cores (root.py:116-144); `app.add(Cls)` instantiates once, warns `REF_SHARED` per shared RefState, binds `_behavior`, stores in `_components` (root.py:317-348). One instance serves every visitor.
3. `app.attach(asgi)` -> wire/attach.py:194: secret resolve (:235-242) -> `Channel.boot(asgi, config, path="/ux-channel")` (:244-246) -> `try_install_channel_planes` installs `ChannelSessionBackend`/`ChannelClientBackend`, sets `behavior._visitor = channel_visitor()` (:258-274; channel_planes.py:88-106) -> region `app.root` paint (:276-291) -> Channel action `ux_behavior.dispatch` registered with `refresh=[slot]` (:316-321) -> `_wire` set (:355).
4. Render: host paints; `control(action, **args)` -> `wire.control(dispatch, trust={..., ux_action: name})` -> Cap attrs (wire/control.py:92-98). No `sub=` is passed. `bind()`/`.ui()` give `data-ux-action`/`data-channel-action`/`data-channel-args` (action.py:179-190).
5. Client event: browser posts Intent `{action: "ux_behavior.dispatch", args, cap}`; Channel verifies Cap, sets verified context, calls `dispatch_async(ctx, ux_action, **args)` (wire/attach.py:316-319).
6. `_run_dispatch` strips `ux_action`/`_trusted`, merges form (attach.py:176-191), calls `behavior.async_dispatch(name, _trusted=_FRAMEWORK_TRUST, ...)` (attach.py:300-302).
7. Dispatch: `_take_trust` (root.py:272-286) -> `_resolve` "cid.method" (:453-465) -> `_require_caps` (:388-406) -> `bind_action_args` (validate.py:66-103; error -> morph ops root.py:501-502) -> `_begin_follow_ups` -> snapshot `_public_state` (:60-72) -> run method (:524-527).
8. State change inside method: `self.x = v` -> `Field.__set__` (fields.py:91-102): type/validate guard -> MorphState `plane_set` (root.py:205-223 -> backend.set; session needs verified subject else ux-channel `NoSessionSubject`) ; RefState `ref_set` -> `SubjectBags` (root.py:187-203).
9. Finish: arm continuations (root.py:432-439) -> `return None` and snapshot changed -> `refresh(cid)` -> `[update(cid, render())]` (root.py:441-443, 362-370) -> `_check_stamp` (:599-611).
10. Ops back: the wire handler returns `None` (attach.py:319); the returned `list[Op]` is dropped and Channel re-paints region slot `app.root` (`refresh=[slot]`, attach.py:316) in the action's verified context. Errors: `AuthorityError` -> `ActionError("unauthorized")` 401 (attach.py:29-37), else `DISPATCH_FAILED` + re-raise (:303-312).

<!-- mapped: 20907fb | paths: src/ux_behavior/root.py, src/ux_behavior/local.py, src/ux_behavior/fields.py -->
## Workflow 2: offline / in-process
1. `Behavior.boot()`; `add(Cls)`; optional `app.state.use("store", kv)` (state_api.py:39-61).
2. `app.dispatch("cid.method", **kw)` or `LocalRuntime.call(cid, method, **kw)` (local.py:33-35). Protected actions need `with app.trust():` (root.py:252-267) or `dispatch_verified` (root.py:537-545).
3. Fields write to `MemoryPlanes` (planes.py:67-79); RefState to instance `__dict__` (`_visitor is None`, root.py:193-194).
4. Returns `list[Op]` directly (root.py:510).

<!-- mapped: 20907fb | paths: src/ux_behavior/events.py, src/ux_behavior/root.py -->
## Workflow 3: continuation
`@action` calls `follow_up("paid", "orders.confirm", args_from=...)` (events.py:47-78) -> collected in `_pending` contextvar (events.py:19-21) -> `_finish` arms a copy with the call's trust (root.py:432-433, events.py:141-147) -> later `app.emit("paid", **slots)` in the same contextvars context resolves args (root.py:467-489), disarms (single use, :586), dispatches with inherited trust only (:588-589). No wire route exists for emit (attach.py registers only `ux_behavior.dispatch`, :316).

<!-- mapped: 20907fb | paths: src/ux_behavior/wire/compose.py, src/ux_behavior/wire/result.py -->
## Workflow 4: host-built live Result
`Result().morph("#view", html).motion(scene).navigate("/x").build()` (wire/result.py:30-63) -> `compose` flattens dicts / `ui.dom.morph` Ops / Scenes (compose.py:42-81) -> `_reject_overlap` raises `Conflict` (compose.py:90-105) -> nav ops last (compose.py:84-87). Host returns it from its own `@ch.on` handler (docs/reference/WIRE.md:93-100).

<!-- mapped: 20907fb | paths: src/ux_behavior/cli.py, src/ux_behavior/isolation.py -->
## Workflow 5: doctor
`uxbehavior doctor --fail` -> `isolation.doctor()` (cli.py:52-62) -> frozen surface vs `__all__` (isolation.py:135-147) -> stamp hygiene (:150-169) -> import scan skipping `/wire/` paths (:92-114) -> banned tokens (:117-132) -> exit 1 on violations.
