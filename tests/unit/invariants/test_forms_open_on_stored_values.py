"""A form that saves a setting opens on what is stored.

Live tests kept finding the same thing on a server that was already set up: a form
opens blank or on our suggestion, and saving it untouched throws away what was
there. This test asks it of two kinds of form:

1. **Pop-up forms** (``discord.ui.Modal``) that call a function which stores
   something: every text field is given a default, or a placeholder where blank
   means "keep". :data:`NOTHING_TO_SHOW` lists the ones with nothing stored yet.
2. **Setup steps**: each one reads what the server has (``load_saved``).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"

# A call that stores a value, by the names this codebase uses.
_STORES = re.compile(r"^_?(set|configure|stage|save|apply_edit)(?!_footer)(_|$)")

# form -> why no field can be filled in
NOTHING_TO_SHOW: dict[str, str] = {
    "cogs/chain_cog.py::_SetLimitModal": "the channel is chosen in the form itself",
    "cogs/chain_cog.py::_ClearLimitModal": "the channel is chosen in the form itself",
    "cogs/utility_cog.py::_RemindModal": "sets a new reminder",
    "views/mining/gear_panel.py::_SaveLoadoutModal": "names a new loadout",
    "views/roles/creation_panel.py::RoleAutomationModal": "the role was just made",
}


def _call_name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _fields_without_a_value(form: ast.ClassDef) -> list[str]:
    source = ast.unparse(form)
    missing = []
    for node in ast.walk(form):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        made = node.value
        if not (isinstance(made, ast.Call) and _call_name(made) == "TextInput"):
            continue
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        name = target.attr if isinstance(target, ast.Attribute) else target.id  # type: ignore[attr-defined]
        filled = any(k.arg == "default" for k in made.keywords) or any(
            f"self.{name}.{attribute}" in source
            for attribute in ("default", "placeholder")
        )
        if not filled:
            missing.append(name)
    return missing


def _blank_forms() -> dict[str, list[str]]:
    """``{form: its fields with no stored value}`` for forms that store something."""
    blank: dict[str, list[str]] = {}
    for path in sorted(_DISBOT.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.ClassDef):
                continue
            if not any("Modal" in ast.unparse(base) for base in node.bases):
                continue
            calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
            if not any(_STORES.match(_call_name(call)) for call in calls):
                continue
            missing = _fields_without_a_value(node)
            if missing:
                rel = path.relative_to(_DISBOT).as_posix()
                blank[f"{rel}::{node.name}"] = missing
    return blank


def test_a_form_that_stores_something_shows_what_is_stored() -> None:
    blank = _blank_forms()
    assert set(blank) == set(NOTHING_TO_SHOW), (
        "A form stores a value but opens blank. Read the stored value before "
        "opening it and pass it as the field's default. Blank fields: "
        f"{ {f: v for f, v in blank.items() if f not in NOTHING_TO_SHOW} }; "
        f"listed but no longer blank: {sorted(set(NOTHING_TO_SHOW) - set(blank))}"
    )


def test_every_setup_step_reads_what_the_server_has() -> None:
    from types import SimpleNamespace

    from views.setup.essential_setup import EssentialFlow, _StepView

    flow = EssentialFlow(SimpleNamespace(id=1), SimpleNamespace(id=1))  # type: ignore[arg-type]
    without = [
        step.__name__ for step in flow._steps if step.load_saved is _StepView.load_saved
    ]
    assert without == [], f"these setup steps open on our defaults: {without}"
