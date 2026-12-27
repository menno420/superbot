"""The check of prepared setup changes says what it found, and no more than that."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)
from services.setup_advisor_review import NOTHING_PREPARED, review_draft
from services.setup_operations import SetupOperation
from views.setup.changes import checked_embed


def _perms(**on):
    names = (
        "view_channel", "send_messages", "embed_links", "manage_channels",
        "manage_roles", "manage_messages",
    )
    return SimpleNamespace(administrator=False, **{n: on.get(n, True) for n in names})


@pytest.fixture
def guild():
    everyone = SimpleNamespace(id=1, name="@everyone")
    me = SimpleNamespace(id=2, guild_permissions=_perms())
    guild = MagicMock(spec=discord.Guild)
    guild.id, guild.owner_id, guild.me, guild.default_role = 1, 3, me, everyone
    guild.unavailable = False
    guild.text_channels = []

    def room(id_, name, *, private=False, posts=True):
        channel = MagicMock(spec=discord.TextChannel)
        channel.id, channel.name, channel.guild = id_, name, guild
        channel.permissions_for.side_effect = lambda who: _perms(
            view_channel=who is not everyone or not private,
            send_messages=posts,
            manage_messages=posts,
        )
        channel.overwrites = {}
        channel.overwrites_for.return_value = SimpleNamespace(
            view_channel=False if private else None
        )
        guild.text_channels.append(channel)

    room(10, "welcome")
    room(11, "mod-log", private=True)
    room(12, "silent", posts=False)
    guild.get_channel.side_effect = lambda id_: next(
        (c for c in guild.text_channels if c.id == id_), None
    )
    guild.get_role.return_value = None
    return guild


@pytest.fixture(autouse=True)
def schemas():
    def small(value):
        if value > 10:
            raise ValueError("at most 10")

    def setting(name, type_, **more):
        return SettingSpec(
            name=name, value_type=type_, default=type_(), settings_key=name,
            capability_required="a.b.c", hint="", **more,
        )

    found = {
        "logging": SubsystemSchema(
            subsystem="logging",
            bindings=(
                BindingSpec(
                    name="mod_channel", kind=BindingKind.CHANNEL, required=False,
                    hint="", capability_required="a.b.c",
                ),
            ),
        ),
        "welcome": SubsystemSchema(
            subsystem="welcome",
            settings=(
                setting("channel", str, input_hint="channel"),
                setting("role", str, input_hint="role"),
                setting("count", int, validator=small),
                setting("on", bool),
            ),
        ),
    }
    with (
        patch("core.runtime.subsystem_schema._REGISTRY", found),
        patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])),
    ):
        yield


def bind(target, name="mod_channel"):
    return SetupOperation(
        kind="bind_channel", subsystem="logging", binding_name=name,
        target_id=target, target_kind="channel",
    )


def setting(name, value):
    return SetupOperation(
        kind="set_setting", subsystem="welcome", setting_name=name, value=value
    )


POSTS = SetupOperation(kind="add_automation_rule", subsystem="automation")


async def verdicts(guild, *ops):
    return [check.verdict for check in (await review_draft(guild, ops)).checks]


@pytest.mark.asyncio
async def test_an_empty_draft_is_not_praised(guild):
    review = await review_draft(guild, [])
    assert review.summary == NOTHING_PREPARED
    assert not review.all_work
    assert "✅" not in checked_embed(review).title


@pytest.mark.asyncio
async def test_everything_can_work_only_when_everything_was_checked(guild):
    good = [bind(11), setting("channel", "10"), setting("on", True)]
    review = await review_draft(guild, good)
    assert review.all_work
    assert "All 3 changes can work" in review.summary
    assert "✅" in checked_embed(review).title

    review = await review_draft(guild, [*good, POSTS])
    assert not review.all_work
    assert "could not check **1 of 4**" in review.summary
    assert "✅" not in checked_embed(review).title


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "op",
    [
        bind(999),  # gone
        bind(10),  # a staff log everybody can read
        bind(None),
        bind(11, "rules_channel"),  # no such slot
        setting("channel", "999"),
        setting("channel", "12"),  # SuperBot can't post there
        setting("channel", "#welcome"),
        setting("role", "77"),
        setting("count", 11),
        setting("count", "many"),
        setting("nothing", "x"),
        SetupOperation(
            kind="set_role_threshold", subsystem="role", setting_name="xp",
            target_id=77, value=5,
        ),
        SetupOperation(
            kind="set_cog_routing", subsystem="governance", value="xp",
            target_kind="channel", target_id=999,
        ),
        SetupOperation(
            kind="set_cleanup_policy", subsystem="cleanup", target_kind="channel",
            target_id=12, value={"delete_invalid_commands": True},
        ),
    ],
)
async def test_a_mistake_is_never_praised(guild, op):
    review = await review_draft(guild, [bind(11), op])
    assert [check.verdict for check in review.checks] == ["works", "fails"]
    assert review.checks[1].why
    assert "**1 of 2** will not work" in review.summary
    assert review.checks[1].why in str(checked_embed(review).to_dict())


@pytest.mark.asyncio
async def test_new_channels_need_the_permission(guild):
    make = SetupOperation(
        kind="create_channel", subsystem="logging", binding_name="mod_channel",
        resource_name="mod-log", resource_mode="create",
    )
    assert await verdicts(guild, make) == ["works"]
    guild.me.guild_permissions = _perms(manage_channels=False)
    assert await verdicts(guild, make) == ["fails"]


@pytest.mark.asyncio
async def test_a_check_that_breaks_is_unknown_not_fine(guild):
    guild.get_channel.side_effect = RuntimeError("cache")
    with patch(
        "services.setup_change_text.describe_all", AsyncMock(side_effect=RuntimeError)
    ):
        review = await review_draft(guild, [bind(11)])
    assert [check.verdict for check in review.checks] == ["unknown"]


@pytest.mark.asyncio
async def test_a_server_that_is_not_loaded_is_unknown(guild):
    guild.unavailable = True
    assert await verdicts(guild, bind(11)) == ["unknown"]


@pytest.mark.asyncio
async def test_no_ai_and_no_snapshot(guild):
    with (
        patch("services.setup_ai_advisor.build_advisor", side_effect=AssertionError),
        patch("services.guild_snapshot.collect", side_effect=AssertionError),
        patch("services.ai_gateway.get_default_gateway", side_effect=AssertionError),
    ):
        assert await verdicts(guild, bind(11)) == ["works"]


def test_a_newer_draft_is_mentioned():
    from services.setup_advisor_review import DraftReview

    assert "newer" in str(checked_embed(DraftReview(), same=False).to_dict())
    assert "newer" not in str(checked_embed(DraftReview()).to_dict())
