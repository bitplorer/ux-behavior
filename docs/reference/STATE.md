# Component field state

> **Diátaxis:** reference · **Canonical:** `docs/reference/STATE.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## Canonical pair

| API | Effect | Analogy |
|-----|--------|--------|
| **MorphState** | Change may auto-morph when action returns `None` | `useState` |
| **RefState** | Remember only; never auto-morph | `useRef` |

Two questions choose the field. Both have the same two answers:

| | It is the visitor's own | It is everybody's |
|---|---|---|
| **The page shows it** | `MorphState(start)` | `MorphState(start, shared=True)` |
| **The page does not show it** | `RefState(start)` | `RefState(start, shared=True)` |

```python
page  = MorphState("home")                                  # session
theme = MorphState("system", backend="client", key="ui.theme")
step  = MorphState(1, backend="store")
n     = MorphState(0, type=int)                             # no coerce
token = RefState(None)
```

Sugar: `UiState` (session), `PrefState` (client), `KeepState` (store).

## What an action may write

One instance of a component serves every visitor. So in an action only a state field can be
assigned, and anything else raises at its line, in production too:

```python
class Cart(Component):
    lines = MorphState([])

    @action(caps=())
    def add(self, sku: str = ""):
        self.lines = [*self.lines, sku]
        # self.lines.append(sku)   RuntimeError: a change in place is not kept
        # self.last = sku          AttributeError: every visitor would see it
```

- `self.lines += [sku]` is an assignment and works. To sort or cut a list for yourself, copy it: `list(self.lines)`.
- Private names (`self._last`) are no exception. For one value that everybody has, write
  `shared=True`. A cache, a lock or a client belongs in a module variable.
- `__init__` and code at the start of the app may assign any attribute.
- `lines = []` in the class body of a component with actions raises `TypeError` when the class is made. A constant has
  an upper-case name: `SIZES = ["s", "m"]`.
- A per-visitor `RefState` is an object of this process: a change in place is kept there.

A `functools.cached_property` in such a class raises too: the value for the first visitor would stay for all. Write
`@property`.

The check does not see these, so avoid them in an action:

- what is changed in an object that `__init__` or the start of the app put on the component: a list
  (`self.log.append(...)`), a helper (`self.helper.last = ...`), or a component that was not added to the app, whose state
  fields have one value for everybody as well;
- a class attribute (`type(self).last = ...`), `vars(self)[...]` and `object.__setattr__`;
- a `threading.Thread` or `loop.run_in_executor` that the action starts. `asyncio.to_thread` and a task are seen;
- a set or an object of your own that is changed inside a state field;
- a component that does not inherit `Component`.

## Dirty projection

On `return None`, or if the action returns only notices, Behavior compares public instance state **excluding RefState fields**.
If Morph fields changed → `refresh(component.id)` → `ui.dom.morph`.

## Storage planes

| Plane | Typical use | Default backend |
|-------|-------------|-----------------|
| `session` | UI navigation, menus | memory |
| `client` | Theme/density prefs | memory (Channel if attached) |
| `store` | Durable draft / Host kv: one value per app (every visitor), keyed `{component.id}.{field}` | memory (per `Behavior`) |
| `ref` | Internal only (RefState) | process memory: per visitor (verified Cap subject) once bound; instance `__dict__` with no visitor. `shared=True`: the Channel's state store once attached |

A field with nothing stored gives a deep copy of its start value, in every plane, so a change in place by one
visitor stays theirs. A start value that cannot be copied raises a `RuntimeError` that names the field.

RefState without `shared=True` is a plain in-process attribute, never written to a
store. With a
visitor (Channel attached and an action whose verified Cap has a subject)
each visitor gets its own value, starting from a deep copy of the instance
value (`__init__` seed or default). Seeds must be deep-copyable: a lock or
DB client seed raises a `RuntimeError` naming the field on a visitor's first
read; keep locks and clients in a module variable. A value assigned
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
means one app-wide value uses `RefState(..., shared=True)`.

### One value for everyone: `shared=True`

`MorphState(..., shared=True)` and `RefState(..., shared=True)` are always app-wide. Once a Channel is attached it
lives in the Channel's state store, so every worker sees it and a restart keeps
it. Before that it is an attribute of the instance, and what was written then is
the start value.

- A changed `MorphState(shared=True)` paints the page of the visitor who changed it. Others see it when this component
  is painted for them again: after a reload, or an action of theirs that changes it.
- `shared=True` checks nothing: whoever may run the action may change the value for everybody.
- Everyone sees it: nothing personal and no secret in there.
- It keeps text, numbers, `True`, `False`, `None`, lists and dicts whose keys are
  text. A tuple comes back as a list, or as a tuple with `type=tuple`. Any
  other value raises at the write.
- Assign a new value: `self.lines = [*self.lines, line]`. A change in place, such as
  `self.lines.append(line)`, is lost.
- Two writes at the same moment: the last one wins. A count or a stock that must be
  right belongs in the Host DB.
- It has no end. Limit the length of a list yourself.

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
  `serve prod`. Multi-worker hosts need sticky routing for it, but not for
  `shared=True`.
- Once a Channel is attached, PrefState (the client plane) also paints its
  default on a fresh page GET; the browser's signal holds the real value.
- Anything that must show on page load or survive a reload, a restart
  (`restart-channel`) or several workers goes in MorphState (session plane).
  Its store (memory, sqlite or Redis) is picked by the Channel.
- Never keep raw secrets in any state; pass them as the action argument.

`Behavior.add` records each `shared=True` field as an info-level
`REF_SHARED` entry in `app.diagnostics` (it is not printed to stderr).

### A stored value from older code

`type=` is checked at a write, and at a read of a stored value too: after a deploy that
changed the type of a field, a value that does not fit gives the start value. That is
logged once per field, without the value. `validate=` runs at a write only.

Keys:

- session/store: `{component.id}.{field}`
- `shared=True`: one record per component, `shared/{component.id}`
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
