"""Private text only goes where the people who may read it are.

Two live-test finds share one cause: a feature copies text into a channel an admin
picked, and nothing asks who can read that channel. ``utils.channel_privacy``
answers it. This test makes every feature ask:

1. **Every channel an admin can pick** either is one the settings pages warn about
   when ``@everyone`` can read it (``is_log_destination``), or is listed in
   :data:`NOT_STAFF_ONLY` with what lands there.
2. **Every embed that quotes a message** is listed in :data:`QUOTES` with the
   function that checks the audience (``content_may_flow``), or why none is needed.

A new channel setting or a new quoting embed fails until it is listed.
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"

# channel slot -> what lands there, and why everyone may read it
NOT_STAFF_ONLY: dict[str, str] = {
    "btd6.strategy_submission_channel": "members post there; the bot reads it",
    "btd6.version_announce_channel": "news about the game",
    "counters.total_channel": "a number in the channel's name",
    "counters.humans_channel": "a number in the channel's name",
    "counters.bots_channel": "a number in the channel's name",
    "leaderboard.winners_channel": "the winners of the week, for everybody",
    "moderation.public_log_channel": "public on purpose; its help text says what it shows",
    "proof_channel.proof_channel": "locked to the winner by the feature itself",
    "security.raid_slowmode_channel": "nothing is posted; only its slowmode changes",
    "utility.news_channel": "news about SuperBot itself, nothing about the server",
    "welcome.channel": "greetings",
    "xp.announce_channel": "level-ups",
}

# function that puts a message's text in an embed -> the function that checks who
# can read the destination, or None with the reason in the comment
_LOGS = "services/server_logging.py::_message_embed_for"
QUOTES: dict[str, str | None] = {
    "cogs/starboard_cog.py::_build_embed": "cogs/starboard_cog.py::_apply",
    "services/server_logging.py::format_message_delete_embed": _LOGS,
    "services/server_logging.py::format_message_edit_embed": _LOGS,
    # The bot owner's own webhook, outside every server.
    "services/webhook_reporter.py::on_command": None,
    "services/webhook_reporter.py::on_command_error": None,
}


def _channel_slots() -> set[tuple[str, str]]:
    from core.runtime.subsystem_schema import BindingKind, all_schemas

    for path in sorted((_DISBOT / "cogs").glob("*/schemas.py")):
        module = importlib.import_module(f"cogs.{path.parent.name}.schemas")
        register = getattr(module, "register_schemas", None)
        if register is not None:
            register()  # idempotent
    slots: set[tuple[str, str]] = set()
    for subsystem, schema in all_schemas().items():
        slots |= {
            (subsystem, b.name)
            for b in schema.bindings
            if b.kind is BindingKind.CHANNEL
        }
        slots |= {
            (subsystem, s.name) for s in schema.settings if s.input_hint == "channel"
        }
    return slots


def _functions(path: Path) -> dict[str, ast.AST]:
    return {
        node.name: node
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _reads(function: ast.AST, *attributes: str) -> bool:
    return any(
        isinstance(node, ast.Attribute) and node.attr in attributes
        for node in ast.walk(function)
    )


def _calls(function: ast.AST, *names: str) -> bool:
    return any(
        isinstance(node, ast.Call)
        and (getattr(node.func, "id", None) or getattr(node.func, "attr", None)) in names
        for node in ast.walk(function)
    )


def _quotes(function: ast.AST) -> bool:
    """Reads a message's words itself or through ``utils.message_text``."""
    return _reads(function, "content", "clean_content") or _calls(
        function, "all_text", "with_forwarded"
    )


def _quoting_functions() -> set[str]:
    return {
        f"{path.relative_to(_DISBOT).as_posix()}::{name}"
        for path in _DISBOT.rglob("*.py")
        for name, function in _functions(path).items()
        if _quotes(function) and _reads(function, "Embed")
    }


def test_every_channel_setting_warns_or_says_why_not() -> None:
    from utils.channel_privacy import is_log_destination

    slots = _channel_slots()
    unflagged = {f"{sub}.{name}" for sub, name in slots if not is_log_destination(sub, name)}
    assert unflagged == set(NOT_STAFF_ONLY), (
        "A channel setting is neither warned about when everyone can read it nor "
        "listed in NOT_STAFF_ONLY. If staff-only text lands there, make "
        "is_log_destination cover it. "
        f"Not listed: {sorted(unflagged - set(NOT_STAFF_ONLY))}; "
        f"gone or now warned about: {sorted(set(NOT_STAFF_ONLY) - unflagged)}"
    )


def test_every_embed_that_quotes_a_message_is_listed() -> None:
    found = _quoting_functions()
    assert found == set(QUOTES), (
        "An embed quotes a message. If it is posted in another channel, check "
        "utils.channel_privacy.content_may_flow first, then list both here. "
        f"Not listed: {sorted(found - set(QUOTES))}; "
        f"gone: {sorted(set(QUOTES) - found)}"
    )


@pytest.mark.parametrize("quoting", sorted(q for q, guard in QUOTES.items() if guard))
def test_the_audience_is_checked(quoting: str) -> None:
    rel, name = str(QUOTES[quoting]).split("::")
    guard = _functions(_DISBOT / rel).get(name)
    assert guard is not None, f"{QUOTES[quoting]} is gone; name the new check"
    called = {
        node.func.id
        for node in ast.walk(guard)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "content_may_flow" in called
