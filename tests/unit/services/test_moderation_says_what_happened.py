"""Ranks, names, timeouts and alerts: the bot says what Discord really did."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.moderation_cog import ModerationCog
from services import (
    automod_config,
    message_filters,
    moderation_config,
    moderation_service,
    security_config,
    security_service,
)
from services import moderation_helpers as helpers
from services.lifecycle import contracts as lc
from utils.helpers import _parse_member
from views.moderation import modals

FORBIDDEN = discord.Forbidden(MagicMock(status=403), "no")


# --- who may moderate whom ---


def _ranked(uid, rank):
    return SimpleNamespace(id=uid, top_role=rank)


def test_the_server_owner_needs_no_role():
    owner, helper, plain = _ranked(1, 0), _ranked(2, 0), _ranked(3, 0)
    guild = SimpleNamespace(owner=owner, owner_id=1, me=_ranked(9, 5), id=7)
    guild.get_member = {1: owner, 2: helper}.get
    cog = ModerationCog(MagicMock())

    def panel(actor):
        return helpers._can_act_on_interaction(
            SimpleNamespace(guild=guild, user=actor), plain
        )

    def command(actor):
        return cog._can_act_on(SimpleNamespace(guild=guild, author=actor), plain)

    for ask in (panel, command):
        assert ask(owner) is None
        assert "equal or higher role" in ask(helper)
    # Never above the bot itself, and the owner stays untouchable.
    assert "higher role than me" in helpers.rank_refusal(guild, owner, _ranked(4, 5))
    assert "server owner" in helpers.rank_refusal(guild, helper, owner)


# --- names typed in a form ---


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("John", 1),
        ("@John", 1),
        ("JOHN", 1),
        ("@johnny_b", 1),
        ("sam", None),  # two people: never guess
        ("@Sam", 2),  # spelled exactly
        ("@", None),
        ("nobody", None),
    ],
)
def test_a_typed_name_finds_the_member(typed, found):
    members = [
        SimpleNamespace(id=1, name="johnny_b", display_name="John"),
        SimpleNamespace(id=2, name="s1", display_name="Sam"),
        SimpleNamespace(id=3, name="s2", display_name="SAM"),
    ]
    member = _parse_member(SimpleNamespace(members=members), typed)
    assert getattr(member, "id", None) == found


# --- farewell DMs ---


@pytest.fixture
def policy(monkeypatch):
    chosen = moderation_config.ModerationPolicy(dm_on_action=True, max_timeout_minutes=60)
    monkeypatch.setattr(
        moderation_config, "load_policy", AsyncMock(return_value=chosen)
    )
    monkeypatch.setattr(moderation_service, "_record_action", AsyncMock())
    return chosen


@pytest.mark.parametrize("action", ["kick", "ban"])
@pytest.mark.parametrize(
    ("allowed", "bot_rank", "told"), [(True, 5, True), (False, 5, False), (True, 1, False)]
)
async def test_no_farewell_when_the_bot_cannot_remove(policy, action, allowed, bot_rank, told):
    member = MagicMock(spec=discord.Member, id=4, top_role=1, send=AsyncMock())
    guild = member.guild = MagicMock(owner_id=1)
    guild.me = SimpleNamespace(
        guild_permissions=discord.Permissions(kick_members=allowed, ban_members=allowed),
        top_role=bot_rank,
    )
    # Discord has the last word: the removal itself is always tried.
    member.kick = guild.ban = AsyncMock(side_effect=None if told else FORBIDDEN)
    call = (
        moderation_service.kick(member, reason="x")
        if action == "kick"
        else moderation_service.ban(guild, member, reason="x")
    )
    if told:
        await call
    else:
        with pytest.raises(discord.Forbidden):
            await call
    assert member.send.await_count == int(told)


# --- timeouts ---


async def test_the_timeout_reply_names_the_time_applied(policy, monkeypatch):
    member = MagicMock(mention="@bob", timeout=AsyncMock(), send=AsyncMock())
    monkeypatch.setattr(modals, "_parse_member", lambda *_: member)
    monkeypatch.setattr(modals, "_can_act_on_interaction", lambda *_: None)
    monkeypatch.setattr(modals, "safe_defer", AsyncMock(return_value=True))
    said = AsyncMock()
    monkeypatch.setattr(modals, "safe_followup", said)
    modal = modals._TimeoutModal()
    modal.member_input._value, modal.duration_input._value = "bob", "1440"
    await modal.on_submit(MagicMock(guild_id=7))

    text = said.await_args.args[1]
    assert "60 minute(s)" in text and "longest this server allows" in text
    assert "1440" not in text
    reason = moderation_service._record_action.await_args.kwargs["reason"]
    assert reason.startswith("60m:")
    until = member.timeout.await_args.args[0]
    assert until - datetime.now(timezone.utc) <= timedelta(minutes=60)


def test_an_ordinary_timeout_reads_as_before():
    assert helpers.render_timeout_line("@bob", 30, 30) == "⏳ @bob timed out for 30 minute(s)."


# --- raid and new-account alerts ---


def _join(monkeypatch, **over):
    chosen = security_config.SecurityPolicy(enabled=True, alert_channel_id=5, **over)
    monkeypatch.setattr(security_config, "load_policy", AsyncMock(return_value=chosen))
    alert = AsyncMock()
    monkeypatch.setattr(security_service, "_post_alert", alert)
    monkeypatch.setattr(security_service, "_emit", AsyncMock())
    security_service.reset_state()
    member = MagicMock(id=8, created_at=datetime.now(timezone.utc))
    member.guild.id = 1
    return member, alert


@pytest.mark.parametrize(
    ("outcome", "hold", "says", "never"),
    [
        (lc.BLOCKED, 60, "could **not** turn on slowmode", "Raised"),
        (lc.SUCCESS, 60, "for 60s (auto-restored)", "not"),
        (lc.SUCCESS, 0, "stays until you change it", "auto-restored"),
    ],
)
async def test_the_raid_alert_follows_the_slowmode(monkeypatch, outcome, hold, says, never):
    member, alert = _join(
        monkeypatch, raid_enabled=True, raid_join_count=1, raid_slowmode_channel_id=3,
        raid_slowmode_seconds=30, raid_lockdown_seconds=hold,
    )
    channel = SimpleNamespace(id=3, guild=member.guild, slowmode_delay=0)
    monkeypatch.setattr(
        security_service.guild_resources, "resolve_channel", lambda *_a, **_k: channel
    )
    monkeypatch.setattr(
        security_service,
        "ChannelLifecycleService",
        lambda: SimpleNamespace(apply=AsyncMock(return_value=SimpleNamespace(outcome=outcome))),
    )
    monkeypatch.setattr(security_service, "_hold_then_lift", AsyncMock())
    monkeypatch.setattr(security_service, "_clear_lock_after", AsyncMock())
    await security_service.handle_member_join(member)
    text = alert.await_args.args[2].description
    assert says in text and never not in text
    security_service.reset_state()


@pytest.mark.parametrize(
    ("error", "says"),
    [(FORBIDDEN, "still here"), (RuntimeError("late"), "check whether they are still here")],
)
async def test_a_failed_kick_of_a_new_account_is_reported(monkeypatch, error, says):
    member, alert = _join(
        monkeypatch, age_enabled=True, age_min_days=7, age_action=security_config.ACTION_KICK
    )
    monkeypatch.setattr(moderation_service, "kick", AsyncMock(side_effect=error))
    await security_service.handle_member_join(member)
    text = alert.await_args.args[2].description
    assert says in text and "alert-only" not in text
    assert ("refused" in text) is (error is FORBIDDEN)


# --- what the screens say ---


@pytest.mark.parametrize(
    ("action", "says"),
    [("ban", "automatic ban at 2"), ("timeout", "automatic timeout at 2"), ("none", "nothing automatic")],
)
async def test_the_panel_shows_the_servers_own_warning_rule(monkeypatch, action, says):
    chosen = moderation_config.ModerationPolicy(warn_threshold=2, warn_escalation_action=action)
    monkeypatch.setattr(moderation_config, "load_policy", AsyncMock(return_value=chosen))
    guild = MagicMock(id=7)
    guild.me.top_role.position = 3
    embed, _ = await ModerationCog(MagicMock()).build_help_menu_view(MagicMock(guild=guild))
    warn = next(f for f in embed.fields if "Warn" in f.name)
    assert says in warn.value


async def test_history_reads_like_a_history(monkeypatch):
    when = datetime(2026, 12, 25, tzinfo=timezone.utc)
    rows = [
        {"action": "auto_delete:cleanup.prohibited_words", "timestamp": when, "moderator_id": 0, "reason": "Prohibited word match"},
        {"action": "warn", "timestamp": when, "moderator_id": 9, "reason": "x" * 2000},
        {"action": "auto_delete:new.rule", "timestamp": "old text", "moderator_id": 0, "reason": None},
    ]
    member = SimpleNamespace(display_name="bob")
    embed = helpers.build_mod_logs_embed(member, rows)
    names = [f.name for f in embed.fields]
    assert names == [
        "🗑️ Message removed (blocked word)", "⚠️ Warned", "🗑️ Message removed (automatic rule)",
    ]
    text = "\n".join(f.value for f in embed.fields)
    assert "by SuperBot" in text and "by <@9>" in text and "<@0>" not in text
    assert discord.utils.format_dt(when, "f") in text
    assert len(helpers.build_mod_logs_embed(member, rows[1:2] * 10)) < 6000


def test_automod_says_or_more():
    policy = automod_config.AutomodPolicy(spam_count=5)
    said = [message_filters.about(f, policy) for f in message_filters.FILTERS]
    assert "5 or more messages in 7 seconds." in said
    assert not any("{" in text or ">" in text for text in said)
