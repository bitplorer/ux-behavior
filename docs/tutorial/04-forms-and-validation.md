# 04 — Forms and validation

## Typed arguments

```python
from html import escape

from ux_behavior import Behavior, Component, MorphState, ValidationError, action

class Profile(Component):
    id = "profile"
    name = MorphState("")

    def render(self):
        return f"<div id='profile'>{escape(self.name)}</div>"

    @action(caps=())
    def save(self, name: str = ""):
        self.name = name
        return None

app = Behavior.boot()
app.add(Profile)

# OK
app.dispatch("profile.save", name="Ada")

# Bad type → ValidationError, the action does not run
try:
    app.dispatch("profile.save", name=123)  # type: ignore
except ValidationError as exc:
    assert exc.fields == {"name": "expected str, got int"}
```

## Field-level type=

```python
age = MorphState(0, type=int)
# inst.age = "1"  → TypeError (no coerce)
```

## submit helper

```python
app.submit("profile.save", {"name": "Ada"})
# same as dispatch with merged kwargs
```
