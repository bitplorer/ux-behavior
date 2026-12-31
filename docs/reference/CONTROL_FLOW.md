# Control flow, Caps, diagnostics

> **Diátaxis:** reference · **Canonical:** `docs/reference/CONTROL_FLOW.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## Happy paths

### Offline test / SSR

```text
Behavior(...) → add → dispatch(public action) → list[Op]
```

### Live

```text
Behavior(...) → add → region → attach(asgi)
  → Channel boot
  → optional channel planes + drivers
button: control(action) → Cap attrs (if mint OK)
inbound: Channel auth → async_dispatch with the private trust sentinel
```

## Caps matrix

| Action caps | Offline | Attached wire |
|-------------|---------|---------------|
| `()` | runs | runs |
| non-empty | **AuthorityError** unless `trust()` or the wire sentinel | runs (Channel already gated) |

## Validation

Bad / mistyped kwargs → `ValidationError`; the action does not run. An action raises the
same error for values it refuses, before it changes state: nothing is rolled back.
Attached wire: a failed Result (`validation`) with the message and the fields.
A `once=True` action has used its Cap by then: the Result brings a new one, and the client puts it on the control.
Diagnostics: `VALIDATION_FAILED` with the fields.

## Attach outcomes

| Case | Result | Diagnostic |
|------|--------|------------|
| `asgi is None` | `None` | ATTACH_NO_ASGI |
| no ux_channel | `None` | CHANNEL_MISSING |
| boot error | `None` or raise if `strict_attach` | ATTACH_BOOT_FAILED |
| success | Channel | ATTACH_OK |

## Control outcomes

| Case | Result |
|------|--------|
| no wire | offline attrs + CONTROL_OFFLINE |
| mint OK | Channel attrs + CONTROL_MINTED |
| mint fail | offline attrs + CONTROL_MINT_FAILED; raise if `strict_control` |

## Diagnostics API

```python
app.diagnostics.events       # the last 1000 DiagEvents; long text is cut
app.diagnostics.summary()    # counts, codes, events with hint
app.diagnostics.last_hint()
app.diagnostics.has_errors()
app.diagnostics.clear()
```

Each event: `level`, `code`, `message`, **`hint`** (next step), `context`, `at`.

## Common codes → next step (summary)

| Code | Next step |
|------|-----------|
| CAP_REQUIRED | Attach Channel or trust() / `_trusted` in tests |
| CHANNEL_MISSING | Install ux-channel; retry attach |
| CONTROL_OFFLINE | Attach for Caps or accept offline SSR |
| VALIDATION_FAILED | Show `exc.message` and `exc.fields` |
| STAMP_REJECT | `app.use` / `app.domain` |
| CONTINUATION_MISSING | `follow_up` before `emit` |
| ATTACH_SECRET_REQUIRED | Set UX_CHANNEL_SECRET; the public dev secret is refused |
| ATTACH_DEV_SECRET | DEBUG boot is using a per-process secret; set UX_CHANNEL_SECRET before production |

Full map: `ux_behavior.diagnostics.HINTS`.
