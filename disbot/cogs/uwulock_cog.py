"""Uwulock — make a member talk in uwu speak for a while.

Staff lock a member; until the lock ends, every message that member sends
is deleted and reposted in uwu speak under their name (webhook relay — see
``cogs/uwulock/relay.py``). The member cannot lift their own lock. When the
lock ends the bot posts a recap in the channel where it was added: how long
it lasted, how many messages were rewritten, and the most unhinged line.

Commands (Manage Messages, or the bot owner):

  - ``/uwulock add <member> [minutes] [style]`` ·
    ``!uwulock add @member [minutes] [style]`` — style is uwu, pirate or
    gangster (``utils/speech_styles.py``); the server's default otherwise
  - ``/uwulock remove <member>``        · ``!uwulock remove @member``
  - ``/uwulock list``                   · ``!uwulock``
  - member right-click menu → **Uwulock** (the server's default length)

Whole-server lock (Manage Server **and** Manage Messages, or the bot owner —
both, because Discord shows the whole ``/uwulock`` command only to members
with Manage Messages):

  - ``/uwulock server start [minutes] [style]`` ·
    ``!uwulock server [minutes] [style]`` — every member talks in the style;
    staff (Manage Messages) and bots are exempt; a member's own lock wins
  - ``/uwulock server stop``            · ``!uwulock server stop``

Off by default — a server turns it on in ``!settings`` → Uwulock. All rules
and every write live in :mod:`services.uwulock_service`; this cog resolves
Discord objects, runs the expiry timers and the boot reconcile sweep, and
renders replies.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from cogs.uwulock.relay import WebhookCache
from cogs.uwulock.stage import (
    SERVER_BURST_LIMIT,
    SERVER_BURST_SECONDS,
    UWULOCK_STAGE_NAME,
    UwulockStage,
)
from core.runtime import tasks
from core.runtime.message_pipeline import register as register_stage
from core.runtime.message_pipeline import unregister as unregister_stage
from core.runtime.permission_checks import (
    app_perms_or_owner,
    member_has_perms_or_owner,
    perms_or_owner,
)
from services import uwulock_service
from services.uwulock_config import MAX_MINUTES, MIN_MINUTES
from services.uwulock_service import (
    SelfUnlockError,
    UwuLock,
    UwulockDisabledError,
    UwulockDurationError,
    UwulockError,
    UwulockLimitError,
    UwulockStyleError,
)
from utils import embeds as em
from utils.speech_styles import STYLE_KEYS, STYLES, get_style

logger = logging.getLogger("bot.cogs.uwulock")

_COLOR = discord.Color.from_rgb(255, 143, 199)
_TIMER_PREFIX = "uwulock:"
# One constant task name: it is also a metrics label, so no per-member ids.
_TIMER_NAME = "uwulock:expiry"
# After a failed expiry (DB blip) the lock is retried this many seconds later.
_EXPIRY_RETRY_SECONDS = 60.0


def _ping_only(user_id: int) -> discord.AllowedMentions:
    """Ping just this member — never @everyone/@here or roles, whatever the text says."""
    return discord.AllowedMentions(
        everyone=False,
        roles=False,
        replied_user=False,
        users=[discord.Object(user_id)],
    )


_DISABLED_TEXT = (
    "Uwulock is off on this server. An admin can turn it on in "
    "`!settings` → **Uwulock**."
)


def format_duration(seconds: float) -> str:
    """``613`` → ``"10 minutes 13 seconds"`` (largest two units)."""
    total = max(0, int(round(seconds)))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    parts: list[str] = []
    for value, unit in ((hours, "hour"), (minutes, "minute"), (secs, "second")):
        if value:
            parts.append(f"{value} {unit}{'' if value == 1 else 's'}")
    return " ".join(parts[:2]) or "0 seconds"


def recap_text(
    lock: UwuLock,
    *,
    ended_by: discord.abc.User | None,
    now: datetime,
    quote_line: bool = True,
) -> str:
    """The end-of-lock recap.

    ``quote_line`` must be ``False`` when the recap is posted anywhere but the
    lock's own channel: the top line was written there, and quoting it in
    another channel could expose a private channel's text.
    """
    lasted = format_duration((now - lock.locked_at).total_seconds())
    style = get_style(lock.style)
    if lock.is_server:
        return _server_recap_text(
            lock,
            style_locked=style.locked,
            style_label=style.label,
            ended_by=ended_by,
            lasted=lasted,
            quote_line=quote_line,
        )
    member = f"<@{lock.user_id}>"
    if ended_by is None:
        head = f"⏰ Time's up. {member} was {style.locked} for **{lasted}**"
    else:
        lock_name = "uwulock" if style.key == "uwu" else f"{style.label.lower()} lock"
        head = f"🔓 {ended_by.mention} lifted {member}'s {lock_name} after **{lasted}**"
    if lock.message_count == 0:
        return f"{head} and didn't send a single message."
    plural = "" if lock.message_count == 1 else "s"
    text = f"{head} and sent **{lock.message_count}** message{plural}."
    if lock.top_line and quote_line:
        quoted = "\n".join(f"> {line}" for line in lock.top_line.splitlines()[:6])
        text += f"\n-# Most unhinged line:\n{quoted}"
    return text


def _server_recap_text(
    lock: UwuLock,
    *,
    style_locked: str,
    style_label: str,
    ended_by: discord.abc.User | None,
    lasted: str,
    quote_line: bool,
) -> str:
    """The recap for a whole-server lock (posted with no pings at all)."""
    if ended_by is None:
        head = f"⏰ Time's up. The whole server was {style_locked} for **{lasted}**"
    else:
        head = (
            f"🔓 {ended_by.mention} lifted the server-wide "
            f"{style_label.lower()} lock after **{lasted}**"
        )
    if lock.message_count == 0:
        return f"{head}, and nobody said a word."
    plural = "" if lock.message_count == 1 else "s"
    text = f"{head}: **{lock.message_count}** message{plural} rewritten."
    if lock.top_line and quote_line:
        quoted = "\n".join(f"> {line}" for line in lock.top_line.splitlines()[:6])
        text += f"\n-# Most unhinged line in this channel:\n{quoted}"
    return text


def _missing_channel_perms(channel: object, me: discord.Member | None) -> bool:
    if me is None or not hasattr(channel, "permissions_for"):
        return True
    perms = channel.permissions_for(me)  # type: ignore[attr-defined]
    return not (perms.manage_webhooks and perms.manage_messages)


class UwulockCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.webhooks = WebhookCache()
        self._timers: dict[tuple[int, int], asyncio.Task] = {}
        self._reconciled = False
        self._menu = app_commands.ContextMenu(name="Uwulock", callback=self._menu_lock)
        self._menu.guild_only = True
        self._menu.default_permissions = discord.Permissions(manage_messages=True)

    async def cog_load(self) -> None:
        from cogs.uwulock.schemas import register_schemas

        register_schemas()
        register_stage(UwulockStage(self))
        self.bot.tree.add_command(self._menu)
        # Hot reload while connected: on_ready will not fire again.
        if self.bot.is_ready():
            self._reconciled = await self._reconcile_locks()

    def cog_unload(self) -> None:
        unregister_stage(UWULOCK_STAGE_NAME)
        self.bot.tree.remove_command(self._menu.name, type=self._menu.type)
        tasks.cancel_by_prefix(_TIMER_PREFIX)
        self._timers.clear()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._reconciled:
            return
        # Only a sweep that could read the locks counts as done: after a DB
        # blip the next ready event (reconnect) tries again.
        self._reconciled = await self._reconcile_locks()

    # ------------------------------------------------------------ timers

    def _schedule_expiry(self, lock: UwuLock) -> None:
        key = (lock.guild_id, lock.user_id)
        if old := self._timers.pop(key, None):
            old.cancel()
        delay = (lock.unlock_at - datetime.now(tz=timezone.utc)).total_seconds()

        async def _expire() -> None:
            try:
                await asyncio.sleep(max(0.0, delay))
                await self._end_lock(lock.guild_id, lock.user_id, ended_by=None)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — never let a timer crash the loop
                logger.exception(
                    "uwulock: expiry failed for guild=%s user=%s; retrying",
                    lock.guild_id,
                    lock.user_id,
                )
                # The row is still stored: try again shortly rather than
                # leaving it (and its recap) until the next restart.
                retry_at = datetime.now(tz=timezone.utc) + timedelta(
                    seconds=_EXPIRY_RETRY_SECONDS,
                )
                self._schedule_expiry(replace(lock, unlock_at=retry_at))
            finally:
                if self._timers.get(key) is asyncio.current_task():
                    self._timers.pop(key, None)

        self._timers[key] = tasks.spawn(_TIMER_NAME, _expire())

    async def _end_lock(
        self,
        guild_id: int,
        user_id: int,
        *,
        ended_by: discord.abc.User | None,
    ) -> UwuLock | None:
        """End a lock and post the recap in the lock's channel (expiry path).

        The service refuses a self-unlock before anything changes, so the
        expiry timer is only cancelled once the lock really ended.
        """
        record = await uwulock_service.unlock(
            guild_id,
            user_id,
            actor_id=ended_by.id if ended_by else None,
            reason="expired" if ended_by is None else "removed",
        )
        timer = self._timers.pop((guild_id, user_id), None)
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()
        if record is None or ended_by is not None:
            return record
        channel = self.bot.get_channel(record.channel_id)
        if isinstance(channel, discord.abc.Messageable):
            try:
                await channel.send(
                    recap_text(
                        record, ended_by=None, now=datetime.now(tz=timezone.utc)
                    ),
                    allowed_mentions=(
                        discord.AllowedMentions.none()
                        if record.is_server
                        else _ping_only(record.user_id)
                    ),
                )
            except discord.HTTPException:
                logger.info(
                    "uwulock: could not post recap in channel %s", record.channel_id
                )
        return record

    async def _reconcile_locks(self) -> bool:
        """Boot recovery: end overdue locks, reschedule the rest.

        Returns ``False`` when the persisted locks could not be read, so the
        caller retries on the next ready event instead of giving up.
        """
        try:
            locks = await uwulock_service.load_all()
        except Exception:  # noqa: BLE001 — retried on the next ready event
            logger.exception("uwulock: failed to read persisted locks for reconcile")
            return False
        now = datetime.now(tz=timezone.utc)
        for lock in locks:
            try:
                if self.bot.get_guild(lock.guild_id) is None:
                    await uwulock_service.unlock(
                        lock.guild_id,
                        lock.user_id,
                        actor_id=None,
                        reason="guild_gone",
                    )
                elif lock.unlock_at <= now:
                    await self._end_lock(lock.guild_id, lock.user_id, ended_by=None)
                else:
                    self._schedule_expiry(lock)
            except Exception:  # noqa: BLE001 — isolate one bad row from the sweep
                logger.exception(
                    "uwulock: failed to reconcile lock guild=%s user=%s",
                    lock.guild_id,
                    lock.user_id,
                )
        return True

    # ------------------------------------------------------------ shared logic

    async def _do_lock(
        self,
        guild: discord.Guild,
        channel: object,
        actor: discord.abc.User,
        member: discord.Member,
        minutes: int | None,
        style: str | None = None,
    ) -> tuple[str | None, discord.Embed | None]:
        """Lock ``member``; return (public text, error embed)."""
        if member.bot:
            return None, em.error("Bots can't be uwulocked.")
        try:
            lock = await uwulock_service.lock(
                guild.id,
                member.id,
                actor_id=actor.id,
                channel_id=getattr(channel, "id", 0),
                minutes=minutes,
                style=style,
            )
        except UwulockDisabledError:
            return None, em.error(_DISABLED_TEXT)
        except UwulockLimitError as exc:
            return None, em.error(
                f"This server already has {exc.limit} members uwulocked — "
                "remove one first, or raise the limit in `!settings` → **Uwulock**.",
            )
        except UwulockDurationError:
            return None, em.error(
                f"Pick a length between {MIN_MINUTES} and {MAX_MINUTES} minutes.",
            )
        except UwulockStyleError:
            return None, em.error(
                f"Pick a style: {', '.join(f'`{key}`' for key in STYLE_KEYS)}.",
            )
        self._schedule_expiry(lock)
        ends = int(lock.unlock_at.timestamp())
        chosen = get_style(lock.style)
        what = (
            "uwulock"
            if chosen.key == "uwu"
            else f"a {chosen.label.lower()} lock {chosen.emoji}"
        )
        text = (
            f"✅ {actor.mention} · Added {member.mention} to {what}. "
            f"It ends <t:{ends}:R>.\n"
            "-# No escape: they can't remove this lock themselves."
        )
        if _missing_channel_perms(channel, guild.me):
            text += (
                "\n⚠️ I need **Manage Messages** and **Manage Webhooks** here "
                "to rewrite their messages."
            )
        return text, None

    async def _do_unlock(
        self,
        guild: discord.Guild,
        channel: object,
        actor: discord.abc.User,
        member: discord.Member,
    ) -> tuple[str | None, discord.Embed | None]:
        """Lift ``member``'s lock; return (recap for ``channel``, error embed)."""
        try:
            record = await self._end_lock(guild.id, member.id, ended_by=actor)
        except SelfUnlockError:
            return None, em.error("Nice try — you can't remove your own uwulock.")
        except UwulockError as exc:
            return None, em.error(str(exc))
        except Exception:  # noqa: BLE001 — the lock stays; say so plainly
            logger.exception(
                "uwulock: remove failed for guild=%s user=%s", guild.id, member.id
            )
            return None, em.error(
                "I couldn't remove that uwulock just now — it is still active. Try again.",
            )
        if record is None:
            return None, em.error(f"{member.display_name} isn't uwulocked.")
        return recap_text(
            record,
            ended_by=actor,
            now=datetime.now(tz=timezone.utc),
            quote_line=getattr(channel, "id", None) == record.channel_id,
        ), None

    async def _do_server_lock(
        self,
        guild: discord.Guild,
        channel: object,
        actor: discord.abc.User,
        minutes: int | None,
        style: str | None,
    ) -> tuple[str | None, discord.Embed | None]:
        """Lock the whole server; return (public text, error embed)."""
        try:
            lock = await uwulock_service.lock_server(
                guild.id,
                actor_id=actor.id,
                channel_id=getattr(channel, "id", 0),
                minutes=minutes,
                style=style,
            )
        except UwulockDisabledError:
            return None, em.error(_DISABLED_TEXT)
        except UwulockDurationError:
            return None, em.error(
                f"Pick a length between {MIN_MINUTES} and {MAX_MINUTES} minutes.",
            )
        except UwulockStyleError:
            return None, em.error(
                f"Pick a style: {', '.join(f'`{key}`' for key in STYLE_KEYS)}.",
            )
        self._schedule_expiry(lock)
        chosen = get_style(lock.style)
        text = (
            f"{chosen.emoji} {actor.mention} · The whole server is now "
            f"{chosen.locked} until <t:{int(lock.unlock_at.timestamp())}:R>.\n"
            "-# Staff (Manage Messages) and bots talk normally; a member's own "
            "uwulock wins. Busy channels: past "
            f"{SERVER_BURST_LIMIT} messages in {int(SERVER_BURST_SECONDS)} seconds, "
            "messages stay as written. `/uwulock server stop` ends it."
        )
        if _missing_channel_perms(channel, guild.me):
            text += (
                "\n⚠️ I need **Manage Messages** and **Manage Webhooks** in a "
                "channel to rewrite messages there."
            )
        return text, None

    async def _do_server_unlock(
        self,
        guild: discord.Guild,
        channel: object,
        actor: discord.abc.User,
    ) -> tuple[str | None, discord.Embed | None]:
        """Lift the whole-server lock; return (recap for ``channel``, error)."""
        try:
            record = await self._end_lock(
                guild.id, uwulock_service.SERVER_USER_ID, ended_by=actor
            )
        except Exception:  # noqa: BLE001 — the lock stays; say so plainly
            logger.exception("uwulock: server stop failed for guild=%s", guild.id)
            return None, em.error(
                "I couldn't stop the server lock just now — it is still active. "
                "Try again.",
            )
        if record is None:
            return None, em.error("The server isn't locked.")
        return recap_text(
            record,
            ended_by=actor,
            now=datetime.now(tz=timezone.utc),
            quote_line=getattr(channel, "id", None) == record.channel_id,
        ), None

    def _list_embed(self, guild: discord.Guild) -> discord.Embed:
        locks = uwulock_service.active_for_guild(guild.id)
        server = uwulock_service.get_server_lock(guild.id)
        embed = discord.Embed(title="🔒 Uwulock", color=_COLOR)
        lines = []
        if server is not None:
            lines.append(
                f"🌐 **Whole server** — {get_style(server.style).emoji} "
                f"{server.style}, ends <t:{int(server.unlock_at.timestamp())}:R> · "
                f"{server.message_count} rewritten",
            )
        lines.extend(
            f"{get_style(lock.style).emoji} <@{lock.user_id}> — ends "
            f"<t:{int(lock.unlock_at.timestamp())}:R> · "
            f"{lock.message_count} rewritten"
            for lock in locks
        )
        embed.description = "\n".join(lines) or "Nobody is uwulocked right now."
        embed.add_field(
            name="How it works",
            value=(
                "`/uwulock add @member [minutes] [style]` (or right-click a "
                "member → **Uwulock**) makes the bot repost their messages in "
                "a speech style until the lock ends: "
                + ", ".join(f"{s.emoji} {s.key}" for s in STYLES.values())
                + ". They can't remove it themselves. "
                "`/uwulock remove @member` ends it early. "
                "`/uwulock server start` locks everyone but staff "
                "(Manage Server + Manage Messages)."
            ),
            inline=False,
        )
        return embed

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu / Community-hub navigation hook — who is locked now."""
        from views.base import HubView

        if interaction.guild is None:
            return (
                discord.Embed(description="Uwulock is only available in a server."),
                discord.ui.View(),
            )
        return self._list_embed(interaction.guild), HubView(interaction.user)

    # ------------------------------------------------------------ slash

    uwulock_app = app_commands.Group(
        name="uwulock",
        description="Make a member talk in uwu speak for a while.",
        guild_only=True,
        default_permissions=discord.Permissions(manage_messages=True),
    )

    @uwulock_app.command(name="add", description="Uwulock a member for a while.")
    @app_commands.describe(
        member="Who to uwulock.",
        minutes="How long (minutes). Leave empty for the server's default.",
        style="How they talk. Leave empty for the server's default.",
    )
    @app_commands.choices(
        style=[
            app_commands.Choice(name=f"{s.label} — {s.speak}", value=s.key)
            for s in STYLES.values()
        ],
    )
    @app_perms_or_owner(manage_messages=True)
    async def add_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        minutes: app_commands.Range[int, MIN_MINUTES, MAX_MINUTES] | None = None,
        style: str | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        text, error = await self._do_lock(
            interaction.guild,
            interaction.channel,
            interaction.user,
            member,
            minutes,
            style,
        )
        if error is not None:
            await interaction.response.send_message(embed=error, ephemeral=True)
            return
        await interaction.response.send_message(
            text,
            allowed_mentions=_ping_only(member.id),
        )

    @uwulock_app.command(name="remove", description="End a member's uwulock early.")
    @app_commands.describe(member="Whose uwulock to end.")
    @app_perms_or_owner(manage_messages=True)
    async def remove_slash(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
    ) -> None:
        if interaction.guild is None:
            return
        text, error = await self._do_unlock(
            interaction.guild, interaction.channel, interaction.user, member
        )
        if error is not None:
            await interaction.response.send_message(embed=error, ephemeral=True)
            return
        await interaction.response.send_message(
            text,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @uwulock_app.command(name="list", description="Who is uwulocked right now.")
    async def list_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        await interaction.response.send_message(
            embed=self._list_embed(interaction.guild),
            ephemeral=True,
        )

    server_app = app_commands.Group(
        name="server",
        description="Lock the whole server into a speech style.",
        parent=uwulock_app,
    )

    @server_app.command(name="start", description="Make everyone talk in a style.")
    @app_commands.describe(
        minutes="How long (minutes). Leave empty for the server's default.",
        style="How everyone talks. Leave empty for the server's default.",
    )
    @app_commands.choices(
        style=[
            app_commands.Choice(name=f"{s.label} — {s.speak}", value=s.key)
            for s in STYLES.values()
        ],
    )
    @app_perms_or_owner(manage_guild=True, manage_messages=True)
    async def server_start_slash(
        self,
        interaction: discord.Interaction,
        minutes: app_commands.Range[int, MIN_MINUTES, MAX_MINUTES] | None = None,
        style: str | None = None,
    ) -> None:
        if interaction.guild is None:
            return
        text, error = await self._do_server_lock(
            interaction.guild, interaction.channel, interaction.user, minutes, style
        )
        if error is not None:
            await interaction.response.send_message(embed=error, ephemeral=True)
            return
        await interaction.response.send_message(
            text, allowed_mentions=discord.AllowedMentions.none()
        )

    @server_app.command(name="stop", description="End the whole-server lock.")
    @app_perms_or_owner(manage_guild=True, manage_messages=True)
    async def server_stop_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        text, error = await self._do_server_unlock(
            interaction.guild, interaction.channel, interaction.user
        )
        if error is not None:
            await interaction.response.send_message(embed=error, ephemeral=True)
            return
        await interaction.response.send_message(
            text, allowed_mentions=discord.AllowedMentions.none()
        )

    async def _menu_lock(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
    ) -> None:
        """Member right-click → Uwulock (the server's default length)."""
        if interaction.guild is None:
            return
        if not member_has_perms_or_owner(interaction.user, manage_messages=True):
            await interaction.response.send_message(
                embed=em.error("You need **Manage Messages** to uwulock someone."),
                ephemeral=True,
            )
            return
        text, error = await self._do_lock(
            interaction.guild,
            interaction.channel,
            interaction.user,
            member,
            None,
        )
        if error is not None:
            await interaction.response.send_message(embed=error, ephemeral=True)
            return
        await interaction.response.send_message(
            text,
            allowed_mentions=_ping_only(member.id),
        )

    # ------------------------------------------------------------ prefix

    @commands.guild_only()
    @commands.group(name="uwulock", invoke_without_command=True)
    async def uwulock(self, ctx: commands.Context) -> None:
        """Who is uwulocked right now: ``!uwulock``."""
        await ctx.send(embed=self._list_embed(ctx.guild))

    @uwulock.command(name="add")  # type: ignore[arg-type]
    @perms_or_owner(manage_messages=True)
    async def uwulock_add(
        self,
        ctx: commands.Context,
        member: discord.Member,
        minutes: int | None = None,
        style: str | None = None,
    ) -> None:
        """Uwulock a member: ``!uwulock add @member [minutes] [style]``."""
        text, error = await self._do_lock(
            ctx.guild, ctx.channel, ctx.author, member, minutes, style
        )
        if error is not None:
            await ctx.send(embed=error, delete_after=10)
            return
        await ctx.send(text, allowed_mentions=_ping_only(member.id))

    @uwulock.command(name="remove")  # type: ignore[arg-type]
    @perms_or_owner(manage_messages=True)
    async def uwulock_remove(
        self, ctx: commands.Context, member: discord.Member
    ) -> None:
        """End a member's uwulock early: ``!uwulock remove @member``."""
        text, error = await self._do_unlock(ctx.guild, ctx.channel, ctx.author, member)
        if error is not None:
            await ctx.send(embed=error, delete_after=10)
            return
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())

    @uwulock.group(name="server", invoke_without_command=True)  # type: ignore[arg-type]
    @perms_or_owner(manage_guild=True, manage_messages=True)
    async def uwulock_server(
        self,
        ctx: commands.Context,
        minutes: int | None = None,
        style: str | None = None,
    ) -> None:
        """Lock the whole server: ``!uwulock server [minutes] [style]``."""
        text, error = await self._do_server_lock(
            ctx.guild, ctx.channel, ctx.author, minutes, style
        )
        if error is not None:
            await ctx.send(embed=error, delete_after=10)
            return
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())

    @uwulock_server.command(name="stop")  # type: ignore[arg-type]
    @perms_or_owner(manage_guild=True, manage_messages=True)
    async def uwulock_server_stop(self, ctx: commands.Context) -> None:
        """End the whole-server lock: ``!uwulock server stop``."""
        text, error = await self._do_server_unlock(ctx.guild, ctx.channel, ctx.author)
        if error is not None:
            await ctx.send(embed=error, delete_after=10)
            return
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(UwulockCog(bot))
