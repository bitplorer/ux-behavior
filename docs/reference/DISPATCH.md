# Dispatch pipeline

> **Diátaxis:** reference · **Canonical:** `docs/reference/DISPATCH.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## 1. Entry points

| Method | Async actions | Sync actions |
|--------|---------------|--------------|
| `dispatch` | **TypeError** | yes |
| `async_dispatch` | yes | yes |
| `submit` / `async_submit` | same as above | merges `args` dict |
| `emit` / `async_emit` | via dispatch family | resolves continuation first |
| `dispatch_verified` / `async_dispatch_verified` | same as dispatch / async_dispatch | one trusted call after a Cap check |

Reserved kwargs: `_trusted`. Only the module-private sentinel grants trust. The wire passes it after Channel has accepted the Cap, and so does `app.dispatch_verified(name, payload)` / `await app.async_dispatch_verified(name, payload)`. `True`, `"yes"`, `1`, and any other value are ignored and logged. A `_trusted` entry in `submit` / `async_submit` args, a Channel form or args payload, continuation slots, or `dispatch(action, **body)` is posted data and does not grant trust. The key is stripped before binding. Hosts use `app.trust()` for tests and admin paths. `action` and `self` in a payload are caller data. The parameters of `dispatch`, `async_dispatch`, `submit`, `async_submit`, `emit`, `async_emit`, `dispatch_verified`, and `async_dispatch_verified` are positional-only, so those keys are not the method's own parameters. A key binds when the action names it. A key the signature does not name is not passed into `**kwargs`. An unnamed posted key sent to an action that does not declare `**kwargs` is a validation error: the action does not run. A normal method already receives its instance as `self`, so a payload key of that name is not passed a second time.

## 2. Pipeline (ordered)

```text
1. Parse "component.method"
2. Lookup component; get attribute
3. Require _ux_behavior_action marker
4. Sync path: reject _ux_behavior_async
5. Cap policy (_require_caps)
6. bind_action_args (product signature of the @action function, not
      BoundAction.__call__(*args); Channel ``args=dict`` unpacks unless the
      action declares ``args``, without ctx, principal and names that start
      with _; VAR_POSITIONAL/VAR_KEYWORD are not kwargs)
      raises ValidationError
7. Open follow_up contextvar bucket
8. Snapshot public state (exclude Ref names)
9. Call action (await if async)
10. Close bucket; register Continuations on Behavior
11. If result is None:
      compare snapshot → refresh if dirty
    elif list[Op]:
      use list
    else:
      TypeError
12. Stamp-check every Op
13. Return list[Op]
```

## 3. Validation behavior

Uses `inspect.signature` and resolves each parameter annotation on its own (including `from __future__ import annotations`).

- Missing required params → field error.
- A default the caller did not pass is filled in and not type-checked. `b: Box = None` with `b` omitted stays accepted. A value the caller passed, including an explicit `None`, is checked.
- Simple type mismatch → field error.
- Checked with all their parts: classes, unions, `Optional`, `Annotated`, `Literal`, `NewType`, `type` aliases, `list[...]` and `dict[...]`. A plain `list` or `dict` takes any content. `float` takes a whole number too, and neither `int` nor `float` takes `True`.
- A parameter with no type, or with `Any` or `object`, takes text, a number, a bool or None. One that wants a list, a dict, an upload or another object says so in its type.
- Any other type, and a name that is not defined in the module above the action, is a `TypeError` when the class is defined.

An unknown argument is a `ValidationError` with a message and no field.

### A form as a parameter

A parameter whose type is a dataclass with [ux-valio](https://github.com/bitplorer/ux-valio) fields is a form. The caller sends its fields, each under its own name; the action gets the checked form:

```python
@dataclass
class Joining:
    email: str = EmailValidator()
    age: int = IntegerValidator(min_value=18)

@action(caps=())
def join(self, form: Joining):
    self.sent_to = form.email
```

- `ux_valio.fill` checks it. Every refused field is in `ValidationError.fields` with a sentence for the visitor.
- A `bool` that is not sent is `False`, also when the field has a default: a browser sends nothing
  for a box that is not checked. A box that must be checked has a rule:
  `terms: bool = BooleanValidator(in_choice=(True,), message="Accept the terms.")`.
- Other parameters stand beside a form. The same name in both is a `TypeError` at `@action`, and so is a form with a `post_set` or `task_*` hook: the check may run more than one time for one call, so saving is the work of the action.
- A field cannot be called `ctx`, `principal` or `ux_action` or start with `_`: those are never filled from what a caller sent. That is a `TypeError` at `@action` too.
- `ux_behavior.validate.action_signature(fn)` is the signature that a caller sees, with the fields of the form.
- ux-behavior does not import ux-valio. An app without forms neither needs nor loads it.

## 4. Continuations

```python
follow_up(event, action, *, args_from=None, **args)
```

- Must run inside step 7–9 context; otherwise `RuntimeError`.
- Overwrites prior continuation for the same `event` name on this Behavior in the same `contextvars` context. Callers that share a context overwrite each other. A copied context keeps its own armed event.
- `emit` merges: fixed `args`, then `args_from` mapping from slots, then extra slots. A source key that was copied onto its destination is consumed and is not forwarded. Slots that were not consumed are still forwarded.
- Continuation dispatch inherits the trust of the dispatch that armed it (0.4.0). A follow-up armed by an anonymous public action is checked like any untrusted call. A trusted host (e.g. a verified payment webhook) emits inside `app.trust()` or arms from a dispatch the wire already marked trusted.

## 5. Stamp

Default pairs always include baseline UI/nav/kv/log. `app.use("effects")` / `app.use("search")` / `app.domain(...)` extend the set.

Undeclared `(ns, name)` → `PermissionError` + `STAMP_REJECT`.

## 6. Concurrency

- One Behavior instance is **not** claimed thread-safe for concurrent dispatch on shared Component state.
- ASGI: one request → one dispatch await; avoid sharing mutable Component instances across in-flight requests without external locking.
- Armed continuations are per Behavior and per `contextvars` context. The scope key is weak, so a collected Behavior does not leave its args in a long-lived context. On the next read or arm in a context, each `args` and `args_from` value is `copy.deepcopy`'d. A value whose deepcopy raises stays shared with the source. `contextvars.copy_context()` does not fork the bag: a `Continuation` object held across that call is shared, so treat `args` as immutable. Same-context callers still overwrite the same event name. Identity is not stored on Behavior.
