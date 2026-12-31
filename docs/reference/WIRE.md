# Wire door (Channel integration)

> **Diátaxis:** reference · **Canonical:** `docs/reference/WIRE.md` · **Layer:** ux-behavior  
> Map: [INDEX.md](../INDEX.md).

## 1. Role

`ux_behavior.wire` is the **only** subtree allowed to import `ux_channel`. All live behavior enters through:

```python
app.attach(asgi, *, secret=None, path="/ux-channel", region=None, uid=None, channel_planes=True, **settings)
```

`settings` are fields of ux-channel's `ChannelConfig`:

```python
app.attach(asgi, rate_limit_per_minute=600, rate_limit_burst=120, max_cap_age=1800)
```

A name or a value that ux-channel refuses raises, also without `strict_attach`. So do the names in
`ux_behavior.wire.OWN_SETTINGS`: the environment and the stores (`environment`, `redis_url`,
`allow_memory_stores`, `webrtc_use_redis`) and older secrets (`previous_secrets`). A second `attach()` with another value raises too.

A setting can also switch a protection off. That is your app's decision:

- `rate_limit_per_minute=0`: no call limit per visitor.
- `require_cap=False`: **anyone can run every action**, also one marked `caps=("admin",)`. The Cap is the
  only check of who may call an action, and a request without one is accepted then.

## 2. attach sequence

```text
1. Idempotent if _wire already set
2. asgi is None → warn, return None
3. Import Channel → else CHANNEL_MISSING, return None (raise if strict_attach).
   A host without ux-channel gets None even when no secret is configured.
4. Resolve secret. Outside dev, a missing secret or the public dev constant
   raises (ATTACH_SECRET_REQUIRED). Dev is UX_CHANNEL_ENV=development or,
   when that is not set, DEBUG in 1/true/yes/on after strip + lower. The
   switch is
   public: `from ux_behavior.wire import DEBUG_TRUTHY, debug_requests_dev`;
   `debug_requests_dev(env=None)` reads `env` or `os.environ`. In dev, a missing
   secret is one random per-process value, same shape as
   ChannelConfig.development() (ATTACH_DEV_SECRET warn). The public
   constant is never accepted, including ChannelConfig.production when
   REDIS_URL is set. `REDIS_URL` with no configured secret raises even
   when `DEBUG=1`, because that store is shared by more than one process.
   Set `UX_CHANNEL_SECRET` even in dev when using `--workers` greater
   than 1, `--reload`, or `REDIS_URL`. A per-process secret does not
   survive a restart, and Caps minted with it fail on the next process.
   The secret then goes through the ChannelConfig this step boots with
   and through ux-channel's `CapService`; a secret they refuse raises
   ATTACH_SECRET_REQUIRED with ux-channel's own message. The length rules
   live in ux-channel only.
   Preflight: `from ux_behavior.wire import attach_secret_problem`;
   `attach_secret_problem(env=None, *, secret=None)` returns None when this
   step accepts, else the exact message it raises. `env` is any
   `Mapping[str, str]` and defaults to `os.environ`. attach() calls the same
   check, so the two cannot disagree. Without ux-channel it returns a
   message, because the secret cannot be checked.
5. Channel(...) → on failure: error; raise if strict_attach or with settings. The settings are
   ChannelConfig.production outside dev and with REDIS_URL, else
   ChannelConfig.development. Production needs a secret of 32 characters.
   Without REDIS_URL the stores are in this process: run one worker.
   `**settings` replace their defaults.
6. Register region paint callable
7. Register ux_behavior.dispatch handler (prefer async)
8. try_install_channel_planes (unlocked only). Fails closed: if ux-channel lacks `ux_channel.host.current_verified` (who the running action is for) or `state(ch)` fails, attach raises (`PLANES_INSTALL_FAILED`) instead of keeping the shared memory planes
9. try_register_drivers for agreed domain names
10. Set _wire, diagnostic ATTACH_OK
```

## 3. Inbound dispatch handler

- Reads `ux_action` + args/form. The action's name counts only when the Cap signs it (`args`, as `app.control(...)` mints it). Without it the request is refused as `bad_request`.
- `ctx`, `principal` and names that start with `_` are for the server, as in ux-channel: what a visitor sends under them is dropped. What the app puts into `app.control(...)` is signed and arrives. This handler fills none of them itself, so `principal` keeps its default; take it in a Host `@ch.on` handler (below).
- Empty action in a direct call of the handler → warn, no-op.
- On `ValidationError`: a failed Result, code `validation`, with its message and fields.
- On another exception: `DISPATCH_FAILED` + **re-raise** (not swallowed).
- Delivers only the region repaint. It carries morphs of mounted components
  (the dirty refresh). Every other returned Op is dropped: `notify`, `go`,
  `open`/`close`/`select` kv
  and morphs to any other target. The first time an action drops Ops, a
  `DISPATCH_OPS_DROPPED` warning (diagnostics + log) names them; the repaint
  still runs. Return those Ops from a Host `@ch.on` (below).
- Always the private trust sentinel after Channel acceptance. A payload `_trusted` value is dropped.

## 4. control path

See SECURITY.md. Implementation: `wire.control.control_attrs`.

## 5. Plane adapters

| Adapter | Maps to |
|---------|--------|
| ChannelSessionBackend | `st.session(key)` |
| ChannelClientBackend | local mirror keyed by verified Cap subject, bounded LRU (none: no mirror, reads MISSING) + `st.client.set`; push failures **warn**, mirror kept |

## 6. Drivers

If Host called `app.use("effects"|"search")`, attach attempts `channel.use(name)` when available. Outcomes recorded (`channel` vs `skipped`). Stamp agreement does not require drivers to exist; apply still needs Channel/Host wiring for real notice/search side effects.

## 7. Failure matrix (attach)

| Code | Severity | Host action |
|------|----------|-------------|
| CHANNEL_MISSING | error | Install channel package |
| ATTACH_BOOT_FAILED | error | Fix config/Redis (secret refusals are ATTACH_SECRET_REQUIRED) |
| ATTACH_SECRET_REQUIRED | error | Set UX_CHANNEL_SECRET; the public dev secret and secrets ux-channel refuses are refused. Check first with `attach_secret_problem()` |
| ATTACH_DEV_SECRET | warn | DEBUG boot is using a per-process secret |
| PLANES_*_FALLBACK | warn | Inspect Channel state API |
| DRIVERS_FAILED | warn | Register drivers on Host |

## 8. CustomEvent (`client_event`)

Host-only. Not a Behavior `Op`. Not on the frozen public surface.

```python
from ux_behavior.wire import client_event
from ux_channel import Result

@ch.on("cart.add")
async def cart_add(ctx, sku: str):
    with app.trust():
        await app.async_dispatch("cart.add", sku=sku)
    return Result.success(
        client_event("cart:added", target="#cart", detail={"sku": sku}),
    )
```

`with app.trust()` lends trust to a task created inside the block, and that
task keeps it for its whole life. See the
[spawned-task warning](SECURITY.md#trust-context). A second wire that has
already verified the Cap can call `await app.async_dispatch_verified(name, payload)`
instead. That grant is one call and does not spread to spawned tasks.

Wire shape: `{op: "dispatch", name, target?, detail?, bubbles?}`.
`target` is a CSS selector; omit → classic `ux-channel.js` fires on `document.body`.
Components still return `list[Op] | None`. Stock `attach()` repaints the region only and warns about other Ops.
This helper is for the Host `@ch.on` that returns a Channel Result.
