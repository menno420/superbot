"""Kinds of bugs an ordinary member ran into, checked over the whole bot."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import bot1

from services import bot_guide
from tests.unit.invariants.test_command_synonyms_resolve_to_real_commands import (
    _registered_command_tokens,
)

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"


def test_nothing_the_bot_says_pings_everybody_or_a_role():
    """``!remind 1 @everyone`` let a member ping the whole server."""
    allowed = bot1.bot.allowed_mentions
    assert allowed is not None
    assert allowed.everyone is False
    assert allowed.roles is False


def test_no_message_switches_the_everyone_ping_on():
    found = [
        f"{path.name}:{node.lineno}"
        for path in _DISBOT.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
        and ast.unparse(node.func).endswith("AllowedMentions")
        and any(
            kw.arg == "everyone" and ast.unparse(kw.value) != "False"
            for kw in node.keywords
        )
    ]
    assert found == []
    assert "AllowedMentions.all()" not in "".join(
        path.read_text(encoding="utf-8") for path in _DISBOT.rglob("*.py")
    )


def test_the_menus_people_type_exist_with_an_exclamation_mark():
    """``!utility`` answered "Command not found", while ``/utility`` worked."""
    real = _registered_command_tokens()
    assert {"utility", "admin", "moderation", "server-management"} <= real


def test_every_command_the_ai_names_can_be_typed():
    text = bot_guide.guide("administrator", pictures=True)
    named = set(re.findall(r"(?<!\w)!([a-z][\w-]*)", text))
    assert named - _registered_command_tokens() == set()


def test_no_technical_handles_under_a_menu():
    """The Bloons menus ended with "ctx=btd6_hub:main"."""
    assert not [
        path.name
        for path in _DISBOT.rglob("*.py")
        if "ctx={" in path.read_text(encoding="utf-8")
        or 'ctx="' in path.read_text(encoding="utf-8").replace("ctx=ctx", "")
    ]
