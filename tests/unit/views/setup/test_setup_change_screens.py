"""What the owner reads about SuperBot's own seven suggestions."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from cogs.economy.schemas import ECONOMY_BINDINGS
from cogs.logging.schemas import LOGGING_BINDINGS
from cogs.moderation import schemas as moderation
from core.runtime.bindings import BindingKind
from services.setup_change_text import describe_all
from services.setup_operations import SetupOperation
from services.setup_progress import RECOMMENDED
from tests.support.setup_server import make_server
from views.setup.changes import (
    busy_embed,
    check_embed,
    one_embed,
    ready_embed,
    result_embed,
)
from views.setup.sections.cleanup import _recommended_cleanup_ops
from views.setup.sections.logging_presets import _build_create_op, _LOGGING_BINDINGS
from views.setup.sections.moderation import _recommended_moderation_ops

_SPECS = {
    "logging": SimpleNamespace(bindings=LOGGING_BINDINGS, settings=()),
    "economy": SimpleNamespace(bindings=ECONOMY_BINDINGS, settings=()),
    "moderation": SimpleNamespace(
        bindings=(),
        settings=next(
            value
            for value in vars(moderation).values()
            if isinstance(value, tuple)
            and value
            and getattr(value[0], "settings_key", "")
        ),
    ),
}


def _checker():
    path = Path(__file__).resolve().parents[4] / "scripts" / "check_setup_copy.py"
    spec = importlib.util.spec_from_file_location("check_setup_copy_screens", path)
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _text(embed) -> str:
    return "\n".join(
        [
            embed.title or "",
            embed.description or "",
            *(f"{field.name}\n{field.value}" for field in embed.fields),
            embed.footer.text or "",
        ]
    )


async def _seven(guild, *, stored=None):
    """The real builders, on a server with these settings stored."""
    stored = stored or {}
    ops = [
        SetupOperation(
            "bind_channel",
            "logging",
            binding_name="mod_channel",
            target_id=11,
            target_kind="channel",
            metadata={"source": RECOMMENDED, "reason": "The name fits."},
        ),
        *(
            _build_create_op(entry, resource_name="bot-logs")
            for entry in _LOGGING_BINDINGS
            if entry.intent == "general_logs"
        ),
        *await _recommended_cleanup_ops(guild),
        *await _recommended_moderation_ops(guild),
    ]

    async def setting(_guild_id, key, *_):
        return stored.get(key, "")

    option = SimpleNamespace(kind=BindingKind.CHANNEL.value, suggested_name="logs")
    catalogue = SimpleNamespace(find=lambda *_: option)
    with (
        patch("core.runtime.subsystem_schema.get_schema", _SPECS.get),
        patch("utils.db.bindings.get_one", AsyncMock(return_value=None)),
        patch("governance.cleanup.db.get_cleanup_policy", AsyncMock(return_value=None)),
        patch("utils.guild_config_accessors.get_setting_value", setting),
        patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])),
        patch(
            "services.resource_provisioning_catalogue.get_cached_provisioning_catalogue",
            return_value=catalogue,
        ),
    ):
        return await describe_all(ops, guild)


@pytest.mark.asyncio
async def test_seven_suggestions_say_what_changes_now_and_after():
    guild = make_server()
    guild.add(11, "mod-logs", private=True)
    texts = await _seven(guild)
    assert len(texts) == 7
    text = _text(check_embed(texts))
    assert "Apply these 7 changes?" in text
    assert "Nothing has changed yet" in text
    assert "Moderation log: not set → #mod-logs" in text
    assert (
        "Removed messages log, Settings changes log and Coins log: "
        "not set → new **#bot-logs** (staff only)"
    ) in text
    # The built-in default already removes them; "kept" would be wrong.
    assert "removed after 5 seconds → removed after 10 seconds" in text
    assert "Members get a DM with the reason: off → on" in text


@pytest.mark.asyncio
async def test_what_is_already_set_is_left_out():
    guild = make_server()
    guild.add(11, "mod-logs", private=True)
    texts = await _seven(guild, stored={"moderation_require_reason": "true"})
    text = _text(check_embed(texts))
    assert "Apply these 6 changes?" in text
    assert "1 of the 7 is already set this way" in text
    assert "Staff must give a reason" not in text


@pytest.mark.asyncio
async def test_a_private_log_of_that_name_is_used_and_named():
    guild = make_server()
    guild.add(11, "mod-logs", private=True)
    guild.add(12, "bot-logs", private=True)
    text = _text(check_embed(await _seven(guild)))
    assert "Coins log: not set → #bot-logs" in text
    assert "new **" not in text


@pytest.mark.asyncio
async def test_a_public_channel_of_that_name_is_never_used_for_logs():
    guild = make_server()
    guild.add(11, "mod-logs", private=True)
    guild.add(12, "bot-logs")
    texts = await _seven(guild)
    text = _text(check_embed(texts))
    assert "These will not work yet" in text
    assert text.count("already exists") == 1  # one reason, not three
    assert not any(t.creates for t in texts)


@pytest.mark.asyncio
async def test_every_suggestion_has_a_reason_and_no_builder_words():
    guild = make_server()
    guild.add(11, "mod-logs", private=True)
    texts = await _seven(guild)
    terms = _checker()._terms_in
    screens = [
        ready_embed(texts, kept=2),
        check_embed(texts),
        *(one_embed(t, n, 7) for n, t in enumerate(texts, start=1)),
        busy_embed(3, 7),
        result_embed([t.line() for t in texts], []),
        result_embed(["a"], ["b: no"], waiting=1),
        result_embed([], ["b: no"]),
        check_embed([]),
    ]
    assert all(t.why for t in texts)
    for embed in screens:
        text = _text(embed)
        assert not terms(text), (terms(text), text)
        assert "_" not in text.replace("**", "")
        assert "✅" not in text or "live" in text
        assert len(embed) < 6000
        assert all(len(field.value) <= 1024 for field in embed.fields)


def test_someone_elses_reason_is_not_shown_as_advice():
    from services.setup_change_plan import ABSENT, ChangePlanEntry, ChangeValue
    from services.setup_change_text import describe

    op = SetupOperation(
        "set_setting",
        "moderation",
        setting_name="x",
        value="1",
        metadata={"reason": "Operator picked x", "source": "manual"},
    )
    entry = ChangePlanEntry(op, "x", ABSENT, ChangeValue(value="1"), True)
    assert describe(entry, make_server()).why == ""


def test_many_changes_stay_inside_one_field():
    from services.setup_change_text import ChangeText

    texts = [ChangeText("Logs", f"Log {n} " + "x" * 60, "a", str(n)) for n in range(60)]
    embed = check_embed(texts)
    assert "more" in embed.fields[0].value
    assert len(embed.fields[0].value) <= 1024
