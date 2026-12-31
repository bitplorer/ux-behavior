# Changelog

## Unreleased

### Added

- A host can refuse an action before its values are read, however it starts (`Component._before_action`). ux-compose
  uses it for `signed_in=`.
- `@action(uploads=...)` says which files the action takes. ux-behavior keeps it, and the host that registers the
  action applies it (ux-compose will). With `attach()` alone a file is refused, as before.
- A form as a parameter: `def join(self, form: Joining)`, where `Joining` is a dataclass with
  ux-valio fields. The caller sends its fields. A refusal names every field with a sentence for
  the visitor. The types of an action are read one time, not at every call. A field called `ctx`, `principal` or
  `ux_action`, or one that starts with `_`, is a `TypeError` at `@action`: no caller can fill it.
- Needs an ux-channel that exports `ux_channel.host.current_verified`; with an older one `attach()`
  raises. ux-behavior now uses only public names of ux-channel (ux-compose#272).
- `@action(once=True)` marks an action that must not run twice from one page,
  such as placing an order. Each Cap that `control()` mints for it works one time.
- `attach(asgi, rate_limit_per_minute=600, max_cap_age=1800)` sets fields of
  ux-channel's `ChannelConfig` (ux-compose#211). A name or value it refuses
  raises. The environment, the stores and the secrets are no settings.
- The extra `channel` takes ux-channel from GitHub, because it is not on PyPI yet.

### Added

- `MorphState(..., shared=True)`: one value for every visitor that the page shows. Until now shared data had to be a
  `RefState(shared=True)`, whose change is not painted. A check for "changed" reads the store once per component.

### Changed

- **Breaking:** needs an ux-channel where a Channel is made with `Channel(app, config=...)`. `REDIS_URL` and
  `UX_CHANNEL_STATE_FILE` together make `attach()` fail with ux-channel's message; before, the file was ignored.
- **Breaking:** `Behavior("Shop", ...)` makes a Behavior; `Behavior.boot(...)` is gone. The arguments are the same.
- What the visitor reads when values do not fit an action is a sentence (`Write a whole number.`), not a text for the
  author such as `expected int, got str`. That text is in the log and in `ValidationError.detail`.
- An action as text, such as `onclick=self.go`, `onclick=Cart.go` or `f"{self.go}"`, is a `TypeError` that says
  `**bind(self.go)`. Until now it gave a button that did nothing.
- **Breaking:** `attach()` drops `ctx`, `principal` and names that start with `_` from what a visitor sends, as
  ux-channel does for its own handlers. The same names in `dispatch(name, args={...})` are dropped too. What the app
  itself puts into `app.control(...)` still arrives.
- **Breaking:** an action that returns `None` or a notice paints its component also if no state changed. Before, an
  action that only wrote to the app's database left the old list on the page, without an error. Not painted: after
  `return []`, after an action that assigned a `RefState` and changed no `MorphState`, and a component whose
  `paints_after_action()` is `False`.
- **Breaking:** an action that changed its state and returned only a notice, `return notify("Saved")`, paints the
  component as well. Before, the visitor saw the notice and the old page until a reload, as in the first example of
  the README. Any other list of ops is sent as it is, and `return []` still paints nothing.
- **Breaking:** `app.add` raises `ValueError` for a second component with an id that is taken. Before, the second one
  replaced the first with only a diagnostic (`COMPONENT_REPLACE`, which is gone). Adding the same object again is fine.
- **Breaking:** an argument of type `int` refuses `True` and `False`, as `float` did, and as ux-channel does. Write
  `bool | int` for both.
- **Breaking:** `bind(Dialog.ask)`, on the class, raises `TypeError`. Before, it gave a button that no component
  answered. Bind the action of the component that was added.
- **Security, breaking:** an action can only assign state fields. `self.last = sku` on a plain attribute was
  silently one value for every visitor, and now raises `AttributeError` with the line to write.
  `lines = []` in the class body of a component with actions raises `TypeError` when the class is made, and so does a
  `functools.cached_property`.
- **Breaking:** changing a list or dict of a `MorphState` or a `RefState(shared=True)` in place, such as
  `self.lines.append(sku)`, raises `RuntimeError` in an action. Before, the visitor got a success and the
  change was lost. `self.lines = [*self.lines, sku]` and `self.lines += [sku]` work.
- **Security, breaking:** every argument of an action is checked against the type of
  its parameter: unions, `Annotated`, `Literal`, `NewType`, aliases and what is inside
  `list[...]` and `dict[...]`. Before, those let any value through. A parameter with no
  type, or `Any`, takes text, a number, a bool or None: write `items: list` for a list.
  `@action` raises `TypeError` for a type it cannot check.
- **Breaking:** `dispatch()` raises `ValidationError` for arguments that do not
  bind. Before, it returned morphs to `{action}.{field}-error`, an id that no page
  had. An action raises the same error for values it refuses:
  `raise ValidationError("Check the fields", fields={"email": "Invalid"})`. After
  `attach()` the visitor gets a failed Result with that message and those fields.
  The error has `.message` and no longer takes `hint=`.
- **Security:** `app.diagnostics.events` keeps the last 1000 events and cuts text over
  500 characters, also in the log. Before, it kept everything until the process ended.
- **Security, breaking:** `UX_CHANNEL_ENV` decides between production and
  development, and `DEBUG` only when it is not set. With `DEBUG=1` an app
  started as development although `UX_CHANNEL_ENV=production` was set.
- **Security:** `app.preview()` covers the calls made in its own request or task, as
  `trust()` does. Before, it was one switch for the whole app, so two previews at the
  same time could end each other's or leave it on.
- **Breaking:** a `Component` whose state field and action share a name is
  refused with a `TypeError` when the class is defined, also when one of them
  comes from a base or mixin. Before, one silently replaced the other. The same
  goes for a field or action defined twice in one class, one that a subclass
  replaces by a plain value or method, and one named `id`, `render` or
  `bind_behavior`. A subclass can still replace an action by an action, a field
  by a field or a property, and drop either with `name = None`.
- **Breaking:** `RefState(shared=True)` lives in the Channel's state store once a
  Channel is attached. Before, each process had its own value: under ux-compose
  `serve dev` a page showed the start value, with several workers each showed
  another one, and a restart lost it. It keeps text, numbers, lists and dicts;
  another value raises at the write. A change in place, such as
  `self.lines.append(...)`, is lost: assign a new list. Locks and clients go into
  a module variable.
- A stored value that does not fit the `type=` of its field gives the start value,
  logged once without the value. Before, a page could fail after a deploy that
  changed the type. A field with `type=tuple` gets its tuple back, not a list.
- **Breaking:** `self.save = ...` where `save` is an action raises
  `AttributeError`. Before, the action was gone for every visitor.

### Fixed

- Docs: eight modal and drawer examples named a field and an action `open`;
  the action is now `show`. The examples that called `close("modal...")` or built
  a list entry with `{{...}}` raised a `TypeError` when the action ran.
- Docs: five examples put a value into a URL as it is, so a search for `a&b` or
  an id with `/` led to another address. They use `urlencode` and `quote` now.
- A `MorphState` value set on an instance before `app.add(...)` is its start
  value on every backend. With Channel's session plane it was ignored and the
  class default showed; `RefState` and the memory plane already used it. The
  backend gets a copy, as `RefState` does, so it must be deep-copyable.
- **Security:** a state with nothing stored gives a copy of its start value for every kind of state. For the client
  and the store backend, and for all of them without a Channel, it was the start value itself: what one visitor changed
  in place, the next one saw. The start value of every state must be deep-copyable now. A `RefState` without a Channel
  stays one value for the app, and no longer changes the class.
- `app.control(..., sub=visitor_id)` mints the Cap with that visitor
  subject, like `ch.control(..., sub=)`. Before, stock `control()` Caps had
  no subject, so per-visitor writes through them were refused (401).
- Stock `attach()` no longer drops Ops silently. It still sends the region
  repaint (morphs of mounted components ride it), and the first time an
  action returns other Ops (`notify`, `go`, `open`/`close`/`select` kv,
  validation morphs to `{action}-error` / `{action}.{field}-error`, morphs
  to other targets) a `DISPATCH_OPS_DROPPED` warning names them in
  diagnostics and the log. Return those Ops from a Host `@ch.on` handler
  (docs/reference/WIRE.md).
- **Security:** a Cap for the stock wire handler must name its action, as
  `app.control(...)` does. One minted by hand without the name is refused as
  `bad_request`; before, the request chose the action (#31).
- **Security, breaking:** outside dev, `attach()` boots ux-channel with its
  production settings, also without `REDIS_URL` (#35). It used the development
  settings there. The secret needs 32 characters then, a Cap lives 15 minutes
  instead of 60, a push or WebRTC connection needs a ticket or an Origin, and
  an action POST needs the `X-Channel` header. `DEBUG=1` keeps the development
  settings.
- `attach(path=...)` mounts the Channel at that path. It was ignored: the
  routes stayed at `/ux-channel`.
- Once attached, a RefState read with no visitor (page GET `render()`,
  timer) returns a deep copy of the seed, so an in-place mutation there no
  longer changes the seed every visitor copies.
- `REF_SHARED` is an info diagnostic (still in `app.diagnostics`), not a
  warning printed to stderr for each shared field at every boot.

### Documented

- Once a Channel is attached, a fresh page GET paints the RefState seed
  (not `shared=True`, which shows its shared value) and the PrefState
  default in every serve mode, even after the same visitor wrote a value.
  The browser's
  signal holds the real PrefState value. RefState is silent per-visitor
  scratch in the process that ran the action: it survives only across
  actions in that process (the channel worker under `serve dev`, or
  single-process `serve prod`; multi-worker needs sticky routing). Values
  that must show on page load or survive a reload, restart or several
  workers go in MorphState (session plane; the Channel picks the memory,
  sqlite or Redis store). Never keep raw secrets in any state. See
  docs/reference/STATE.md.

### Breaking

- `RefState` is per visitor once the component is bound and a visitor is
  known (Channel attached: the verified Cap subject of an action). Each
  visitor's value lives in process memory and starts from a deep copy of
  the instance value (`__init__` seed or default), so seeds must be
  deep-copyable: a lock or DB client seed raises a `RuntimeError` naming the
  field; use `RefState(shared=True)` for those. A value assigned inside an
  action is kept as is (no copy, in-place mutation works) and is never
  written to a store. Visitors sit in a bounded
  LRU; an evicted visitor starts from the seed again, so never keep security
  counters (OTP attempts and the like) in RefState. Without Channel
  attached, RefState is app-wide, as before. Once attached, a read with no
  subject (page GET paint, timer) gets the app-wide seed, and a write with
  no subject raises `AuthorityError`. `app.control()` Caps carry no subject:
  mint Caps with `sub=` for actions that write RefState, and use
  `shared=True` for timers that mean one app-wide value. Over the wire an
  `AuthorityError` from an action becomes `ActionError("unauthorized",
  "not authorized")` (HTTP 401); the full text stays in the
  `DISPATCH_FAILED` diagnostic. A missing plane backend
  (`PLANE_NO_BACKEND`) now raises `RuntimeError`, not `AuthorityError`: it
  is a server misconfiguration and stays a 500 / `internal`.
- Under ux-channel #81+, the Caps that ux-behavior's own `app.control()`
  mints carry no subject, so per-visitor writes (session MorphState and,
  once attached, RefState) through them are refused. Mint Caps with a
  subject (`ch.control(..., sub=...)`), as ux-compose does.
  Use `RefState(..., shared=True)` for one app-wide value always;
  `Behavior.add` records `REF_SHARED` for each one. Never keep raw secrets in
  state: MorphState session values go to the channel session store (sqlite
  or Redis); use the action argument.
- `attach()` fails closed on the planes. It raises (diagnostic
  `PLANES_INSTALL_FAILED`, now an error) when ux-channel has no per-visitor
  session keys (`NoSessionSubject`, ux-channel #81+; the version number
  cannot tell old and new builds apart) or when `state(ch)` fails. It no
  longer keeps the process-wide memory planes with a warning. The
  `PLANES_NO_CHANNEL_STATE`, `PLANES_STATE_FAILED`, `PLANE_SESSION_FALLBACK`
  and `PLANE_CLIENT_FALLBACK` diagnostics are gone.
- The Channel client-plane mirror (`PrefState`) is keyed by the visitor
  subject and bounded like RefState. With no subject, a read gets the field
  default. `attach()` installs the planes before it registers the dispatch
  handler.
- A bound `MorphState` is no longer mirrored into the shared instance
  `__dict__`. One visitor's value could be read by another visitor whose
  plane had no value, and the dirty check compared against that mirror, so
  a second visitor's identical change did not morph. The dirty check now
  reads each field through its plane. Read fields by attribute, not
  `vars(inst)`.
- `_trusted=True` no longer grants trust. A payload `_trusted` value is
  dropped, and the trust argument accepts only the private sentinel.
  `dispatch(action, **body)` does not grant trust. After a Cap check, call
  `app.dispatch_verified(name, payload)` or
  `await app.async_dispatch_verified(name, payload)`.
  `app.trust()` is unchanged, and a task started inside it keeps trust for
  its whole life.
- `attach()` requires `UX_CHANNEL_SECRET` or `UX_BEHAVIOR_SECRET` outside
  dev. The published dev constant is refused even when passed explicitly.
- `dispatch`, `async_dispatch`, `submit`, `async_submit`, `emit`,
  `async_emit`, `dispatch_verified`, and `async_dispatch_verified` take
  their method parameters positionally. A payload key named `action` or
  `self` is caller data.
- A short or weak secret (one ux-channel refuses: too short for
  `CapService`, or below `ChannelConfig.production` strength when
  `REDIS_URL` is set) now raises `ATTACH_SECRET_REQUIRED` before
  `Channel.boot`, with ux-channel's message, in every mode.
  - Old: diagnostic `ATTACH_BOOT_FAILED`; `attach()` returned None, or
    with `strict_attach=True` re-raised ux-channel's `ValueError`.
  - New: diagnostic `ATTACH_SECRET_REQUIRED`; `attach()` raises
    `RuntimeError`, with or without `strict_attach`. `strict_attach=True`
    callers that caught `ValueError` for a short or weak secret now get
    `RuntimeError`.
- An unnamed posted key sent to an action that does not declare
  `**kwargs` is a validation error. The action does not run. Keys such
  as `is_admin` and `role` do not reach it.

### Added

- `ux_behavior.wire.attach_secret_problem(env=None, *, secret=None)`
  returns None when `attach()` would accept the secret config in `env`
  (any `Mapping[str, str]`, default `os.environ`), otherwise the message
  `attach()` raises with `ATTACH_SECRET_REQUIRED`. `attach()` calls the
  same check, so a pre-boot doctor and `attach()` cannot disagree. Length
  rules are not restated: the secret goes through the `ChannelConfig`
  attach boots with and ux-channel's `CapService`, and their message is
  passed on. Without ux-channel it returns a message.
- `app.dispatch_verified(name, payload)` and
  `await app.async_dispatch_verified(name, payload)` grant trust for that
  one call after a Cap check. A task started inside the action does not
  inherit the grant. The private sentinel stays off the public surface.
  The helpers are methods on the app, not package-level exports.
- `ux_behavior.wire.DEBUG_TRUTHY` and
  `ux_behavior.wire.debug_requests_dev(env=None)` publish the `DEBUG` dev
  switch that `attach()` uses. `env` is any `Mapping[str, str]` and
  defaults to `os.environ`. Other stack layers read the same switch from
  here instead of copying it. The private `_DEBUG_TRUTHY` and
  `_debug_requests_dev` are gone, with no alias.

### Security

- `attach()` no longer signs Caps with the published constant
  `dev-secret-key-32chars-minimum!!!!`. Outside dev that call raises
  (`ATTACH_SECRET_REQUIRED`) when no secret is configured. Dev is `DEBUG`
  in `1` / `true` / `yes` / `on` after strip + lower; this package has no
  other dev switch. In dev, a missing secret is one random per-process
  value with the same shape as `ChannelConfig.development()`. The constant
  is refused in every mode, including `UX_CHANNEL_SECRET` /
  `UX_BEHAVIOR_SECRET` and `ChannelConfig.production` when `REDIS_URL` is
  set. Reason: a Cap signed with that constant was accepted on a stock
  `attach()` that had no secret.
- `attach()` raises without a secret outside dev, so `UX_CHANNEL_SECRET`
  (or `UX_BEHAVIOR_SECRET`) must be set. A host without ux-channel still
  gets `None` from `attach()` when no secret is configured: the missing
  package is reported before the secret check.
- The public constant is refused even when passed explicitly.
- Dev Caps don't survive a restart. The per-process secret is minted once
  in that process and is not written anywhere. Set `UX_CHANNEL_SECRET`
  even in dev when using `--workers` greater than 1, `--reload`, or
  `REDIS_URL`. `REDIS_URL` with no configured secret raises even when
  `DEBUG=1`, because that store is shared by more than one process.
- `_trusted` in payloads is dropped, and the trust argument now takes the
  sentinel. `dispatch(action, **body)`, `submit(action, body)`, and an
  explicit `_trusted=True` / `"yes"` / `1` do not grant trust. An ignored
  body value is logged. `app.trust()` is unchanged. `wire/attach.py`
  passes the private sentinel only after Channel accepts the Cap. Reason:
  a host that spread request JSON into `dispatch` ran a capped action
  when the body contained `_trusted`.

### Fixed

- An omitted default is not type-checked. `b: Box = None` with `b` left
  out stays accepted, and the default is still passed to the action.
  Only values the caller actually passed are checked. Reason: resolving
  hints per parameter started rejecting defaults the caller never sent.
- Action argument checks resolve each parameter annotation on its own.
  `list[int]` stays a pass-through. One annotation that cannot be
  resolved no longer skips the other parameters, so `n: int` is still
  checked beside an unresolvable sibling. Reason: `get_type_hints()` on
  the whole callable raised for that one annotation, and the handler
  then dropped every hint.

## 0.4.1

### Removed — dead imports (no API change)

- Unused imports: `typing.Any` (`errors.py`), `typing.Mapping` and
  `planes.DictBackend` (`state_api.py`), `wire.compose.Conflict`
  (`wire/result.py`), plus unused imports and placeholder-less f-strings in tests.
- `tests/test_no_unused_imports.py` (stdlib only) keeps them gone.

### Kept on purpose

- `ComponentProtocol.__render__(pretty=False, **kw)` / `__async_render__` and the
  `Component` stubs keep `pretty` / `**kw`: they are the cross-library render
  protocol that ux-dom and ux-compose implement and call with `pretty=False`.
- `ActionMethod.__get__(obj, objtype=None)`: Python's descriptor protocol
  passes `objtype`; removing it would break class-level attribute access.

## 0.4.0

### Security (breaking)

- Attaching a Channel no longer disables the in-process Cap check.
  ``Behavior._require_caps`` used to return early whenever ``_wire`` was set, so
  any host code calling ``dispatch()`` on a capped action, for example an HTTP
  ``/act`` fall-through, ran it with no authority. Now only ``_trusted=True`` or
  ``strict_caps=False`` skips the check. The Channel handlers in
  ``wire/attach.py`` already pass ``_trusted=True`` after the Channel has
  verified the Cap, so the live path is unchanged. Migration: host code that
  dispatches a capped action after attach must go through the Channel
  (``submit_intent`` with a minted Cap) or pass ``_trusted=True`` on purpose.
- ``emit`` / ``async_emit`` no longer dispatch as trusted. A follow-up
  inherits the trust of the dispatch that armed it (stored on
  ``Continuation.trusted``), or the emitter's own ``app.trust()`` context.
  Migration: a public action that arms a protected finish needs the trusted
  host (e.g. a verified webhook) to emit inside ``app.trust()``.
- ``trust()`` is per context (contextvar), not a flip of the shared
  ``strict_caps``. Concurrent async requests outside the block stay checked,
  and ``strict_caps`` reads the same inside and outside.
- Continuations are single-use per context: the first ``emit`` disarms the
  event, and a second ``emit`` in that context raises ``ContinuationError``.
  Tasks forked after arming each hold their own copy, and separate requests
  cannot replay each other's follow-ups. Delivery is at-most-once: the event is
  removed before its action runs, so it is lost if the action fails or is
  refused. This is intentional, so a refund never runs twice. Only trusted host code may
  expose ``emit`` (see docs/reference/SECURITY.md).

### Changed

- Python floor raised to ≥3.14 (matches ux-compose / ux-dom). Classifiers are
  3.14-only.

### Removed

- Unused ``wire/caps.py`` ``CapMachine`` (OWNER-WRONG Cap crypto clone; zero
  importers). Cap mint/verify stays Channel. Absence-locked.

### Fixed

- ``bind_action_args`` binds the @action function, not ``BoundAction.__call__(*args, **kwargs)``.
  ``apply_defaults`` filling VAR_POSITIONAL as ``args=()`` made ``tick()`` raise
  ``unexpected keyword argument 'args'``. Channel ``args=dict`` unpacks unless
  the action declares a product parameter named ``args``.

### Wire

- `ux_behavior.wire.client_event` — Host-only Channel `{op: "dispatch"}` helper for CustomEvent. Not on the frozen public surface.

## 0.3.2

### Restore

- Full `Behavior` composition root (`src/ux_behavior/root.py`) restored after a truncated write in 0.3.1.

### Polish

- Diagnostics `HINTS` restored for every attach / control / plane code still emitted (dropped during the truncated 0.3.1 pass).
- `developer_hints=False` (default): Cap 403 text and diagnostic hints never include `trust()` / `_trusted` recipes.
- `strict_attach=True` fails closed when `ux-channel` is missing, not only on `Channel.boot` failure.
- LICENSE (MIT) and `.gitignore`.
- START.md and API.md aligned with MorphState / `developer_hints`.

## 0.3.1

### Polish

- README rewritten as the single entry point (mental model, docs map, install, tests).
- Optional extra: `pip install "ux-behavior[channel]"`.
- CLI `new action` stub uses a clear docstring (no TODO noise).
- Documentation index aligned with patterns, mode matrix, offline/online parity.
- Package metadata: Documentation URL, pytest warning filter.

### Tests (cumulative)

- Offline examples matrix, online HTTP matrix, parity extras, every-mode sync/async × Caps.

## 0.3.0

- Follow-up / emit continuations.
- Caps posture + strict offline defaults.
- Dual sync/async dispatch, submit, emit.
- Diagnostics with actionable hints.
- MorphState / RefState + plane backends.
- Chrome Ops, validation morphs, client-risk guards.
