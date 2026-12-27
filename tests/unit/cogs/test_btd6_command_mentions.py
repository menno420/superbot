"""Every Bloons command a screen tells somebody to type must exist.

``!btd6`` answers an unknown word with its start menu, so a wrong command in a
text is not an error anybody sees; it only sends people in a circle.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
from discord import app_commands
from discord.ext import commands

from cogs.btd6 import _unified

_DISBOT = Path(__file__).parents[3] / "disbot"
_MENTION = re.compile(r"([!/])btd6((?: [a-z][a-z_-]*)*)(?![a-z_-])")
_PLACEHOLDER = "<…>"


def _screen_texts(tree: ast.AST) -> list[tuple[int, str]]:
    """Every string in the code, f-strings with a mark for each value."""
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        )
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    inside_f_string = {
        id(part)
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
    }
    texts = []
    for node in ast.walk(tree):
        if id(node) in docstrings or id(node) in inside_f_string:
            continue
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            texts.append((node.lineno, node.value))
        elif isinstance(node, ast.JoinedStr):
            texts.append(
                (
                    node.lineno,
                    "".join(
                        str(p.value) if isinstance(p, ast.Constant) else _PLACEHOLDER
                        for p in node.values
                    ),
                ),
            )
    return texts


def _exists(sign: str, words: list[str]) -> bool:
    """Follow ``words`` down the real tree; after a command they are its input."""
    node: object = _unified.btd6_prefix if sign == "!" else _unified.btd6_app
    for word in words:
        if isinstance(node, commands.Group):
            node = node.get_command(word)
        elif isinstance(node, app_commands.Group):
            node = node.get_command(word)
        else:
            return True
        if node is None:
            return False
    return True


def _mentions(text: str) -> list[tuple[str, list[str]]]:
    return [(m.group(1), m.group(2).split()) for m in _MENTION.finditer(text)]


def test_every_command_named_on_a_screen_exists() -> None:
    seen = 0
    wrong = []
    for path in _DISBOT.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "btd6" not in source:
            continue
        for line, text in _screen_texts(ast.parse(source)):
            for sign, words in _mentions(text):
                seen += 1
                if not _exists(sign, words):
                    wrong.append(f"{path.name}:{line} {sign}btd6 {' '.join(words)}")
    assert seen > 30  # the search itself still finds the texts
    assert not wrong, "these commands do not exist:\n" + "\n".join(wrong)


@pytest.mark.parametrize(
    ("text", "right"),
    [
        ("`!btd6 strat strategy <id>`", True),
        ("`!btd6 ask how do I win`", True),
        ("`!btd6 strategy <id>`", False),
        ("`!btd6 leaderboard <race>`", False),
        ("`/btd6 strat submit`", True),
        ("`/btd6 submit`", False),
    ],
)
def test_the_check_tells_right_from_wrong(text: str, right: bool) -> None:
    [(sign, words)] = _mentions(text)
    assert _exists(sign, words) is right
