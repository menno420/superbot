"""Event sign-ups — ``!signup`` / ``/signup``, the closing timers, the live counts.

Staff post a message with answer buttons (``views/event_signups.py``); members
press one. The rows belong to ``services/event_signup_service.py``.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import resources, tasks
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.permission_checks import app_perms_or_owner, perms_or_owner
from services import event_signup_service
from services.event_signup_config import (
    DEFAULT_OPTIONS,
    DEFAULT_PARTLY_PERCENT,
    MAX_DETAILS_LEN,
    MAX_TITLE_LEN,
    SOCIAL_SEASON_GOAL,
    SOCIAL_SEASON_TITLE,
    social_season_options,
)
from services.event_signup_service import Answer, Signup, SignupError
from utils.duration import parse_duration
from views.base import send_panel
from views.event_signups import (
    SignupPanelView,
    SignupView,
    can_organise,
    panel_embed,
    signup_embed,
)

logger = logging.getLogger("bot.cogs.event_signup")

# The counts on the message: at most one edit per window, however many clicks.
_REFRESH_DELAY_SECONDS = 3
# A timed close that failed (a database hiccup) is tried again after this.
_CLOSE_RETRY_SECONDS = 60
# Discord sometimes drops a connection; discord.py does not retry all of those.
_CONNECTION_ERRORS = (
    aiohttp.ClientError,
    asyncio.TimeoutError,
    discord.DiscordServerError,
)
_REPAINT_RETRY_SECONDS = (1, 5, 15)


class EventSignupCog(commands.Cog):
    """Post sign-ups, keep their counts current and close them on time."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self._reconciled = False
        self._close_tasks: dict[int, asyncio.Task] = {}
        self._refresh_pending: set[int] = set()
        # One lock per sign-up, so a late count never repaints a closed one.
        self._locks: dict[int, asyncio.Lock] = {}

    async def cog_load(self) -> None:
        # The buttons under every sign-up survive restarts.
        self.bot.add_view(SignupView())
        # A reload while connected gets no new on_ready.
        if self.bot.is_ready():
            await self._reconcile()

    def cog_unload(self) -> None:
        tasks.cancel_by_prefix("event_signup:")
        self._close_tasks.clear()
        self._refresh_pending.clear()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._reconciled:
            return
        self._reconciled = True
        await self._reconcile()

    async def _reconcile(self) -> None:
        """After a restart: restart the closing timers and repaint the counts."""
        try:
            signups = await event_signup_service.all_open()
        except Exception:  # noqa: BLE001 — no sign-ups is not fatal
            logger.exception("event_signup: failed to read open sign-ups")
            return
        for signup in signups:
            if self.bot.get_guild(signup.guild_id) is None:
                continue  # not in that server (now); teardown drops its rows
            self._schedule_close(signup)
            self.request_refresh(signup.id)

    # ------------------------------------------------------------ the message

    def _message(self, signup: Signup) -> discord.PartialMessage | None:
        guild = self.bot.get_guild(signup.guild_id)
        channel = guild.get_channel(signup.channel_id) if guild else None
        if not isinstance(channel, discord.TextChannel) or signup.message_id is None:
            return None
        return channel.get_partial_message(signup.message_id)

    async def _answers(self, signup: Signup) -> list[Answer]:
        """The answers of members who are still in the server."""
        answers = await event_signup_service.answers(signup.id)
        guild = self.bot.get_guild(signup.guild_id)
        if guild is None or guild.unavailable or not guild.chunked:
            return answers  # the member list can't be trusted: count everybody
        present = resources.resolve_members(guild, (a.user_id for a in answers))
        return [a for a in answers if a.user_id in present]

    async def _repaint(self, signup: Signup) -> None:
        """Put the current counts on the message; try again when Discord is away."""
        message = self._message(signup)
        if message is None:
            return
        for wait in (*_REPAINT_RETRY_SECONDS, None):
            try:
                await message.edit(
                    embed=signup_embed(signup, await self._answers(signup)),
                    view=SignupView(signup),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                return
            except _CONNECTION_ERRORS:
                if wait is None:
                    raise
                await asyncio.sleep(wait)

    def request_refresh(self, signup_id: int) -> None:
        """Update the counts soon; a burst of clicks becomes one edit."""
        if signup_id in self._refresh_pending:
            return
        self._refresh_pending.add(signup_id)

        async def _refresh() -> None:
            try:
                await asyncio.sleep(_REFRESH_DELAY_SECONDS)
            finally:
                # Before the read: a click from here on gets its own update.
                self._refresh_pending.discard(signup_id)
            try:
                async with self._locks.setdefault(signup_id, asyncio.Lock()):
                    signup = await event_signup_service.get(signup_id)
                    if signup is not None and signup.is_open:
                        await self._repaint(signup)
            except discord.NotFound:
                # Somebody deleted the message, so nobody can answer any more.
                await self.close_signup(signup_id, actor_id=None)
            except Exception:  # noqa: BLE001 — a stale count is harmless
                logger.warning(
                    "event_signup: count update failed for #%s",
                    signup_id,
                    exc_info=True,
                )

        tasks.spawn(f"event_signup:refresh:{signup_id}", _refresh())

    # ------------------------------------------------------------ open, close

    async def open_signup(
        self,
        guild: discord.Guild | None,
        channel: object,
        host: discord.abc.User,
        *,
        title: str,
        closes: str = "",
        details: str = "",
        answers: str = "",
        partly_percent: int | None = None,
    ) -> str:
        """Post a sign-up; return the confirmation (raises SignupError).

        ``partly_percent`` makes it a Bloons Social Season sign-up, with the
        ready-made answers and the forecast.
        """
        if guild is None or not isinstance(channel, discord.TextChannel):
            raise SignupError("Do this in a text channel of a server.")
        open_seconds = None
        if closes.strip():
            open_seconds = parse_duration(closes)
            if open_seconds is None:
                raise SignupError(
                    "I couldn't read that closing time. Use for example `12h`, "
                    "`3d` or `1w`.",
                )
        perms = channel.permissions_for(guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            raise SignupError(
                f"I need View Channel, Send Messages and Embed Links in {channel.mention}.",
            )
        if partly_percent is not None:
            options, goal = social_season_options(partly_percent), SOCIAL_SEASON_GOAL
        else:
            goal = None
            options = (
                event_signup_service.parse_options(answers)
                if answers.strip()
                else DEFAULT_OPTIONS
            )
        signup = await event_signup_service.create(
            guild_id=guild.id,
            channel_id=channel.id,
            host_id=host.id,
            title=title,
            details=details,
            options=options,
            goal=goal,
            open_seconds=open_seconds,
        )
        try:
            message = await channel.send(
                embed=signup_embed(signup, []),
                view=SignupView(signup),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except _CONNECTION_ERRORS as exc:
            await event_signup_service.discard(signup.id)
            raise SignupError("Discord didn't answer. Please try again.") from exc
        except discord.HTTPException as exc:
            await event_signup_service.discard(signup.id)
            raise SignupError(
                f"Discord refused the message in {channel.mention}. "
                "An emoji in one of the answers can be the reason.",
            ) from exc
        await event_signup_service.attach_message(signup, message.id)
        self._schedule_close(signup)
        return (
            f"Sign-up #{signup.id} is open: {message.jump_url}\n"
            "Press ⚙️ Organiser under it to see the names or to close it."
        )

    def _schedule_close(self, signup: Signup, *, retry_in: float | None = None) -> None:
        if signup.closes_at is None:
            return
        old = self._close_tasks.pop(signup.id, None)
        if old is not None and old is not asyncio.current_task():
            old.cancel()
        delay = (signup.closes_at - datetime.now(tz=timezone.utc)).total_seconds()

        async def _close_later() -> None:
            await asyncio.sleep(retry_in if retry_in is not None else max(0.0, delay))
            try:
                await self.close_signup(signup.id, actor_id=None)
            except Exception:  # noqa: BLE001 — try again; answers are refused already
                logger.exception("event_signup: timed close failed for #%s", signup.id)
                self._schedule_close(signup, retry_in=_CLOSE_RETRY_SECONDS)

        self._close_tasks[signup.id] = tasks.spawn(
            f"event_signup:close:{signup.id}",
            _close_later(),
        )

    async def close_signup(
        self, signup_id: int, *, actor_id: int | None
    ) -> Signup | None:
        """Close now and paint the final result; ``None`` when already closed."""
        async with self._locks.setdefault(signup_id, asyncio.Lock()):
            signup = await event_signup_service.close(signup_id, actor_id=actor_id)
            if signup is None:
                return None
            timer = self._close_tasks.pop(signup_id, None)
            if timer is not None and timer is not asyncio.current_task():
                timer.cancel()
            try:
                await self._repaint(signup)
            except (discord.HTTPException, *_CONNECTION_ERRORS):
                logger.info("event_signup: could not edit message of #%s", signup_id)
        return signup

    async def _close_text(
        self,
        guild: discord.Guild | None,
        member: discord.abc.User,
        signup_id: int,
    ) -> str:
        signup = await event_signup_service.get(signup_id)
        # Numbers are global: never act on another server's sign-up.
        if guild is None or signup is None or signup.guild_id != guild.id:
            return f"❌ There is no sign-up #{signup_id} in this server."
        if not can_organise(member, signup):
            return "❌ Only the organiser and staff can close this sign-up."
        if await self.close_signup(signup_id, actor_id=member.id) is None:
            return f"Sign-up #{signup_id} was already closed."
        return f"Sign-up #{signup_id} is closed. The result stays in the channel."

    async def _panel(
        self,
        guild: discord.Guild,
        member: discord.Member | discord.User,
    ) -> tuple[discord.Embed, SignupPanelView]:
        signups = await event_signup_service.open_for_guild(guild.id)
        return panel_embed(signups), SignupPanelView(member, self)

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the sign-up panel)."""
        if interaction.guild is None:
            return panel_embed([]), SignupPanelView(interaction.user, self)
        return await self._panel(interaction.guild, interaction.user)

    # ------------------------------------------------------------ slash

    signup_app = app_commands.Group(
        name="signup",
        description="See who joins an event: a message with answer buttons.",
        guild_only=True,
        default_permissions=discord.Permissions(manage_channels=True),
    )

    @signup_app.command(
        name="bloons",
        description="Sign-up for a Bloons TD 6 Social Season, with the expected result.",
    )
    @app_commands.describe(
        closes="Close after, e.g. 12h, 3d or 1w (default: until you close it).",
        partly="Playing partly counts as how many percent (default 50).",
        details="Extra text on the message.",
        title="Another title.",
        channel="Where to post it (default: here).",
    )
    @app_perms_or_owner(manage_channels=True)
    async def signup_bloons_slash(
        self,
        interaction: discord.Interaction,
        closes: str = "",
        partly: app_commands.Range[int, 1, 99] = DEFAULT_PARTLY_PERCENT,
        details: app_commands.Range[str, 0, MAX_DETAILS_LEN] = "",
        title: app_commands.Range[str, 1, MAX_TITLE_LEN] = SOCIAL_SEASON_TITLE,
        channel: discord.TextChannel | None = None,
    ) -> None:
        await self._open_slash(
            interaction,
            channel,
            title=title,
            closes=closes,
            details=details,
            partly_percent=partly,
        )

    @signup_app.command(name="event", description="Sign-up for any event.")
    @app_commands.describe(
        title="What the event is.",
        answers="2 to 5 answers with | between them (default: I'm in, Maybe, Can't make it).",
        closes="Close after, e.g. 12h, 3d or 1w (default: until you close it).",
        details="Extra text on the message.",
        channel="Where to post it (default: here).",
    )
    @app_perms_or_owner(manage_channels=True)
    async def signup_event_slash(
        self,
        interaction: discord.Interaction,
        title: app_commands.Range[str, 1, MAX_TITLE_LEN],
        answers: str = "",
        closes: str = "",
        details: app_commands.Range[str, 0, MAX_DETAILS_LEN] = "",
        channel: discord.TextChannel | None = None,
    ) -> None:
        await self._open_slash(
            interaction,
            channel,
            title=title,
            answers=answers,
            closes=closes,
            details=details,
        )

    async def _open_slash(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None,
        *,
        title: str,
        closes: str,
        details: str,
        answers: str = "",
        partly_percent: int | None = None,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        try:
            text = await self.open_signup(
                interaction.guild,
                channel or interaction.channel,
                interaction.user,
                title=title,
                closes=closes,
                details=details,
                answers=answers,
                partly_percent=partly_percent,
            )
        except SignupError as exc:
            text = f"❌ {exc}"
        await safe_followup(interaction, text, ephemeral=True)

    @signup_app.command(name="close", description="Close a sign-up now.")
    @app_commands.describe(number="The number at the bottom of the sign-up.")
    @app_perms_or_owner(manage_channels=True)
    async def signup_close_slash(
        self,
        interaction: discord.Interaction,
        number: int,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        text = await self._close_text(interaction.guild, interaction.user, number)
        await safe_followup(interaction, text, ephemeral=True)

    @signup_app.command(name="list", description="The open sign-ups in this server.")
    @app_perms_or_owner(manage_channels=True)
    async def signup_list_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not await safe_defer(
            interaction, ephemeral=True
        ):
            return
        embed, view = await self._panel(interaction.guild, interaction.user)
        await safe_followup(interaction, embed=embed, view=view, ephemeral=True)

    # ------------------------------------------------------------ prefix

    @commands.guild_only()
    @commands.group(name="signup", invoke_without_command=True)
    @perms_or_owner(manage_channels=True)
    async def signup(self, ctx: commands.Context) -> None:
        """Post an event sign-up, or see the open ones: ``!signup``."""
        embed, view = await self._panel(ctx.guild, ctx.author)
        await send_panel(ctx, embed=embed, view=view)

    @signup.command(name="close")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def signup_close(self, ctx: commands.Context, number: int) -> None:
        """Close a sign-up now: ``!signup close <number>``."""
        await ctx.send(
            await self._close_text(ctx.guild, ctx.author, number),
            allowed_mentions=discord.AllowedMentions.none(),
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(EventSignupCog(bot))
