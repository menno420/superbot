"""Giveaways — the ``/giveaway`` commands and their timers, mixed into
:class:`~cogs.proof_channel_cog.ProofChannelCog`.

A giveaway is a message with an Enter button (``views/giveaways.py``). When
its time runs out the bot draws the winners from the entries and — when the
server turns it on — grants them the proof channel through the cog's
``_grant``, the same lock as ``+prize``. Rows: ``services/giveaway_service.py``.

A mixin (the ``PlatformCommandsMixin`` precedent): discord.py's ``CogMeta``
collects commands across the final cog's MRO, so the commands here belong to
``ProofChannelCog`` and the command ledger files them under ``proof_channel``.
``self.bot``, ``get_proof_channel`` and ``_grant`` come from the cog.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import resources, tasks
from core.runtime.interaction_helpers import safe_defer
from core.runtime.permission_checks import app_perms_or_owner, perms_or_owner
from services import giveaway_service
from services.giveaway_config import (
    GIVEAWAY_EMOJI,
    MAX_WINNERS,
    MIN_WINNERS,
    load_policy,
)
from services.giveaway_rules import NO_RULES, GiveawayRules
from services.giveaway_service import Giveaway, GiveawayError
from utils.discord_retry import CONNECTION_ERRORS, DISCORD_ERRORS, retry_connection
from utils.duration import format_duration, parse_duration
from utils.ui_constants import ECONOMY_COLOR
from views.giveaway_builder import GiveawayListView
from views.giveaways import (
    GiveawayEntryView,
    cancelled_embed,
    ended_embed,
    running_embed,
)

logger = logging.getLogger("bot.cogs.proof_channel.giveaways")

# Entry-count refresh on the giveaway message: at most one edit per window.
_REFRESH_DELAY_SECONDS = 10
# A giveaway whose server is unavailable at the draw is retried after this.
_GUILD_RETRY_SECONDS = 300

if TYPE_CHECKING:
    # Under type-checking the mixin is a Cog so the command decorators see a
    # valid CogT; at runtime it is a plain object (CogMeta reads the MRO).
    _MixinBase = commands.Cog
else:
    _MixinBase = object


class GiveawayCommandsMixin(_MixinBase):
    """Giveaway commands, timers and the draw (see the module docstring)."""

    # Supplied by ProofChannelCog.
    bot: commands.Bot
    _giveaway_tasks: dict[int, asyncio.Task]
    _refresh_pending: set[int]
    _giveaway_locks: dict[int, asyncio.Lock]

    if TYPE_CHECKING:  # implemented by ProofChannelCog

        async def get_proof_channel(
            self,
            guild: discord.Guild,
        ) -> discord.TextChannel | None: ...

        async def _grant(
            self,
            proof_channel: discord.TextChannel,
            winners: Sequence[discord.Member],
            *,
            actor_id: int | None,
            minutes: int = 0,
            notify: discord.abc.Messageable | None = None,
        ) -> None: ...

    def _schedule_giveaway_end(
        self,
        giveaway: Giveaway,
        *,
        retry_in: float | None = None,
    ) -> None:
        """Spawn (and register) the timer that ends ``giveaway`` on time.

        ``retry_in`` (seconds) overrides the end time — used when the server
        was unavailable at the draw, so the draw is retried, never skipped.
        """
        old = self._giveaway_tasks.pop(giveaway.id, None)
        tasks.cancel_other(old)
        if retry_in is not None:
            delay = retry_in
        else:
            delay = (giveaway.ends_at - datetime.now(tz=timezone.utc)).total_seconds()

        async def _end_later() -> None:
            try:
                await asyncio.sleep(max(0.0, delay))
                await self._end_giveaway(giveaway.id, actor_id=None)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — never let a timer crash the loop
                logger.exception("giveaway: timed end failed for #%s", giveaway.id)
                # The initial read can fail before the draw's own retry guard.
                # Never replace a newer timer or retry a completed draw.
                if self._giveaway_tasks.get(giveaway.id) is asyncio.current_task():
                    self._schedule_giveaway_end(giveaway, retry_in=_GUILD_RETRY_SECONDS)
            finally:
                if self._giveaway_tasks.get(giveaway.id) is asyncio.current_task():
                    self._giveaway_tasks.pop(giveaway.id, None)

        self._giveaway_tasks[giveaway.id] = tasks.spawn(
            f"giveaway:end:{giveaway.id}",
            _end_later(),
        )

    def _message_lock(self, giveaway_id: int) -> asyncio.Lock:
        """One lock per giveaway for its end, cancel, rerolls and count refresh.

        A count refresh never repaints a giveaway that just ended, and two
        rerolls never draw from the same past winners. Kept for the process's
        life (never popped): a dropped lock would let a waiter's rival take a
        fresh one and skip the queue.
        """
        return self._giveaway_locks.setdefault(giveaway_id, asyncio.Lock())

    def _cancel_giveaway_timer(self, giveaway_id: int) -> None:
        task = self._giveaway_tasks.pop(giveaway_id, None)
        tasks.cancel_other(task)

    async def _reconcile_giveaways(self) -> None:
        """Boot-time recovery: reschedule every running giveaway's end.

        One whose end passed while the bot was down is drawn now (the timer
        fires at once). One bad row never aborts the sweep.
        """
        try:
            running = await giveaway_service.all_running()
        except Exception:  # noqa: BLE001 — no giveaways is not fatal
            logger.exception("giveaway: failed to read running giveaways")

            async def retry() -> None:
                await asyncio.sleep(_GUILD_RETRY_SECONDS)
                await self._reconcile_giveaways()

            tasks.spawn("giveaway:retry_reconcile", retry())
            return
        for giveaway in running:
            if giveaway.id in self._giveaway_tasks:
                continue  # a live timer may already be announcing its result
            try:
                self._schedule_giveaway_end(giveaway)
            except Exception:  # noqa: BLE001 — isolate one bad row
                logger.exception("giveaway: failed to reschedule #%s", giveaway.id)

    def request_giveaway_refresh(self, giveaway_id: int) -> None:
        """Update the giveaway's entry count soon — at most once per 10 s,
        however many members click (one message edit, not one per click).
        """
        if giveaway_id in self._refresh_pending:
            return
        self._refresh_pending.add(giveaway_id)

        async def _refresh() -> None:
            try:
                try:
                    await asyncio.sleep(_REFRESH_DELAY_SECONDS)
                finally:
                    # Before the read: a click from here on gets its own update.
                    self._refresh_pending.discard(giveaway_id)
                async with self._message_lock(giveaway_id):
                    giveaway = await giveaway_service.get(giveaway_id)
                    if giveaway is None or not giveaway.running:
                        return
                    message = self._giveaway_message(giveaway)
                    if message is None:
                        return

                    async def _edit() -> None:
                        count = await giveaway_service.entry_count(giveaway_id)
                        await message.edit(embed=running_embed(giveaway, count))

                    await retry_connection(_edit)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — a stale count is harmless
                logger.warning(
                    "giveaway: refresh failed for #%s", giveaway_id, exc_info=True
                )

        tasks.spawn(f"giveaway:refresh:{giveaway_id}", _refresh())

    def _giveaway_channel(self, giveaway: Giveaway) -> discord.TextChannel | None:
        guild = self.bot.get_guild(giveaway.guild_id)
        channel = guild.get_channel(giveaway.channel_id) if guild else None
        return channel if isinstance(channel, discord.TextChannel) else None

    def _giveaway_message(self, giveaway: Giveaway) -> discord.PartialMessage | None:
        channel = self._giveaway_channel(giveaway)
        if channel is None or giveaway.message_id is None:
            return None
        return channel.get_partial_message(giveaway.message_id)

    async def _start_giveaway(
        self,
        guild: discord.Guild,
        channel: discord.TextChannel,
        host: discord.abc.User,
        *,
        prize: str,
        duration_text: str,
        winners: int,
        required_role: discord.Role | None,
        rules: GiveawayRules = NO_RULES,
    ) -> str:
        """Post a giveaway; return the confirmation (raises GiveawayError)."""
        policy = await load_policy(guild.id)
        if not policy.enabled:
            raise GiveawayError(
                "Giveaways are off in this server. An admin can turn them on: "
                "`!help change giveaways`, then **Giveaways enabled**.",
            )
        seconds = parse_duration(duration_text)
        if seconds is None:
            raise GiveawayError(
                "I couldn't read that duration. Use e.g. `30m`, `2h`, `1d12h`.",
            )
        me = guild.me
        perms = channel.permissions_for(me) if me is not None else None
        if perms is None or not (
            perms.view_channel and perms.send_messages and perms.embed_links
        ):
            raise GiveawayError(
                f"I need View Channel, Send Messages and Embed Links in {channel.mention}.",
            )
        if required_role is not None and required_role.is_default():
            required_role = None  # @everyone = no restriction
        giveaway = await giveaway_service.create(
            guild_id=guild.id,
            channel_id=channel.id,
            host_id=host.id,
            prize=prize,
            winners=winners,
            duration_seconds=seconds,
            required_role_id=required_role.id if required_role else None,
            rules=rules,
        )
        try:
            message = await channel.send(
                embed=running_embed(giveaway, 0),
                view=GiveawayEntryView(giveaway),
                allowed_mentions=discord.AllowedMentions.none(),
            )
        except CONNECTION_ERRORS as exc:
            await giveaway_service.discard(giveaway.id)
            raise GiveawayError("Discord didn't answer. Please try again.") from exc
        except discord.HTTPException as exc:
            await giveaway_service.discard(giveaway.id)
            raise GiveawayError(f"I couldn't post in {channel.mention}.") from exc
        await giveaway_service.attach_message(giveaway.id, message.id)
        giveaway = await giveaway_service.get(giveaway.id) or giveaway
        self._schedule_giveaway_end(giveaway)
        return (
            f"{GIVEAWAY_EMOJI} Giveaway #{giveaway.id} started in {channel.mention} — "
            f"{format_duration(seconds)}, {winners} winner(s). {message.jump_url}"
        )

    async def _end_giveaway(
        self,
        giveaway_id: int,
        *,
        actor_id: int | None,
    ) -> Giveaway | None:
        """End a running giveaway now: draw, announce, grant the proof channel.

        Returns ``None`` when it was not running (already ended or cancelled —
        the end timer and ``/giveaway end`` can race; only one draws).
        """
        current = await giveaway_service.get(giveaway_id)
        if current is None or not current.running:
            return None
        guild = self.bot.get_guild(current.guild_id)
        if guild is None or guild.unavailable:
            # Server gone from the cache, or in an outage (discord.py keeps
            # it cached with ``unavailable`` set, and the member cache can't
            # be trusted): don't end it without a fair draw. The timer tries
            # again; a left server's rows go at teardown.
            if actor_id is None:
                self._schedule_giveaway_end(current, retry_in=_GUILD_RETRY_SECONDS)
            return None
        async with self._message_lock(giveaway_id):
            try:
                result = await giveaway_service.end_and_draw(
                    giveaway_id,
                    member_of=lambda uid: resources.resolve_member(guild, uid),
                    actor_id=actor_id,
                )
            except Exception:
                # Re-read status on retry, including after an ambiguous commit.
                # Staff attempts leave the original deadline in place.
                if actor_id is None:
                    self._schedule_giveaway_end(
                        current,
                        retry_in=_GUILD_RETRY_SECONDS,
                    )
                raise
            if result is None:
                return None
            self._cancel_giveaway_timer(giveaway_id)
            giveaway, winner_ids, entries = result
            await self._announce_winners(guild, giveaway, winner_ids, entries)
        return giveaway

    async def _reroll_giveaway(
        self,
        giveaway_id: int,
        count: int,
        *,
        actor_id: int,
    ) -> list[int]:
        """Draw ``count`` new winners for an ended giveaway (raises GiveawayError).

        Under the giveaway's lock, reading it afresh inside: two rerolls (or a
        reroll and the end) never draw from the same set of past winners.
        """
        async with self._message_lock(giveaway_id):
            return await self._reroll_locked(giveaway_id, count, actor_id=actor_id)

    async def _reroll_locked(
        self,
        giveaway_id: int,
        count: int,
        *,
        actor_id: int,
    ) -> list[int]:
        giveaway = await giveaway_service.get(giveaway_id)
        if giveaway is None:
            raise GiveawayError(f"There is no giveaway #{giveaway_id}.")
        if giveaway.running:
            raise GiveawayError("That giveaway is still running — end it first.")
        if giveaway.status != giveaway_service.STATUS_ENDED:
            raise GiveawayError("That giveaway was cancelled, so it has no winners.")
        guild = self.bot.get_guild(giveaway.guild_id)
        if guild is None or guild.unavailable:
            raise GiveawayError("The server is unavailable. Try the reroll later.")
        entrants = await giveaway_service.entry_ids(giveaway.id)
        weights = await giveaway_service.weigh(
            giveaway,
            entrants,
            lambda uid: resources.resolve_member(guild, uid),
        )
        winner_ids = giveaway_service.draw(
            weights,
            count,
            exclude=giveaway.winner_ids,
        )
        if not winner_ids:
            raise GiveawayError(
                "Nobody is left to draw — every eligible entrant has won."
            )
        await giveaway_service.record_winners(
            giveaway,
            winner_ids,
            actor_id=actor_id,
            reroll=True,
        )
        await self._announce_winners(
            guild,
            giveaway,
            winner_ids,
            len(entrants),
            rerolled=True,
        )
        return winner_ids

    async def _announce_winners(
        self,
        guild: discord.Guild,
        giveaway: Giveaway,
        winner_ids: list[int],
        entries: int,
        *,
        rerolled: bool = False,
    ) -> None:
        """Edit the giveaway message, post the result, grant the proof channel.

        Each step is best-effort and independent: a deleted message still
        gets the announcement, a missing permission on the proof channel
        still announces the winners. A dropped connection is tried again: the
        winners are already drawn, so nothing else would announce them.
        """
        message = self._giveaway_message(giveaway)
        if message is not None:
            try:
                embed = ended_embed(giveaway, entries, winner_ids, rerolled=rerolled)
                await retry_connection(lambda: message.edit(embed=embed, view=None))
            except DISCORD_ERRORS:
                logger.info("giveaway: could not edit message of #%s", giveaway.id)

        proof_line = ""
        winners = [
            m
            for uid in winner_ids
            if (m := resources.resolve_member(guild, uid)) is not None
        ]
        if winners:
            proof_line = await self._grant_giveaway_winners(guild, giveaway, winners)

        channel = self._giveaway_channel(giveaway)
        if channel is None:
            return
        if winner_ids:
            mentions = ", ".join(f"<@{w}>" for w in winner_ids)
            lead = "New winner" if rerolled else "Congratulations"
            text = f"{GIVEAWAY_EMOJI} {lead} {mentions}! You won **{giveaway.prize}**."
        else:
            text = (
                f"{GIVEAWAY_EMOJI} The giveaway for **{giveaway.prize}** ended "
                "with no valid entries, so nobody won."
            )
        if proof_line:
            text += f"\n{proof_line}"
        # The same nonce on every try: Discord never posts it twice.
        nonce = secrets.randbits(64)
        try:
            await retry_connection(
                lambda: channel.send(
                    text,
                    reference=message.to_reference(fail_if_not_exists=False)
                    if message is not None
                    else None,
                    allowed_mentions=discord.AllowedMentions(
                        everyone=False,
                        roles=False,
                        users=[discord.Object(id=w) for w in winner_ids],
                        replied_user=False,
                    ),
                    nonce=nonce,
                ),
            )
        except DISCORD_ERRORS:
            logger.info("giveaway: could not announce #%s", giveaway.id)

    async def _grant_giveaway_winners(
        self,
        guild: discord.Guild,
        giveaway: Giveaway,
        winners: list[discord.Member],
    ) -> str:
        """Give the winners the proof channel when the server turned it on.

        Returns the line to add to the announcement ("" when nothing was
        granted).
        """
        try:
            policy = await load_policy(guild.id)
            if not policy.grant_proof:
                return ""
            proof = await self.get_proof_channel(guild)
            if proof is None:
                return ""
            # Safe to repeat: the channel's own permissions are saved only once.
            await retry_connection(
                lambda: self._grant(
                    proof, winners, actor_id=None, minutes=policy.proof_minutes
                ),
            )
        except DISCORD_ERRORS:
            logger.warning(
                "giveaway: could not open the proof channel for #%s",
                giveaway.id,
                exc_info=True,
            )
            return ""
        except Exception:  # noqa: BLE001 — never lose the announcement over it
            logger.exception("giveaway: proof grant failed for #%s", giveaway.id)
            return ""
        until = (
            f" for {format_duration(policy.proof_minutes * 60)}"
            if policy.proof_minutes
            else ""
        )
        return f"Head to {proof.mention} to claim your prize (open to you{until})."

    async def _cancel_giveaway(self, giveaway_id: int, *, actor_id: int) -> Giveaway:
        async with self._message_lock(giveaway_id):
            giveaway = await giveaway_service.finish(
                giveaway_id,
                cancelled=True,
                actor_id=actor_id,
            )
            if giveaway is None:
                raise GiveawayError("That giveaway isn't running.")
            self._cancel_giveaway_timer(giveaway_id)
            message = self._giveaway_message(giveaway)
            if message is not None:
                embed = cancelled_embed(giveaway)
                try:
                    await retry_connection(lambda: message.edit(embed=embed, view=None))
                except DISCORD_ERRORS:
                    logger.info("giveaway: could not edit message of #%s", giveaway.id)
        return giveaway

    async def _guild_giveaway(self, guild: discord.Guild, giveaway_id: int) -> Giveaway:
        """A giveaway of *this* server (ids are global; never act across servers)."""
        giveaway = await giveaway_service.get(giveaway_id)
        if giveaway is None or giveaway.guild_id != guild.id:
            raise GiveawayError(f"There is no giveaway #{giveaway_id} in this server.")
        return giveaway

    async def _giveaway_list(
        self,
        guild: discord.Guild,
        member: discord.Member | discord.User,
    ) -> tuple[discord.Embed, GiveawayListView]:
        running = await giveaway_service.running_for_guild(guild.id)
        embed = discord.Embed(
            title=f"{GIVEAWAY_EMOJI} Running giveaways", color=ECONOMY_COLOR
        )
        if not running:
            embed.description = (
                "No giveaways are running. Press the button below, or type "
                "`/giveaway start`."
            )
        else:
            rows = []
            for g in running[:15]:
                count = await giveaway_service.entry_count(g.id)
                link = (
                    f"https://discord.com/channels/{g.guild_id}/{g.channel_id}/{g.message_id}"
                    if g.message_id
                    else ""
                )
                rows.append(
                    f"**#{g.id}** [{g.prize[:60]}]({link}) — ends "
                    f"<t:{int(g.ends_at.timestamp())}:R> · entries: {count:,}"
                    if link
                    else f"**#{g.id}** {g.prize[:60]} — entries: {count:,}",
                )
            embed.description = "\n".join(rows)
        policy = await load_policy(guild.id)
        if not policy.enabled:
            embed.set_footer(text="Giveaways are off in this server.")
        return embed, GiveawayListView(member, self, enabled=policy.enabled)

    # ------------------------------------------------------------ slash

    giveaway_app = app_commands.Group(
        name="giveaway",
        description="Run giveaways — winners get the prize channel.",
        guild_only=True,
        default_permissions=discord.Permissions(manage_channels=True),
    )

    @giveaway_app.command(name="start", description="Start a giveaway.")
    @app_commands.describe(
        prize="What the winners get.",
        duration="How long it runs, e.g. 30m, 2h, 1d.",
        winners="How many winners (default 1).",
        channel="Where to post it (default: here).",
        required_role="Only members with this role can enter.",
    )
    @app_perms_or_owner(manage_channels=True)
    async def giveaway_start_slash(
        self,
        interaction: discord.Interaction,
        prize: app_commands.Range[str, 1, 200],
        duration: str,
        winners: app_commands.Range[int, MIN_WINNERS, MAX_WINNERS] = 1,
        channel: discord.TextChannel | None = None,
        required_role: discord.Role | None = None,
    ) -> None:
        guild = interaction.guild
        target = channel or interaction.channel
        if guild is None or not isinstance(target, discord.TextChannel):
            await interaction.response.send_message(
                "Pick a text channel for the giveaway.",
                ephemeral=True,
            )
            return
        if not await safe_defer(interaction, ephemeral=True):
            return
        try:
            text = await self._start_giveaway(
                guild,
                target,
                interaction.user,
                prize=prize,
                duration_text=duration,
                winners=winners,
                required_role=required_role,
            )
        except GiveawayError as exc:
            text = f"❌ {exc}"
        await interaction.followup.send(text, ephemeral=True)

    @giveaway_app.command(name="end", description="End a giveaway now and draw.")
    @app_commands.describe(giveaway_id="The giveaway's number (see /giveaway list).")
    @app_perms_or_owner(manage_channels=True)
    async def giveaway_end_slash(
        self,
        interaction: discord.Interaction,
        giveaway_id: int,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        await interaction.followup.send(
            await self._end_text(interaction.guild, giveaway_id, interaction.user.id),
            ephemeral=True,
        )

    @giveaway_app.command(
        name="reroll", description="Draw new winners for an ended giveaway."
    )
    @app_commands.describe(
        giveaway_id="The giveaway's number.",
        winners="How many new winners (default 1).",
    )
    @app_perms_or_owner(manage_channels=True)
    async def giveaway_reroll_slash(
        self,
        interaction: discord.Interaction,
        giveaway_id: int,
        winners: app_commands.Range[int, MIN_WINNERS, MAX_WINNERS] = 1,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        await interaction.followup.send(
            await self._reroll_text(
                interaction.guild,
                giveaway_id,
                winners,
                interaction.user.id,
            ),
            ephemeral=True,
        )

    @giveaway_app.command(name="cancel", description="Cancel a giveaway — nobody wins.")
    @app_commands.describe(giveaway_id="The giveaway's number.")
    @app_perms_or_owner(manage_channels=True)
    async def giveaway_cancel_slash(
        self,
        interaction: discord.Interaction,
        giveaway_id: int,
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        await interaction.followup.send(
            await self._cancel_text(
                interaction.guild, giveaway_id, interaction.user.id
            ),
            ephemeral=True,
        )

    @giveaway_app.command(name="list", description="Show the running giveaways.")
    @app_perms_or_owner(manage_channels=True)
    async def giveaway_list_slash(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        embed, view = await self._giveaway_list(interaction.guild, interaction.user)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    async def _end_text(
        self,
        guild: discord.Guild | None,
        giveaway_id: int,
        actor_id: int,
    ) -> str:
        if guild is None:
            return "❌ Only in a server."
        try:
            await self._guild_giveaway(guild, giveaway_id)
        except GiveawayError as exc:
            return f"❌ {exc}"
        ended = await self._end_giveaway(giveaway_id, actor_id=actor_id)
        if ended is None:
            return (
                "❌ No draw made. The giveaway is closed or the server is unavailable."
            )
        # The result is durable even if Discord rejected the announcement.
        winners = ", ".join(str(uid) for uid in ended.winner_ids) or "none"
        return f"{GIVEAWAY_EMOJI} Giveaway #{giveaway_id} ended. Recorded winner IDs: {winners}."

    async def _reroll_text(
        self,
        guild: discord.Guild | None,
        giveaway_id: int,
        count: int,
        actor_id: int,
    ) -> str:
        if guild is None:
            return "❌ Only in a server."
        try:
            await self._guild_giveaway(guild, giveaway_id)
            winner_ids = await self._reroll_giveaway(
                giveaway_id, count, actor_id=actor_id
            )
        except GiveawayError as exc:
            return f"❌ {exc}"
        return f"{GIVEAWAY_EMOJI} Rerolled giveaway #{giveaway_id}: {len(winner_ids)} new winner(s)."

    async def _cancel_text(
        self,
        guild: discord.Guild | None,
        giveaway_id: int,
        actor_id: int,
    ) -> str:
        if guild is None:
            return "❌ Only in a server."
        try:
            await self._guild_giveaway(guild, giveaway_id)
            await self._cancel_giveaway(giveaway_id, actor_id=actor_id)
        except GiveawayError as exc:
            return f"❌ {exc}"
        return f"Giveaway #{giveaway_id} cancelled."

    # ------------------------------------------------------------ prefix

    @commands.guild_only()
    @commands.group(name="giveaway", invoke_without_command=True)
    @perms_or_owner(manage_channels=True)
    async def giveaway(self, ctx: commands.Context) -> None:
        """Running giveaways, and how to start one: ``!giveaway``."""
        embed, view = await self._giveaway_list(ctx.guild, ctx.author)
        embed.add_field(
            name="Commands",
            value=(
                "`!giveaway start <duration> [winners] <prize>` — e.g. "
                "`!giveaway start 2h 3 Discord Nitro`\n"
                "`!giveaway end <id>` · `!giveaway reroll <id> [winners]` · "
                "`!giveaway cancel <id>`"
            ),
            inline=False,
        )
        view.message = await ctx.send(
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @giveaway.command(name="start")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def giveaway_start(
        self,
        ctx: commands.Context,
        duration: str,
        winners: Optional[int] = 1,  # noqa: UP045 — discord.py reads Optional as "may skip"
        *,
        prize: str,
    ) -> None:
        """Start a giveaway here: ``!giveaway start <duration> [winners] <prize>``."""
        if not isinstance(ctx.channel, discord.TextChannel):
            await ctx.send("Run this in a text channel.")
            return
        try:
            text = await self._start_giveaway(
                ctx.guild,
                ctx.channel,
                ctx.author,
                prize=prize,
                duration_text=duration,
                winners=winners or 1,
                required_role=None,
            )
        except GiveawayError as exc:
            text = f"❌ {exc}"
        await ctx.send(text, allowed_mentions=discord.AllowedMentions.none())

    @giveaway.command(name="end")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def giveaway_end(self, ctx: commands.Context, giveaway_id: int) -> None:
        """End a giveaway now and draw: ``!giveaway end <id>``."""
        await ctx.send(
            await self._end_text(ctx.guild, giveaway_id, ctx.author.id),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @giveaway.command(name="reroll")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def giveaway_reroll(
        self,
        ctx: commands.Context,
        giveaway_id: int,
        winners: int = 1,
    ) -> None:
        """Draw new winners: ``!giveaway reroll <id> [winners]``."""
        winners = max(MIN_WINNERS, min(MAX_WINNERS, winners))
        await ctx.send(
            await self._reroll_text(ctx.guild, giveaway_id, winners, ctx.author.id),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @giveaway.command(name="cancel")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def giveaway_cancel(self, ctx: commands.Context, giveaway_id: int) -> None:
        """Cancel a giveaway — nobody wins: ``!giveaway cancel <id>``."""
        await ctx.send(
            await self._cancel_text(ctx.guild, giveaway_id, ctx.author.id),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @giveaway.command(name="list")  # type: ignore[arg-type]
    @perms_or_owner(manage_channels=True)
    async def giveaway_list(self, ctx: commands.Context) -> None:
        """The running giveaways: ``!giveaway list``."""
        embed, view = await self._giveaway_list(ctx.guild, ctx.author)
        view.message = await ctx.send(
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
        )
