"""Uwulock — make a member talk in uwu speak for a while.

Staff lock a member; until the lock ends, every message that member sends
is deleted and reposted in uwu speak under their name (webhook relay — see
``cogs/uwulock/relay.py``). The member cannot lift their own lock. When the
lock ends the bot posts a recap in the channel where it was added: how long
it lasted, how many messages were rewritten, and the most unhinged line.

Commands (Manage Messages, or the bot owner):

  - ``/speechlock add <member> [minutes] [style]`` ·
    ``!speechlock add @member [minutes] [style]`` — style is uwu, pirate,
    gangster or piglatin (``utils/speech_styles.py``); the server's default otherwise
  - ``/speechlock remove <member>``        · ``!speechlock remove @member``
  - ``/speechlock list`` · ``!speechlock`` / ``!speech``: the panel, where any member
    can privately try a style (``views/uwulock/panel.py``)
  - member right-click menu → **Speechlock** (the server's default length)

Whole-server lock (Manage Server **and** Manage Messages, or the bot owner —
both, because Discord shows the whole ``/speechlock`` command only to members
with Manage Messages):

  - ``/speechlock server start [minutes] [style]`` ·
    ``!speechlock server [minutes] [style]`` — every member talks in the style;
    staff (Manage Messages) and bots are exempt; a member's own lock wins
  - ``/speechlock server stop``            · ``!speechlock server stop``

Off by default; a server turns it on in ``!settings`` → Speech styles. All rules
and every write live in :mod:`services.uwulock_service`; this cog resolves
Discord objects, runs the expiry timers and the boot reconcile sweep, and
renders replies.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands

from cogs.uwulock.lock_words import read_lock_words
from cogs.uwulock.recap import recap_text
from cogs.uwulock.stage import (
    SERVER_BURST_LIMIT,
    SERVER_BURST_SECONDS,
    UWULOCK_STAGE_NAME,
    UwulockStage,
)
from core.events import bus
from core.runtime import tasks
from core.runtime.guild_resources import resolve_member
from core.runtime.message_pipeline import register as register_stage
from core.runtime.message_pipeline import unregister as unregister_stage
from core.runtime.permission_checks import (
    app_perms_or_owner,
    member_has_perms_or_owner,
    perms_or_owner,
)
from services import message_repost, uwulock_service
from services.settings_mutation import EVT_SETTINGS_CHANGED
from services.uwulock_config import MAX_MINUTES, MIN_MINUTES, SUBSYSTEM, is_enabled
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
from utils.db.settings import GLOBAL_GUILD_ID
from utils.speech_styles import STYLE_KEYS, STYLES, get_style
from views.uwulock.panel import SpeechPanelView, build_speech_embed

logger = logging.getLogger("bot.cogs.uwulock")

_TIMER_PREFIX = "uwulock:"
# One constant task name: it is also a metrics label, so no per-member ids.
_TIMER_NAME = "uwulock:expiry"
# After a failed expiry (DB blip) the lock is retried this many seconds later.
_EXPIRY_RETRY_SECONDS = 60.0
# Not under the timer prefix: a cog reload must not cut off half the recaps.
_SWITCH_OFF_TASK = "uwulock_switch_off"


def _ping_only(user_id: int) -> discord.AllowedMentions:
    """Ping just this member — never @everyone/@here or roles, whatever the text says."""
    return discord.AllowedMentions(
        everyone=False,
        roles=False,
        replied_user=False,
        users=[discord.Object(user_id)],
    )


_DISABLED_TEXT = (
    "Locks are off in this server. An admin can turn them on: "
    "`!speech`, then **Settings**."
)


def _missing_channel_perms(channel: object, me: discord.Member | None) -> bool:
    if me is None or not hasattr(channel, "permissions_for"):
        return True
    perms = channel.permissions_for(me)  # type: ignore[attr-defined]
    return not (perms.manage_webhooks and perms.manage_messages)


class UwulockCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.webhooks = message_repost.WEBHOOKS
        self._timers: dict[tuple[int, int], asyncio.Task] = {}
        self._reconciled = False
        self._menu = app_commands.ContextMenu(
            name="Speechlock", callback=self._menu_lock
        )
        self._menu.guild_only = True
        self._menu.default_permissions = discord.Permissions(manage_messages=True)
        # One stable reference: the bus unsubscribes by identity.
        self._settings_sub = self._on_settings_changed

    async def cog_load(self) -> None:
        from cogs.uwulock.schemas import register_schemas

        register_schemas()
        register_stage(UwulockStage(self))
        self.bot.tree.add_command(self._menu)
        bus.on(EVT_SETTINGS_CHANGED, self._settings_sub)
        # Hot reload while connected: on_ready will not fire again.
        if self.bot.is_ready():
            self._reconciled = await self._reconcile_locks()

    def cog_unload(self) -> None:
        unregister_stage(UWULOCK_STAGE_NAME)
        bus.off(EVT_SETTINGS_CHANGED, self._settings_sub)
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
        tasks.cancel_other(self._timers.pop(key, None))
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
        tasks.cancel_other(timer)
        if record is not None and ended_by is None:
            await self._post_recap(record)
        return record

    async def _post_recap(self, record: UwuLock, *, switched_off: bool = False) -> None:
        """Post an ended lock's recap where the lock was added.

        A switch-off can end many locks at once, so it pings nobody.
        """
        channel = self.bot.get_channel(record.channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            return
        quiet = record.is_server or switched_off
        try:
            await channel.send(
                recap_text(
                    record,
                    ended_by=None,
                    now=datetime.now(tz=timezone.utc),
                    switched_off=switched_off,
                ),
                allowed_mentions=(
                    discord.AllowedMentions.none()
                    if quiet
                    else _ping_only(record.user_id)
                ),
            )
        except discord.HTTPException:
            logger.info(
                "uwulock: could not post recap in channel %s", record.channel_id
            )

    # -------------------------------------------------------- the off switch

    async def _on_settings_changed(
        self,
        *,
        guild_id: int,
        subsystem: str,
        name: str,
        **_: object,
    ) -> None:
        """Uwulock may have been switched off: end the locks still running.

        Hears every way the setting is written (``!settings``, reset, the
        dashboard). In its own task: the bus gives a handler five seconds, and
        posting many recaps can take longer.
        """
        if subsystem != SUBSYSTEM or name != "enabled":
            return
        # Guild 0 is the default for every server without its own choice.
        guild_ids = (
            uwulock_service.locked_guilds()
            if guild_id == GLOBAL_GUILD_ID
            else [guild_id]
        )
        tasks.spawn(_SWITCH_OFF_TASK, self._end_locks_where_off(guild_ids))

    async def _end_locks_where_off(
        self,
        guild_ids: Iterable[int],
    ) -> set[tuple[int, int]]:
        """End every lock, with its recap, in each guild that has uwulock off.

        Returns the (guild id, user id) of each lock ended.
        If ending fails the locks stay stored but rewrite nothing (the stage
        checks the setting too); their timers or the next boot end them.
        """
        done: set[tuple[int, int]] = set()
        for guild_id in guild_ids:
            try:
                ended = await uwulock_service.end_all_if_off(
                    guild_id,
                    on_ended=self._drop_timers,
                )
            except Exception:  # noqa: BLE001 — one guild must not stop the rest
                logger.exception(
                    "uwulock: could not end locks after switch-off in guild=%s",
                    guild_id,
                )
                continue
            done.update((guild_id, record.user_id) for record in ended)
            for record in ended:
                await self._post_recap(record, switched_off=True)
        return done

    def _drop_timers(self, ended: list[UwuLock]) -> None:
        for record in ended:
            timer = self._timers.pop((record.guild_id, record.user_id), None)
            tasks.cancel_other(timer)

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
        # Switched off while the bot was down (or before the switch ended locks).
        ended = await self._end_locks_where_off(
            sorted(
                {
                    lock.guild_id
                    for lock in locks
                    if self.bot.get_guild(lock.guild_id) is not None
                }
            ),
        )
        now = datetime.now(tz=timezone.utc)
        for lock in locks:
            if (lock.guild_id, lock.user_id) in ended:
                continue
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
            return None, em.error("Bots can't be speechlocked.")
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
                f"This server already has {exc.limit} members speechlocked — "
                "end one first, or raise the limit: `!speech`, then **Settings**.",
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
        what = f"a {chosen.label.lower()} lock {chosen.emoji}"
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
        member: discord.Member | discord.Object,
    ) -> tuple[str | None, discord.Embed | None]:
        """Lift ``member``'s lock; return (recap for ``channel``, error embed)."""
        try:
            record = await self._end_lock(guild.id, member.id, ended_by=actor)
        except SelfUnlockError:
            return None, em.error("Nice try — you can't remove your own speechlock.")
        except UwulockError as exc:
            return None, em.error(str(exc))
        except Exception:  # noqa: BLE001 — the lock stays; say so plainly
            logger.exception(
                "uwulock: remove failed for guild=%s user=%s", guild.id, member.id
            )
            return None, em.error(
                "I couldn't remove that speechlock just now — it is still active. Try again.",
            )
        if record is None:
            return None, em.error("That member isn't locked any more.")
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
            "speechlock wins. Busy channels: past "
            f"{SERVER_BURST_LIMIT} messages in {int(SERVER_BURST_SECONDS)} seconds, "
            "messages stay as written. `/speechlock server stop` ends it."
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

    async def _panel(
        self,
        guild: discord.Guild,
        member: discord.Member | discord.User,
    ) -> tuple[discord.Embed, SpeechPanelView]:
        """The speech styles panel, for what ``member`` may do."""
        server = uwulock_service.get_server_lock(guild.id)
        locks = uwulock_service.active_for_guild(guild.id)
        embed = build_speech_embed(
            enabled=await is_enabled(guild.id),
            server=server,
            locks=locks,
        )
        running = [server, *locks] if server is not None else locks
        return embed, SpeechPanelView(
            member, guild, running, self._stop_from_panel, self.build_help_menu_view
        )

    async def _stop_from_panel(
        self,
        interaction: discord.Interaction,
        user_id: int,
    ) -> tuple[str | None, discord.Embed | None]:
        """End one lock for the panel, by the same rules as the commands."""
        guild: discord.Guild = interaction.guild  # type: ignore[assignment]
        channel, actor = interaction.channel, interaction.user
        if user_id == uwulock_service.SERVER_USER_ID:
            return await self._do_server_unlock(guild, channel, actor)
        member = resolve_member(guild, user_id) or discord.Object(user_id)
        return await self._do_unlock(guild, channel, actor, member)

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu / Community-hub navigation hook: the speech styles panel."""
        if interaction.guild is None:
            return (
                discord.Embed(description="Speech styles only work in a server."),
                discord.ui.View(),
            )
        return await self._panel(interaction.guild, interaction.user)

    # ------------------------------------------------------------ slash

    uwulock_app = app_commands.Group(
        name="speechlock",
        description="Make a member talk in a funny style for a while.",
        guild_only=True,
        default_permissions=discord.Permissions(manage_messages=True),
    )

    @uwulock_app.command(name="add", description="Speechlock a member for a while.")
    @app_commands.describe(
        member="Who has to talk like that.",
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

    @uwulock_app.command(name="remove", description="End a member's speechlock early.")
    @app_commands.describe(member="Who may talk normally again.")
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

    @uwulock_app.command(name="list", description="Who is speechlocked right now.")
    async def list_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed, view = await self._panel(interaction.guild, interaction.user)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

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
        """Member right-click → Speechlock (the server's default length)."""
        if interaction.guild is None:
            return
        if not member_has_perms_or_owner(interaction.user, manage_messages=True):
            await interaction.response.send_message(
                embed=em.error("You need **Manage Messages** to speechlock someone."),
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
    @commands.group(
        name="speechlock",
        # "uwulock" was its name until 2026-12-28, when it had four styles.
        aliases=["uwulock", "speech", "speechstyles"],
        invoke_without_command=True,
        extras={"alias_classification": "legacy_duplicate"},
    )
    async def uwulock(self, ctx: commands.Context) -> None:
        """Try a speech style, or see who is locked into one: ``!speech``."""
        embed, view = await self._panel(ctx.guild, ctx.author)
        view.message = await ctx.send(embed=embed, view=view)

    @uwulock.command(name="add")  # type: ignore[arg-type]
    @perms_or_owner(manage_messages=True)
    async def uwulock_add(
        self,
        ctx: commands.Context,
        member: discord.Member,
        *words: str,
    ) -> None:
        """Lock a member into a style: ``!speechlock add @member 10 pirate``."""
        try:
            minutes, style = read_lock_words(words)
        except ValueError as exc:
            await ctx.send(
                embed=em.error(f"{exc} Example: `!speechlock add @Ann 10 pirate`."),
                delete_after=20,
            )
            return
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
        """End a member's speechlock early: ``!speechlock remove @member``."""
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
        *words: str,
    ) -> None:
        """Lock the whole server into a style: ``!speechlock server 10 pirate``."""
        try:
            # "start" is what the slash command is called.
            minutes, style = read_lock_words(
                words[1:] if words[:1] == ("start",) else words,
            )
        except ValueError as exc:
            await ctx.send(
                embed=em.error(f"{exc} Example: `!speechlock server 10 pirate`."),
                delete_after=20,
            )
            return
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
        """End the whole-server lock: ``!speechlock server stop``."""
        text, error = await self._do_server_unlock(ctx.guild, ctx.channel, ctx.author)
        if error is not None:
            await ctx.send(embed=error, delete_after=10)
            return
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(UwulockCog(bot))
