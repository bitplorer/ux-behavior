# Errors and diagnostics catalog

> **Diátaxis:** reference · **Canonical:** `docs/reference/ERRORS.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## Exception types

| Type | Typical cause | Next step |
|------|---------------|----------|
| `AuthorityError` | Cap, preview, client risk, missing plane | Read `.hint`; attach/trust/exit preview/move field |
| `ContinuationError` | `emit` without `follow_up` | Arm continuation in a prior action |
| `ValidationError` | arguments do not bind, or the action refuses the values | Show `.message` and `.fields`; the wire does |
| `PermissionError` | Op not on stamp | `app.use` / `domain` |
| `TypeError` | bad @action return; async on sync API | Fix return or use async_dispatch |
| `TypeError` at class definition | a state field or action name is defined twice | Rename one, e.g. `open` and `show` |
| `KeyError` | unknown component id | `app.add` |
| `AttributeError` | unknown method; assignment to an action's name | define `@action`; keep state in a field |
| `ValueError` | malformed action name | use `component.method` |
| `RuntimeError` | `follow_up` outside dispatch | call only inside action |

## Diagnostic codes

Every event has `level`, `code`, `message`, **`hint`**, `context`, `at`.

`hint` and `context` are empty unless `Behavior.boot(developer_hints=True)` (tests / local Hosts only).

Primary codes (non-exhaustive; see `ux_behavior.diagnostics.HINTS`):

`CORE_CHANNEL_ABSENT`, `CHANNEL_MISSING`, `ATTACH_*`, `CONTROL_*`, `CAP_REQUIRED`, `VALIDATION_FAILED`, `STAMP_REJECT`, `CONTINUATION_*`, `DISPATCH_*`, `PLANE_*`, `DRIVER_*`, `TRUST_*`, `PREVIEW_*`, `COMPONENT_REPLACE`

## Host handling pattern

```python
try:
    ops = app.submit(name, payload)
    ops = await app.async_submit(name, payload)
except AuthorityError as e:
    log.warning("%s | %s", e, e.hint or app.diagnostics.last_hint())
    # return 403 or morph
except Exception:
    log.error("dispatch failed %s", app.diagnostics.summary())
    raise
```
