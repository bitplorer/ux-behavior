# Component field state

> **Diátaxis:** reference · **Canonical:** `docs/reference/STATE.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## Canonical pair

| API | Effect | Analogy |
|-----|--------|--------|
| **MorphState** | Change may auto-morph when action returns `None` | `useState` |
| **RefState** | Remember only; never auto-morph | `useRef` |

```python
page  = MorphState("home")                                  # session
theme = MorphState("system", backend="client", key="ui.theme")
step  = MorphState(1, backend="store")
n     = MorphState(0, type=int)                             # no coerce
token = RefState(None)
```

Sugar: `UiState` (session), `PrefState` (client), `KeepState` (store).

## Dirty projection

On `return None`, Behavior compares public instance state **excluding RefState fields**.
If Morph fields changed → `refresh(component.id)` → `ui.dom.morph`.

## Storage planes

| Plane | Typical use | Default backend |
|-------|-------------|-----------------|
| `session` | UI navigation, menus | memory |
| `client` | Theme/density prefs | memory (Channel if attached) |
| `store` | Durable draft / Host kv: one value per app (every visitor), keyed `{component.id}.{field}` | memory (per `Behavior`) |
| `ref` | Internal only (RefState) | process memory: per visitor (verified Cap subject) once bound; instance `__dict__` with no visitor or `shared=True` |

RefState is a plain in-process attribute, never written to a store. With a
visitor (Channel attached and an action whose verified Cap has a subject)
each visitor gets its own value, starting from a deep copy of the instance
value (`__init__` seed or default). Seeds must be deep-copyable: a lock or
DB client seed raises a `RuntimeError` naming the field on a visitor's first
read; use `RefState(shared=True)` for locks and clients. A value assigned
inside an action is kept as is (no copy; in-place mutation works).
With no visitor (a plain host, startup, timers, background tasks, a page
GET paint) the value is the app-wide seed, but only until attach: once Channel is attached, a RefState
write with no subject raises `AuthorityError` (it would be read by every
visitor), like a session MorphState write. An attached host must give the
Cap a subject (`app.control(..., sub=visitor_id)`) for actions that write
RefState; without `sub=` the Cap carries none. `sub=` needs the host to set
`channel.registry.auth_resolver` (the request's visitor); without it every
such call fails with "capability subject requires an authenticated
principal". ux-compose's `_bind_visitors` is a working example. Writes
before attach seed the starting value. A timer or background task that
means one app-wide value uses `RefState(..., shared=True)`, which is always
app-wide: never for secrets or per-user input.

Visitors are kept in a bounded LRU per process; an evicted visitor starts
from the seed again. So never keep security counters (OTP attempts, rate
limits, lockouts) in RefState: eviction resets them. Use a Host DB.

### What a page load shows

- RefState is silent per-visitor scratch that lives in the process that ran
  the action. It is never persisted.
- Once a Channel is attached, a fresh page GET paints the RefState seed in
  every serve mode, even after the same visitor wrote a value. The GET has no
  verified Cap subject and may run in another process, so it never reads the
  per-visitor values. Not attached, RefState is one app-wide value. A
  `RefState(shared=True)` always shows its shared value.
- Once attached, each read of a non-shared RefState with no visitor
  (`render()` on a page GET, a timer) deep-copies the seed. Read it once
  into a local in `render()`. An in-place mutation there changes only that
  copy and is lost; the seed every visitor copies stays clean.
- A RefState value survives only across actions in the same process: the
  channel worker under ux-compose `serve dev`, or a single-process
  `serve prod`. Multi-worker hosts need sticky routing for it.
- Once a Channel is attached, PrefState (the client plane) also paints its
  default on a fresh page GET; the browser's signal holds the real value.
- Anything that must show on page load or survive a reload, a restart
  (`restart-channel`) or several workers goes in MorphState (session plane).
  Its store (memory, sqlite or Redis) is picked by the Channel.
- Never keep raw secrets in any state; pass them as the action argument.

`Behavior.add` records each `RefState(shared=True)` as an info-level
`REF_SHARED` entry in `app.diagnostics` (it is not printed to stderr).

Keys:

- session/store: `{component.id}.{field}`
- client: `key=` if set, else field name

### Host wiring

```python
app.state.use("store", my_backend)   # locks by default
app.state.report
```

Attach may set session/client to Channel backends only if **unlocked**.

### Client risk

Paths matching money-shaped names (`price`, `amount`, `qty`, …) refuse on client plane when `client_risk=True` (default).

## Write guards

| Param | Behavior |
|-------|----------|
| `type=int` | `type(value) is int` (via isinstance check after resolving annotations) |
| `validate=fn` | `value = fn(value)` may raise |

## Preview

```python
with app.preview():
    # session/store Morph writes → AuthorityError
    # client / Ref still writable
```
