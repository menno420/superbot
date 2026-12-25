"""Nobody edits the panel of a press with ``interaction.message.edit``.

On a private panel that always fails, and the failure was hidden: the settings page
kept showing the old value after every change (2026-12-25). ``SourcePanel`` picks the
way that works.
"""

from __future__ import annotations

import ast
from pathlib import Path

# ruff: noqa: S101

_BOT = Path("disbot")
_HELPER = _BOT / "core" / "runtime" / "interaction_helpers.py"


def _presses(function: ast.AST) -> set[str]:
    """The names of the parameters that are a press."""
    arguments = getattr(function, "args", None)
    if not isinstance(arguments, ast.arguments):
        return set()
    return {
        a.arg
        for a in [*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs]
        if a.annotation is not None and "Interaction" in ast.unparse(a.annotation)
    }


def _direct_edits(tree: ast.AST) -> list[int]:
    found = []
    for function in ast.walk(tree):
        presses = _presses(function)
        for node in ast.walk(function) if presses else ():
            if isinstance(node, ast.Call) and any(
                ast.unparse(node.func) == f"{name}.message.edit" for name in presses
            ):
                found.append(node.lineno)
    return found


def test_the_check_sees_one():
    code = "async def f(i: discord.Interaction):\n    await i.message.edit(embed=1)\n"
    assert _direct_edits(ast.parse(code)) == [2]


def test_no_direct_edits():
    wrong = [
        f"{path}:{line}"
        for path in _BOT.rglob("*.py")
        if path != _HELPER
        for line in _direct_edits(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not wrong, f"use SourcePanel(interaction).edit(...): {wrong}"
