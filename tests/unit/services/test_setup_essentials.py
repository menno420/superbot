"""The shared setup-essentials checklist (2026-12-20 fresh-server test).

Setup said "Help desk on", Check my setup said "5 of 6" with the help desk
missing, and Server Management said "15% configured". The help desk keeps its
config in its own ticket table (no schema), so the readiness scan could never
see it — it is now probed where it lives.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services import setup_essentials


def _report(configured: set[str]):
    return SimpleNamespace(
        per_subsystem=tuple(
            SimpleNamespace(
                subsystem=key,
                bindings_bound=1 if key in configured else 0,
                settings_configured=0,
            )
            for key, _ in setup_essentials.ESSENTIALS
        ),
    )


_FIVE = {"welcome", "moderation", "automod", "logging", "xp"}


@pytest.mark.asyncio
async def test_help_desk_counts_when_tickets_are_on_with_a_staff_role():
    cfg = SimpleNamespace(is_set_up=True)
    with (
        patch(
            "services.setup_readiness.collect",
            new=AsyncMock(return_value=_report(_FIVE)),
        ),
        patch("services.ticket_service.get_config", new=AsyncMock(return_value=cfg)),
    ):
        status = await setup_essentials.collect(1)
    assert status.done == 6
    assert status.complete
    assert status.headline() == "6 of 6 essentials set up"


@pytest.mark.asyncio
async def test_help_desk_missing_when_tickets_not_set_up():
    with (
        patch(
            "services.setup_readiness.collect",
            new=AsyncMock(return_value=_report(_FIVE)),
        ),
        patch("services.ticket_service.get_config", new=AsyncMock(return_value=None)),
    ):
        status = await setup_essentials.collect(1)
    assert status.done == 5
    assert [i.key for i in status.items if not i.done] == ["ticket"]


@pytest.mark.asyncio
async def test_probe_failures_read_as_not_set_up_and_never_raise():
    with (
        patch(
            "services.setup_readiness.collect",
            new=AsyncMock(side_effect=RuntimeError("db down")),
        ),
        patch(
            "services.ticket_service.get_config",
            new=AsyncMock(side_effect=RuntimeError("db down")),
        ),
    ):
        status = await setup_essentials.collect(1)
    assert status.done == 0
    assert status.total == len(setup_essentials.ESSENTIALS)


@pytest.mark.asyncio
async def test_check_my_setup_uses_the_shared_checklist():
    from views.setup import essential_setup as es

    cfg = SimpleNamespace(is_set_up=True)
    guild = SimpleNamespace(id=1)
    with (
        patch(
            "services.setup_readiness.collect",
            new=AsyncMock(return_value=_report(_FIVE)),
        ),
        patch("services.ticket_service.get_config", new=AsyncMock(return_value=cfg)),
    ):
        embed = await es.build_check_setup_embed(guild)
    assert "Everything essential is set up" in embed.description
    assert "✅ Help desk" in embed.fields[0].value


@pytest.mark.asyncio
async def test_setup_status_shows_the_same_essentials_count():
    from cogs.setup._helpers import setup_status_reply

    status = SimpleNamespace(headline=lambda: "5 of 6 essentials set up")
    member = SimpleNamespace()
    guild = SimpleNamespace(id=1)
    with (
        patch(
            "cogs.setup._helpers.setup_session.resume_session",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "cogs.setup._helpers.setup_access.is_setup_admin",
            return_value=True,
        ),
        patch(
            "services.setup_draft.count",
            new=AsyncMock(return_value=0),
        ),
        patch(
            "services.setup_essentials.collect",
            new=AsyncMock(return_value=status),
        ),
        patch(
            "views.setup._anchor.push_setup_notice",
            new=AsyncMock(return_value=False),
        ),
    ):
        text, embed = await setup_status_reply(guild, member)
    field = next(f for f in embed.fields if f.name == "Essentials")
    assert "5 of 6 essentials set up" in field.value


@pytest.mark.asyncio
@pytest.mark.parametrize("has_channel", [True, False])
async def test_a_switch_that_is_on_without_its_channel_is_not_done(has_channel):
    """A new server read "Greeting new members" and "Activity logging" as done."""
    report = SimpleNamespace(
        per_subsystem=tuple(
            SimpleNamespace(subsystem=key, bindings_bound=0, settings_configured=1)
            for key in ("welcome", "logging", "automod")
        )
    )
    policy = SimpleNamespace(channel_id=5 if has_channel else None)
    with (
        patch("services.setup_readiness.collect", new=AsyncMock(return_value=report)),
        patch("services.ticket_service.get_config", new=AsyncMock(return_value=None)),
        patch("services.welcome_config.load_policy", new=AsyncMock(return_value=policy)),
        patch(
            "utils.guild_config_accessors.get_setting_value",
            new=AsyncMock(return_value="5" if has_channel else ""),
        ),
    ):
        status = await setup_essentials.collect(1)
    done = {item.key for item in status.items if item.done}
    assert done == ({"welcome", "logging", "automod"} if has_channel else {"automod"})
