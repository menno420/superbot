"""Private owner monitor. The bot-created, channel-bound Discord webhook is the opt-in.

No token in settings, database or logs. Rediscover the hook each tick, including
after a restart and during a database outage. Never use the runtime error webhook.
"""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta

import discord

import config
from core.runtime import tasks
from core.runtime.ai import image_budget
from services import command_tree_sync, health_snapshot_service, usage_service
from services.health_contracts import (
    HealthAudience,
    HealthSnapshot,
    HealthSnapshotRequest,
)
from utils.db import settings_audit

CHANNEL = "superbot-monitor"
INTERVAL = 600
log = logging.getLogger(__name__)


def candidate(channel: object) -> bool:
    return (
        isinstance(channel, discord.TextChannel)
        and channel.name == CHANNEL
        and not channel.is_news()
        and config.is_platform_owner(channel.guild.owner_id)
    )


def private(channel: discord.TextChannel) -> bool:
    """Fail closed on incomplete membership, extra viewers (including admins) or drift."""
    guild = channel.guild
    if not candidate(channel) or guild.unavailable or not guild.chunked or not guild.me:
        return False
    permissions = channel.permissions_for(guild.me)
    return (
        channel.overwrites_for(guild.default_role).view_channel is False
        and permissions.manage_webhooks
        and permissions.read_message_history
        and permissions.send_messages
        and permissions.embed_links
        and {m.id for m in channel.members} == {guild.owner_id, guild.me.id}
    )


async def binding(
    channel: discord.TextChannel, *, actor: int | None = None
) -> discord.Webhook | None:
    """Only an explicit platform-owner click can provision a missing hook."""
    if not private(channel) or (actor is not None and actor != channel.guild.owner_id):
        return None
    name = f"SuperBot monitor · {channel.id}"
    for hook in await channel.webhooks():
        if hook.name == name:
            if (
                hook.channel_id == channel.id
                and hook.user
                and hook.user.id == channel.guild.me.id
                and hook.token
            ):
                return hook
            return None
    if actor is None or not private(channel) or actor != channel.guild.owner_id:
        return None
    return await channel.create_webhook(
        name=name, reason="Private SuperBot monitor enabled by owner"
    )


# Unconditional workers in bot1.main and DiagnosticCog.cog_load only.
_WORKERS = {
    "runtime_lock_heartbeat": "Runtime lock",
    "health_server": "Readiness server",
    "usage_writer": "Usage writer",
    "process_memory_sampler": "Memory sampler",
    "lifecycle_close_driver": "Shutdown driver",
    "diagnostic:admin-monitor": "Monitor",
}
_LOOPS = (
    ("UtilityCog", "_reminder_loop", "Reminders"),
    ("CountersCog", "_counter_sync_loop", "Counters"),
    ("RoleGrantsCog", "_sweep_loop", "Role expiry"),
    ("RoleCog", "role_check", "Daily roles"),
)


def background(bot: discord.Client, now: datetime) -> tuple[str, ...]:
    """Only fixed labels leave this probe. A registration cannot prove progress."""
    counts = Counter(t.get_name() for t in tasks.active() if t.get_name() in _WORKERS)
    issues = [
        f"{label} · {'duplicate' if counts[name] else 'missing'}"
        for name, label in _WORKERS.items()
        if counts[name] != 1
    ]
    lookup = getattr(bot, "get_cog", None)
    for cog, attr, label in _LOOPS:
        try:
            instance = lookup(cog) if lookup else None
            loop = getattr(instance, attr, None)
            if cog == "CountersCog" and instance is not None:
                # should_attempt consumes a skip. Read only the existing streak.
                backoff = getattr(instance, "_backoff", None)
                if backoff and any(backoff.fail_streak(g.id) >= 2 for g in bot.guilds):
                    issues.append(
                        "Counters · repeated sync failures · automatic backoff"
                    )
            if loop is None:
                state = "unknown"
            elif loop.failed():
                state = "failed"
            elif not loop.is_running():
                state = "stopped"
            elif (due := loop.next_iteration) is None:
                state = "schedule unknown"
            elif now - due > timedelta(seconds=INTERVAL):
                state = "over 10 min late"
            else:
                continue
        except Exception:
            state = "unknown"
        issues.append(f"{label} · {state}")
    return tuple(issues)


@dataclass(frozen=True)
class Reading:
    health: HealthSnapshot | None
    usage: usage_service.Report | None
    settings: str
    changes: tuple[str, ...] | None = ()
    background_issues: tuple[str, ...] | None = None


async def recent_changes(bot: discord.Client, owner: int) -> tuple[str, ...] | None:
    if not config.is_platform_owner(owner):
        raise PermissionError
    try:
        servers = {g.id: g.name for g in bot.guilds}
        servers[0] = "Global defaults"
        rows = await asyncio.wait_for(settings_audit.recent_metadata(list(servers)), 4)
        return tuple(
            f"<t:{int(row['at'].timestamp())}:R> · {discord.utils.escape_markdown(servers[row['guild_id']][:40])} · "
            f"`{row['subsystem'][:30]}.{row['name'][:42]}` · {row['actor_type']}"
            for row in rows
        )
    except Exception as exc:
        log.warning("Monitor audit unavailable (%s)", type(exc).__name__)
        return None


async def daily_pair(
    owner: int, end: datetime
) -> tuple[usage_service.Report, usage_service.Report]:
    current, previous = await asyncio.gather(
        usage_service.closed_day(owner, end),
        usage_service.closed_day(owner, end - timedelta(days=1)),
    )
    return current, previous


async def collect(bot: discord.Client, owner: int) -> Reading:
    if not config.is_platform_owner(owner):
        raise PermissionError
    health: HealthSnapshot | BaseException
    usage: usage_service.Report | BaseException
    health, usage = await asyncio.gather(
        asyncio.wait_for(
            health_snapshot_service.collect_snapshot(
                HealthSnapshotRequest(
                    audience=HealthAudience.PLATFORM_OWNER,
                    include_fresh_consistency=True,
                ),
                bot=bot,
            ),
            12,
        ),
        asyncio.wait_for(usage_service.overview(owner), 12),
        return_exceptions=True,
    )
    for result in (health, usage):
        if isinstance(result, BaseException):
            log.warning("Monitor read unavailable (%s)", type(result).__name__)
    budget = image_budget.current()
    sync = command_tree_sync.env_enabled(config.AUTO_SYNC_COMMANDS)
    settings = (
        f"AI {'on' if config.AI_ENABLED else 'off'} · Command sync {'on' if sync else 'off'}\n"
        f"Images · {budget.member_images:,} per member/day · {budget.daily:,} neurons/day"
        f" · {budget.monthly:,}/month"
    )
    if budget.refused:
        settings += f"\n⚠ {len(budget.refused)} budget overrides rejected"
    return Reading(
        health if isinstance(health, HealthSnapshot) else None,
        usage if isinstance(usage, usage_service.Report) else None,
        settings,
        await recent_changes(bot, owner),
        background(bot, discord.utils.utcnow()),
    )
