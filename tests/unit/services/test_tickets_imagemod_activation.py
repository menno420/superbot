"""Tickets work safely + image moderation activates properly (owner, 2026-12-21).

Tickets:
- opening FAILS CLOSED when the channel can't be made private (it used to log
  and carry on, leaving a "private" ticket readable by everyone who can see the
  category);
- ``!ticket add`` on someone who can already see the ticket says so instead of
  reporting a fake success (2026-12-20 report);
- ``!ticket remove`` refuses to lock the opener out of their own ticket;
- ``!ticketpanel`` refuses to post a panel that would only show members an error.

Image moderation:
- the image bytes are sent (OpenAI could not download a public URL in a live
  probe), with the plain URL as a fallback;
- switching the master on is enough (clear-cut categories default on);
- ``run_self_test`` reports the real problem (no key, refused key, empty reply);
- the status embed says plainly whether images are actually being scanned;
- the 🔎 test button is managers-only.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from core.runtime.ai.providers.base import ProviderUnavailableError
from services import image_moderation_service as ims
from services import ticket_mutation as tm
from services import ticket_service as ts
from services.image_moderation_config import ImageModerationPolicy
from services.lifecycle import contracts as lc

# --------------------------------------------------------------------------- #
# Tickets
# --------------------------------------------------------------------------- #


def _cfg() -> ts.TicketConfig:
    return ts.TicketConfig(
        guild_id=1,
        enabled=True,
        staff_role_id=9,
        category_id=None,
        log_channel_id=None,
        panel_channel_id=None,
        panel_message_id=None,
        max_open_per_user=1,
        ping_staff_on_open=True,
    )


def _wire_open(monkeypatch, guild):
    monkeypatch.setattr(
        tm.ticket_service,
        "check_open_eligibility",
        AsyncMock(return_value=ts.OpenEligibility(True, ts.REASON_OK, 0, 1)),
    )
    monkeypatch.setattr(tm.ticket_service, "get_config", AsyncMock(return_value=_cfg()))
    result = lc.LifecycleResult(
        mutation_id="m",
        guild_id=1,
        domain="channel",
        operation="create",
        outcome=lc.SUCCESS,
        reversibility=lc.COMPENSATABLE,
        steps=(lc.StepResult(target_id=555, target_name="ticket-bob", ok=True),),
    )
    monkeypatch.setattr(
        tm,
        "ChannelLifecycleService",
        MagicMock(return_value=MagicMock(create_channels=AsyncMock(return_value=result))),
    )

    @asynccontextmanager
    async def _txn():
        yield MagicMock(name="conn")

    monkeypatch.setattr(tm.db, "transaction", _txn)
    create_row = AsyncMock(return_value=7)
    monkeypatch.setattr(tm.db, "ticket_create", create_row)
    monkeypatch.setattr(tm, "emit_audit_action", AsyncMock(return_value=True))
    monkeypatch.setattr(tm.bus, "emit", AsyncMock())
    monkeypatch.setattr(tm.guild_resources, "resolve_role", lambda *_a, **_k: None)
    return create_row


def _guild(channel):
    g = MagicMock()
    g.id = 1
    g.default_role = MagicMock(name="everyone")
    g.me = MagicMock(name="me")
    g.get_channel.return_value = channel
    g.fetch_channel = AsyncMock(side_effect=discord.NotFound(MagicMock(status=404), "x"))
    return g


def _opener():
    m = MagicMock()
    m.id = 2
    m.display_name = "bob"
    return m


def _text_channel(*, edit_fails: bool):
    ch = MagicMock(spec=discord.TextChannel)
    ch.id = 555
    ch.edit = AsyncMock(
        side_effect=discord.Forbidden(MagicMock(status=403), "Missing Permissions")
        if edit_fails
        else None,
    )
    ch.delete = AsyncMock()
    return ch


@pytest.mark.asyncio
async def test_open_fails_closed_when_privacy_cannot_be_applied(monkeypatch):
    channel = _text_channel(edit_fails=True)
    create_row = _wire_open(monkeypatch, _guild(channel))
    result = await tm.open_ticket(_guild(channel), _opener(), "help")
    assert not result.success
    assert result.reason == "privacy_failed"
    assert "Manage Roles" in result.message
    channel.delete.assert_awaited_once()
    create_row.assert_not_awaited()


@pytest.mark.asyncio
async def test_open_fails_closed_when_channel_cannot_be_resolved(monkeypatch):
    guild = _guild(None)
    create_row = _wire_open(monkeypatch, guild)
    result = await tm.open_ticket(guild, _opener(), "help")
    assert not result.success
    assert result.reason == "privacy_failed"
    create_row.assert_not_awaited()


@pytest.mark.asyncio
async def test_open_succeeds_when_privacy_applies(monkeypatch):
    channel = _text_channel(edit_fails=False)
    guild = _guild(channel)
    create_row = _wire_open(monkeypatch, guild)
    result = await tm.open_ticket(guild, _opener(), "help")
    assert result.success
    overwrites = channel.edit.await_args.kwargs["overwrites"]
    assert overwrites[guild.default_role].view_channel is False
    channel.delete.assert_not_awaited()
    create_row.assert_awaited_once()


@pytest.mark.asyncio
async def test_add_member_who_already_has_access_is_a_no_op():
    channel = MagicMock()
    channel.permissions_for.return_value = MagicMock(view_channel=True)
    channel.set_permissions = AsyncMock()
    member = MagicMock()
    member.mention = "<@2>"
    result = await tm.add_participant(channel, member, MagicMock())
    assert "already" in result.message
    channel.set_permissions.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_member_without_access_grants_it(monkeypatch):
    channel = MagicMock()
    channel.id = 555
    channel.guild.id = 1
    channel.permissions_for.return_value = MagicMock(view_channel=False)
    channel.set_permissions = AsyncMock()
    monkeypatch.setattr(
        tm.ticket_service, "get_ticket_for_channel", AsyncMock(return_value={"id": 3})
    )
    monkeypatch.setattr(tm, "emit_audit_action", AsyncMock(return_value=True))
    member = MagicMock()
    member.mention = "<@4>"
    result = await tm.add_participant(channel, member, MagicMock())
    assert result.success and "Added" in result.message
    channel.set_permissions.assert_awaited_once()


@pytest.mark.asyncio
async def test_remove_refuses_the_opener(monkeypatch):
    monkeypatch.setattr(
        tm.ticket_service,
        "get_ticket_for_channel",
        AsyncMock(return_value={"id": 3, "opener_id": 2}),
    )
    channel = MagicMock()
    channel.set_permissions = AsyncMock()
    member = MagicMock()
    member.id = 2
    result = await tm.remove_participant(channel, member, MagicMock())
    assert not result.success
    assert "opened this ticket" in result.message
    channel.set_permissions.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("cfg", [None, "unset"])
async def test_ticketpanel_refuses_before_setup(monkeypatch, cfg):
    import cogs.ticket_cog as tc

    config = None if cfg is None else MagicMock(is_set_up=False)
    monkeypatch.setattr(tc.ticket_service, "get_config", AsyncMock(return_value=config))
    post = AsyncMock()
    monkeypatch.setattr(tc, "post_launcher", post)
    cog = tc.TicketCog.__new__(tc.TicketCog)
    ctx = MagicMock()
    ctx.guild.id = 1
    ctx.send = AsyncMock()
    await tc.TicketCog.ticket_panel.callback(cog, ctx)
    post.assert_not_awaited()
    assert "!ticketsetup" in ctx.send.await_args.args[0]


@pytest.mark.asyncio
async def test_ticketpanel_posts_when_set_up(monkeypatch):
    import cogs.ticket_cog as tc

    monkeypatch.setattr(
        tc.ticket_service,
        "get_config",
        AsyncMock(return_value=MagicMock(is_set_up=True)),
    )
    post = AsyncMock()
    monkeypatch.setattr(tc, "post_launcher", post)
    cog = tc.TicketCog.__new__(tc.TicketCog)
    ctx = MagicMock()
    ctx.guild.id = 1
    ctx.message.add_reaction = AsyncMock()
    await tc.TicketCog.ticket_panel.callback(cog, ctx)
    post.assert_awaited_once_with(ctx.channel)


# --------------------------------------------------------------------------- #
# Image moderation
# --------------------------------------------------------------------------- #


def _attachment(*, size=1000, data=b"\x89PNGfake", read_fails=False):
    a = MagicMock()
    a.url = "https://cdn.discordapp.com/attachments/1/2/cat.png?ex=1"
    a.size = size
    a.content_type = "image/png"
    a.filename = "cat.png"
    a.read = AsyncMock(side_effect=OSError("gone") if read_fails else None, return_value=data)
    return a


@pytest.mark.asyncio
async def test_bytes_are_sent_as_a_data_url():
    from cogs.image_moderation import listener

    seen: list[str] = []

    async def classify(url):
        seen.append(url)
        return {"sexual": 0.0}

    await listener._classify_attachment(classify, _attachment())
    assert len(seen) == 1
    assert seen[0].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_falls_back_to_url_when_inline_scan_fails():
    from cogs.image_moderation import listener

    seen: list[str] = []

    async def classify(url):
        seen.append(url)
        if url.startswith("data:"):
            raise RuntimeError("400 bad image")
        return {"sexual": 0.0}

    await listener._classify_attachment(classify, _attachment())
    assert seen[0].startswith("data:")
    assert seen[1].startswith("https://cdn.discordapp.com/")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "attachment",
    [
        pytest.param(dict(size=50 * 1024 * 1024), id="too-big"),
        pytest.param(dict(read_fails=True), id="unreadable"),
    ],
)
async def test_large_or_unreadable_images_use_the_url(attachment):
    from cogs.image_moderation import listener

    seen: list[str] = []

    async def classify(url):
        seen.append(url)
        return {}

    await listener._classify_attachment(classify, _attachment(**attachment))
    assert seen == ["https://cdn.discordapp.com/attachments/1/2/cat.png?ex=1"]


@pytest.mark.asyncio
async def test_missing_key_is_not_retried():
    from cogs.image_moderation import listener

    classify = AsyncMock(side_effect=ProviderUnavailableError("no key"))
    with pytest.raises(ProviderUnavailableError):
        await listener._classify_attachment(classify, _attachment())
    assert classify.await_count == 1


@pytest.mark.asyncio
async def test_master_switch_alone_scans_images(monkeypatch):
    """With default categories, turning the master on is enough to act."""
    from cogs.image_moderation import listener

    monkeypatch.setattr(
        listener.image_moderation_config,
        "load_policy",
        AsyncMock(return_value=ImageModerationPolicy(enabled=True)),
    )
    acted = AsyncMock()
    monkeypatch.setattr(listener, "_act", acted)
    message = MagicMock()
    message.guild.id = 1
    message.author.roles = []
    message.attachments = [_attachment()]
    result = await listener.process_message(
        MagicMock(),
        message,
        classifier=AsyncMock(return_value={"sexual": 0.99}),
    )
    assert result.deleted
    acted.assert_awaited_once()


@pytest.mark.asyncio
async def test_self_test_reports_success():
    result = await ims.run_self_test(AsyncMock(return_value={"sexual": 0.0}))
    assert result.ok and "works" in result.message


@pytest.mark.asyncio
async def test_self_test_sends_a_data_url():
    classify = AsyncMock(return_value={"sexual": 0.0})
    await ims.run_self_test(classify)
    assert classify.await_args.args[0].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_self_test_reports_missing_key():
    result = await ims.run_self_test(AsyncMock(side_effect=ProviderUnavailableError("x")))
    assert not result.ok and "OPENAI_API_KEY" in result.message


@pytest.mark.asyncio
async def test_self_test_reports_refused_key():
    exc = RuntimeError("Forbidden")
    exc.status_code = 403  # type: ignore[attr-defined]
    result = await ims.run_self_test(AsyncMock(side_effect=exc))
    assert not result.ok and "HTTP 403" in result.message


@pytest.mark.asyncio
async def test_self_test_reports_empty_scores():
    result = await ims.run_self_test(AsyncMock(return_value={}))
    assert not result.ok and "without any category scores" in result.message


def _embed_text(policy: ImageModerationPolicy) -> str:
    from cogs.image_moderation_cog import ImageModeration

    return ImageModeration._policy_embed(policy).description or ""


def test_status_says_off_on_a_fresh_server():
    assert "**Off**" in _embed_text(ImageModerationPolicy())


def test_status_warns_when_on_but_no_category():
    policy = ImageModerationPolicy(
        enabled=True,
        sexual_enabled=False,
        violence_enabled=False,
        harassment_enabled=False,
        hate_enabled=False,
    )
    assert "every category is off" in _embed_text(policy)


def test_status_says_active_when_scanning():
    assert "**Active**" in _embed_text(ImageModerationPolicy(enabled=True))


@pytest.mark.asyncio
async def test_scan_test_button_refuses_non_managers():
    from views.moderation.image_scan_test import ImageScanTestButton

    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    with patch(
        "views.moderation.image_scan_test.member_has_perms_or_owner",
        return_value=False,
    ), patch.object(ims, "run_self_test", AsyncMock()) as run:
        await ImageScanTestButton().callback(interaction)
    run.assert_not_awaited()
    assert "Only server managers" in interaction.response.send_message.await_args.args[0]


@pytest.mark.asyncio
async def test_scan_test_button_reports_the_result():
    from views.moderation.image_scan_test import ImageScanTestButton

    interaction = MagicMock()
    interaction.followup.send = AsyncMock()
    with patch(
        "views.moderation.image_scan_test.member_has_perms_or_owner",
        return_value=True,
    ), patch(
        "views.moderation.image_scan_test.safe_defer",
        AsyncMock(return_value=True),
    ), patch.object(
        ims,
        "run_self_test",
        AsyncMock(return_value=ims.SelfTestResult(True, "✅ works")),
    ):
        await ImageScanTestButton().callback(interaction)
    interaction.followup.send.assert_awaited_once_with("✅ works", ephemeral=True)


def test_imagemod_status_view_carries_the_test_button():
    from views.moderation.image_scan_test import ImageScanTestButton, add_scan_test_button

    view = add_scan_test_button(discord.ui.View())
    assert any(isinstance(c, ImageScanTestButton) for c in view.children)
