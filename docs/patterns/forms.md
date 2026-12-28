# Forms

## Controlled fields + field errors

```python
from html import escape

from ux_behavior import Component, MorphState, ValidationError, action, submit_outcome

class ProfileForm(Component):
    id = "profile.form"
    name = MorphState("")
    email = MorphState("")

    def render(self):
        return f"""
        <form id="profile.form">
          <input name="name" value="{escape(self.name)}"/>
          <input name="email" value="{escape(self.email)}"/>
        </form>"""

    @action(caps=())
    def save(self, name: str = "", email: str = ""):
        errors = {}
        if not name.strip():
            errors["name"] = "Required"
        if "@" not in email:
            errors["email"] = "Invalid email"
        if errors:
            raise ValidationError("Check the fields", fields=errors)
        self.name = name.strip()
        self.email = email.strip()
        return submit_outcome(
            "profile.form",
            self.render(),
            message="Profile saved",
        )
```

## Dirty guard (leave form)

```python
dirty = MorphState(False)

@action(caps=())
def edit(self, name: str = ""):
    self.name = name
    self.dirty = True
    return None
```

Pair with confirm modal when `dirty` and navigate.
