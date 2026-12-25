"""A kept timer is stopped with ``tasks.cancel_other``, never with ``.cancel()``.

A timer that fires runs the same "stop the timer, go on" code as a button. With a
plain ``.cancel()`` it stops itself there: poker turns and the Rock Paper Scissors
sign-up stood still for ever that way (2026-12-25).
"""

from __future__ import annotations

import ast
from pathlib import Path

# ruff: noqa: S101

_BOT = Path("disbot")
# The helper itself, and the shutdown of the whole bot.
_ALLOWED = {_BOT / "core" / "runtime" / "tasks.py", _BOT / "bot1.py"}


def _cancels(tree: ast.AST) -> list[int]:
    unload = {
        id(node)
        for function in ast.walk(tree)
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef))
        and function.name == "cog_unload"
        for node in ast.walk(function)
    }
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "cancel"
        and not node.args
        and not node.keywords
        and id(node) not in unload
    ]


def test_the_check_sees_one():
    code = "def stop(self):\n    self.t.cancel()\ndef cog_unload(self):\n    self.t.cancel()\n"
    assert _cancels(ast.parse(code)) == [2]


def test_no_raw_cancel():
    wrong = [
        f"{path}:{line}"
        for path in sorted(_BOT.rglob("*.py"))
        if path not in _ALLOWED
        for line in _cancels(ast.parse(path.read_text(encoding="utf-8")))
    ]
    assert not wrong, f"use tasks.cancel_other(task): {wrong}"
