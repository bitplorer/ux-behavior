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
| `store` | Durable draft / Host kv | memory |
| `ref` | Internal only (RefState) | process memory: per visitor (verified Cap subject) once bound; instance `__dict__` with no visitor or `shared=True` |

RefState is a plain in-process attribute, never written to a store. With a
visitor (Channel attached and an action whose verified Cap has a subject)
each visitor gets its own value, starting from a deep copy of the instance
value (`__init__` seed or default). Seeds must be deep-copyable: a lock or
DB client seed raises a `RuntimeError` naming the field on a visitor's first
read; use `RefState(shared=True)` for locks and clients. A value assigned
inside an action is kept as is (no copy; in-place mutation works).
A page GET has no verified Cap; when the host binds its visitor with
ux-channel's `reading_as(subject)` (ux-compose does), a RefState read returns
that visitor's value, as session MorphState reads do. Reads only: a write
inside `reading_as` with no verified Cap subject still raises.
With no visitor (a plain host, startup, timers, background tasks, a page
GET paint without `reading_as`) the value is app-wide, but only until attach: once Channel is attached, a RefState
write with no subject raises `AuthorityError` (it would be read by every
visitor), like a session MorphState write. `app.control()` Caps carry no
subject, so an attached host must mint its Caps with `sub=` (for example
`ch.control(..., sub=visitor_id)`) for actions that write RefState. Writes
before attach seed the starting value. A timer or background task that
means one app-wide value uses `RefState(..., shared=True)`, which is always
app-wide: never for secrets or per-user input.

Visitors are kept in a bounded LRU per process; an evicted visitor starts
from the seed again. So never keep security counters (OTP attempts, rate
limits, lockouts) in RefState: eviction resets them. Use a Host DB.

Per-visitor RefState is process-local. It is lost when the process that ran
the action restarts (for example `restart-channel`), and it is not shared
across workers. Under ux-compose `serve dev`, actions run in the channel
process and page GETs render in the ui process, so a page load paints the
seed there; only a single-process host (`serve prod`) paints the visitor's
own value on a page GET. For state that must survive a reload or show on page
load in every setup, use MorphState (session plane, the shared store).

`Behavior.add` records each `RefState(shared=True)` as an info-level
`REF_SHARED` entry in `app.diagnostics` (not printed to stderr).

MorphState session values are stored in the channel session store (sqlite
or Redis), so never keep raw secrets in state; use the action argument.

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
