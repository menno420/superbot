from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

import discord
from discord.ext import commands

from cogs.proof_channel.giveaways import GiveawayCommandsMixin
from core.runtime import resources, tasks
from core.runtime.interaction_helpers import help_ctx_shim
from core.runtime.permission_checks import perms_or_owner
from services import proof_session
from services.giveaway_config import MAX_PROOF_MINUTES
from services.proof_session import ProofSessionError
from utils.ui_constants import SUCCESS_COLOR
from views.giveaways import GiveawayEntryView
from views.private_panel import launch_private
from views.proof_channel import PrizeManagerView, format_overwrites

logger = logging.getLogger("bot.cogs.proof_channel")

# Waits before each new try when ending a timed session fails.
_UNLOCK_RETRY_SECONDS = (60, 300, 900)


class ProofChannelCog(GiveawayCommandsMixin, commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot
        # track timed prize tasks so they can be cancelled if needed
        self._timed_tasks: dict[int, asyncio.Task] = {}
        # guard so the boot reconcile sweep runs at most once per process
        # (on_ready can fire repeatedly on gateway reconnects).
        self._reconciled = False
        # giveaway id -> its end timer; ids with an embed refresh pending.
        self._giveaway_tasks: dict[int, asyncio.Task] = {}
        self._refresh_pending: set[int] = set()
        self._giveaway_locks: dict[int, asyncio.Lock] = {}
        # guild id -> serialises grants and ends, so one never saves or
        # restores permissions the other is still changing.
        self._session_locks: dict[int, asyncio.Lock] = {}

    async def cog_load(self) -> None:
        from cogs.proof_channel.schemas import register_schemas

        register_schemas()  # Settings Phase 2 — declares the channel binding.
        # The Enter button under every giveaway survives restarts.
        self.bot.add_view(GiveawayEntryView())
        # Hot cog-reload while the bot is already connected: on_ready will not
        # fire again, so recover persisted timed locks here. On a cold boot
        # is_ready() is False and the on_ready listener handles it.
        if self.bot.is_ready():
            await self._reconcile_locks()
            await self._reconcile_giveaways()

    def cog_unload(self):
        """Cancel auto-unlock tasks so a reload doesn't leave winners locked out."""
        tasks.cancel_by_prefix("proof:")
        tasks.cancel_by_prefix("giveaway:")
        self._timed_tasks.clear()
        self._giveaway_tasks.clear()
        self._refresh_pending.clear()
        self._giveaway_locks.clear()

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # Recover timed prize locks whose in-memory unlock timer was lost to a
        # restart (Stage-2 walk bug #8). Guarded to run once per process.
        if self._reconciled:
            return
        self._reconciled = True
        await self._reconcile_locks()
        await self._reconcile_giveaways()

    async def _persist_timed_lock(
        self,
        guild_id: int,
        channel_id: int,
        winner_id: int,
        duration_minutes: int,
    ) -> None:
        """Record a timed lock's unlock deadline for restart recovery (bug #8).

        Best-effort: a persistence failure must never block granting the prize,
        it only forfeits restart recovery for this one lock (the in-memory timer
        still runs), so it is logged and swallowed.
        """
        unlock_at = datetime.now(tz=timezone.utc) + timedelta(minutes=duration_minutes)
        try:
            from utils.db import proof_channel_locks

            await proof_channel_locks.upsert_lock(
                guild_id=guild_id,
                channel_id=channel_id,
                winner_id=winner_id,
                unlock_at=unlock_at,
            )
        except Exception:  # noqa: BLE001 — persistence is best-effort
            logger.exception(
                "proof: failed to persist timed lock for guild=%s channel=%s",
                guild_id,
                channel_id,
            )

    def _schedule_unlock(
        self,
        channel: discord.TextChannel,
        guild_id: int,
        delay_seconds: float,
        *,
        notify: discord.abc.Messageable | None = None,
        retries: Sequence[int] = _UNLOCK_RETRY_SECONDS,
    ) -> asyncio.Task:
        """Spawn (and register) the timer that auto-unlocks *channel* after
        *delay_seconds*. Shared by the timed prize commands and the boot
        reconcile sweep so the auto-unlock body lives in one place.

        A failed unlock (a Discord or database hiccup) is tried again after
        each of *retries*, so it doesn't leave the winner in the channel. After
        the last one the row stays for ``-prize`` or the next boot.
        """

        async def _auto_unlock() -> None:
            try:
                await asyncio.sleep(delay_seconds)
                # Timer-driven unlock — system actor (no human at the callback).
                ended = await self._unlock(
                    channel,
                    actor_id=None,
                    actor_type="system",
                )
                if ended and notify is not None:
                    try:
                        await notify.send(
                            f"Time is up! {channel.mention} is back to its "
                            "normal permissions.",
                            delete_after=10,
                        )
                    except Exception:  # noqa: BLE001 — notify is best-effort
                        pass
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — never let a timer crash the loop
                logger.exception(
                    "proof: timed auto-unlock failed for guild %s (%d retries left)",
                    guild_id,
                    len(retries),
                )
                if (
                    retries
                    and self._timed_tasks.get(guild_id) is asyncio.current_task()
                ):
                    self._schedule_unlock(
                        channel,
                        guild_id,
                        retries[0],
                        notify=notify,
                        retries=retries[1:],
                    )
            finally:
                # Only forget the entry if it is still this timer: a cancelled
                # timer's cleanup runs after its replacement was registered.
                if self._timed_tasks.get(guild_id) is asyncio.current_task():
                    self._timed_tasks.pop(guild_id, None)

        task = tasks.spawn(f"proof:unlock:{guild_id}", _auto_unlock())
        self._timed_tasks[guild_id] = task
        return task

    async def _reconcile_locks(self) -> None:
        """Boot-time recovery for persisted timed prize locks.

        For each persisted lock: if the channel/guild is gone, drop the stale
        row; if the deadline already passed, unlock now (which also clears the
        row); otherwise reschedule the in-memory timer for the remaining time.
        One bad row must never abort the whole sweep.
        """
        from utils.db import proof_channel_locks

        try:
            rows = await proof_channel_locks.all_locks()
        except Exception:  # noqa: BLE001 — no persisted locks is not fatal
            logger.exception("proof: failed to read persisted locks for reconcile")
            return
        now = datetime.now(tz=timezone.utc)
        for row in rows:
            guild_id = row["guild_id"]
            channel_id = row["channel_id"]
            try:
                guild = self.bot.get_guild(guild_id)
                if guild is not None and guild.unavailable:
                    # A Discord outage, not a deleted channel: keep the row, or
                    # the winner would keep the channel for good.
                    logger.warning(
                        "proof: guild %s unavailable at boot; its prize session "
                        "ends at the next restart or with -prize",
                        guild_id,
                    )
                    continue
                channel = guild.get_channel(channel_id) if guild else None
                if not isinstance(channel, discord.TextChannel):
                    # Guild/channel gone — the row is stale bookkeeping.
                    await proof_channel_locks.delete_lock(guild_id, channel_id)
                    if guild is not None:
                        await proof_session.forget(guild_id, channel_id)
                    continue
                if row["unlock_at"] <= now:
                    # Deadline already passed while we were down — unlock now
                    # (``_unlock`` clears the persisted row).
                    await self._unlock(channel, actor_id=None, actor_type="system")
                else:
                    remaining = (row["unlock_at"] - now).total_seconds()
                    self._schedule_unlock(channel, guild_id, remaining)
            except Exception:  # noqa: BLE001 — isolate one bad row from the sweep
                logger.exception(
                    "proof: failed to reconcile lock for guild=%s channel=%s",
                    guild_id,
                    channel_id,
                )

    async def get_proof_channel(
        self,
        guild: discord.Guild,
    ) -> discord.TextChannel | None:
        """The guild's proof channel — binding-first (Settings Phase 2).

        A bound ``proof_channel.proof_channel`` wins; the legacy lookup of
        a channel literally named ``proof`` is the fallback lane, so
        existing guilds keep working unbound. A binding read failure
        degrades to the name lookup (one bad row must not kill prize
        commands).
        """
        from core.runtime.bindings import get_binding

        bound_id: int | None = None
        try:
            value = await get_binding(guild.id, "proof_channel", "proof_channel")
            bound_id = value.target_id  # None when the slot was never bound
        except Exception:  # noqa: BLE001 — degrade to the name-based lane
            logger.warning(
                "proof channel: binding read failed for guild %s; "
                "falling back to the name-based lookup",
                guild.id,
                exc_info=True,
            )
        if bound_id is not None:
            channel = guild.get_channel(bound_id)
            if isinstance(channel, discord.TextChannel):
                return channel
            logger.warning(
                "proof channel: bound channel %s missing/non-text in guild %s; "
                "falling back to the name-based lookup",
                bound_id,
                guild.id,
            )
        return resources.resolve_channel(guild, name="proof")  # type: ignore[return-value]

    async def _lock_for_winner(
        self,
        proof_channel: discord.TextChannel,
        winner: discord.Member,
        *,
        actor_id: int | None,
    ) -> None:
        await self._lock_for_winners(proof_channel, [winner], actor_id=actor_id)

    async def _lock_for_winners(
        self,
        proof_channel: discord.TextChannel,
        winners: Sequence[discord.Member],
        *,
        actor_id: int | None,
    ) -> None:
        """Make the proof channel visible to ``winners`` (and the bot) only."""
        overwrites: dict = {
            proof_channel.guild.default_role: discord.PermissionOverwrite(
                view_channel=False,
            ),
        }
        for winner in winners:
            overwrites[winner] = discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
            )
        overwrites[proof_channel.guild.me] = discord.PermissionOverwrite(
            view_channel=True
        )
        await proof_channel.edit(overwrites=overwrites)  # type: ignore[type-var]
        logger.info(
            "Proof channel locked for winner(s): %s",
            ", ".join(w.display_name for w in winners),
        )
        if len(winners) == 1:
            new_value = f"winner:{winners[0].id}"
        else:
            new_value = "winners:" + ",".join(str(w.id) for w in winners)
        await _emit_prize_audit(
            proof_channel,
            mutation_type="prize_access_grant",
            new_value=new_value,
            actor_id=actor_id,
        )

    async def _grant(
        self,
        proof_channel: discord.TextChannel,
        winners: Sequence[discord.Member],
        *,
        actor_id: int | None,
        minutes: int = 0,
        notify: discord.abc.Messageable | None = None,
    ) -> None:
        """The one way a prize session starts (+prize, timedprize, the panel,
        a giveaway draw).

        Saves the channel's permissions first (``services/proof_session.py``) —
        ending the session puts exactly those back — then cancels the timer of
        any earlier timed session, which would otherwise end the new winner's
        session early. ``minutes > 0`` times the session; ``0`` leaves it until
        ``-prize`` (and clears an earlier session's persisted deadline, so the
        boot sweep does not end it either).

        Raises :class:`ProofSessionError` or ``discord.HTTPException`` when
        access could not be granted; the channel is then unchanged.
        """
        guild_id = proof_channel.guild.id
        async with self._session_lock(guild_id):
            await self._end_sessions_elsewhere(proof_channel, actor_id=actor_id)
            saved_now = await proof_session.begin(proof_channel)
            try:
                await self._lock_for_winners(proof_channel, winners, actor_id=actor_id)
            except discord.HTTPException as exc:
                # A 4xx means Discord changed nothing, so no session started.
                # Anything else may have gone through: keep the saved copy.
                if saved_now and exc.status < 500:
                    await proof_session.discard(guild_id, proof_channel.id)
                raise
            if old_task := self._timed_tasks.pop(guild_id, None):
                old_task.cancel()
            if minutes > 0:
                await self._persist_timed_lock(
                    guild_id,
                    proof_channel.id,
                    winners[0].id,
                    minutes,
                )
                self._schedule_unlock(
                    proof_channel,
                    guild_id,
                    minutes * 60,
                    notify=notify,
                )
            else:
                await _clear_persisted_lock(proof_channel)

    async def _grant_or_explain(
        self,
        proof_channel: discord.TextChannel,
        winner: discord.Member,
        **kwargs: Any,
    ) -> str | None:
        """:meth:`_grant` for a staff command: ``None``, or why it didn't work."""
        try:
            await self._grant(proof_channel, [winner], **kwargs)
        except ProofSessionError as exc:
            return f"❌ {exc}"
        except discord.Forbidden:
            return _forbidden_text(proof_channel)
        return None

    def _session_lock(self, guild_id: int) -> asyncio.Lock:
        return self._session_locks.setdefault(guild_id, asyncio.Lock())

    async def _end_sessions_elsewhere(
        self,
        proof_channel: discord.TextChannel,
        *,
        actor_id: int | None,
    ) -> list[discord.TextChannel]:
        """Close sessions left open on another channel (the setting moved).

        Returns the channels closed. One that can't be closed is logged and
        keeps its saved permissions, so the next ``-prize`` tries it again.
        """
        guild = proof_channel.guild
        closed: list[discord.TextChannel] = []
        for channel_id in await proof_session.open_elsewhere(proof_channel):
            other = guild.get_channel(channel_id)
            if not isinstance(other, discord.TextChannel):
                await proof_session.forget(guild.id, channel_id)
                continue
            try:
                if await self._unlock_held(other, actor_id=actor_id):
                    closed.append(other)
            except (ProofSessionError, discord.HTTPException):
                logger.warning(
                    "proof: could not close the earlier session on channel %s",
                    channel_id,
                    exc_info=True,
                )
        return closed

    async def _end_session(
        self,
        proof_channel: discord.TextChannel,
        *,
        actor_id: int,
    ) -> str:
        """Staff end the session (``-prize``, the panel); returns what to say."""
        guild_id = proof_channel.guild.id
        try:
            async with self._session_lock(guild_id):
                ended = await self._end_sessions_elsewhere(
                    proof_channel,
                    actor_id=actor_id,
                )
                outcome = await self._unlock_held(proof_channel, actor_id=actor_id)
                if outcome is not None:
                    ended.append(proof_channel)
                if task := self._timed_tasks.pop(guild_id, None):
                    task.cancel()
        except ProofSessionError as exc:
            return f"❌ {exc}"
        except discord.Forbidden:
            return _forbidden_text(proof_channel)
        if not ended:
            return (
                f"No prize session is open in {proof_channel.mention}, so its "
                "permissions were left as they are."
            )
        if outcome == proof_session.READ_ONLY:
            return (
                f"✅ The prize session is over. It started before I saved "
                f"permissions, so {proof_channel.mention} is now read-only for "
                "**everyone**. Check that this is what you want."
            )
        mentions = " and ".join(channel.mention for channel in ended)
        return (
            f"✅ The prize session is over. {mentions} now has the same "
            "permissions as before it."
        )

    async def _unlock(
        self,
        proof_channel: discord.TextChannel,
        *,
        actor_id: int | None,
        actor_type: str = "admin",
    ) -> bool:
        """End the channel's prize session; ``False`` when none was open."""
        async with self._session_lock(proof_channel.guild.id):
            outcome = await self._unlock_held(
                proof_channel,
                actor_id=actor_id,
                actor_type=actor_type,
            )
        return outcome is not None

    async def _unlock_held(
        self,
        proof_channel: discord.TextChannel,
        *,
        actor_id: int | None,
        actor_type: str = "admin",
    ) -> str | None:
        """:meth:`_unlock` for a caller that holds the guild's session lock.

        Returns what :func:`proof_session.end` did, ``None`` for no session.
        Puts back exactly the permissions saved at the grant. Raises when they
        can't be read or Discord refuses them; the saved copy is kept then, so
        ending the session can be tried again.
        """
        outcome = await proof_session.end(proof_channel)
        if outcome is None:
            return None
        logger.info("Proof channel prize session ended (%s).", outcome)
        await _emit_prize_audit(
            proof_channel,
            mutation_type="prize_access_revoke",
            new_value=outcome,
            actor_id=actor_id,
            actor_type=actor_type,
        )
        # Clear any persisted deadline now that the channel is right again — the
        # single chokepoint that covers -prize, the panel end button, the
        # auto-unlocks, and the reconcile sweep. Best-effort: a DB blip must
        # never undo the permission change (mirrors the best-effort audit).
        await _clear_persisted_lock(proof_channel)
        return outcome

    @commands.command(name="+prize")
    @perms_or_owner(manage_channels=True)
    async def start_prize_claim(self, ctx, winner: discord.Member):
        """Grant a winner exclusive access to #proof.  Usage: +prize @winner"""
        ch = await self.get_proof_channel(ctx.guild)
        if not ch:
            await ctx.send(
                "Channel '#proof' not found. Please create one first.",
                delete_after=10,
            )
            return
        if error := await self._grant_or_explain(ch, winner, actor_id=ctx.author.id):
            await ctx.send(error, delete_after=20)
            return
        await ctx.send(
            f"{winner.mention} has been granted access to {ch.mention}!",
            delete_after=10,
        )

    @commands.command(name="-prize")
    @perms_or_owner(manage_channels=True)
    async def end_prize_claim(self, ctx):
        """End the prize session and put #proof's permissions back.  Usage: -prize"""
        ch = await self.get_proof_channel(ctx.guild)
        if not ch:
            await ctx.send("Channel '#proof' not found.", delete_after=10)
            return
        text = await self._end_session(ch, actor_id=ctx.author.id)
        await ctx.send(text, delete_after=20)

    @commands.command(name="prizestatus")
    @perms_or_owner(manage_channels=True)
    async def prize_status(self, ctx):
        """Show current #proof channel permissions."""

        async def build(interaction: discord.Interaction) -> tuple[discord.Embed, None]:
            ch = await self.get_proof_channel(interaction.guild)
            if not ch:
                return discord.Embed(description="Proof channel not found."), None
            return discord.Embed(
                title=f"Proof Channel Status — #{ch.name}",
                description=format_overwrites(ch.overwrites),
                color=SUCCESS_COLOR,
            ), None

        await launch_private(ctx, build, permission="manage_channels")

    @commands.cooldown(rate=2, per=10, type=commands.BucketType.user)
    @commands.command(name="prizemenu")
    @perms_or_owner(manage_channels=True)
    async def prize_menu(self, ctx):
        """Open the interactive prize channel management panel."""
        await launch_private(
            ctx, self.build_help_menu_view, permission="manage_channels"
        )

    async def build_help_menu_view(
        self,
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        """Help-menu direct-navigation hook (returns the prize channel panel)."""
        view = PrizeManagerView(help_ctx_shim(interaction), self)
        return await view.build_embed(), view

    @commands.command(name="timedprize")
    @perms_or_owner(manage_channels=True)
    async def start_timed_prize_claim(self, ctx, winner: discord.Member, duration: int):
        """Grant timed access to #proof; auto-unlocks after duration minutes.  Usage: timedprize @winner <minutes>"""
        if not 1 <= duration <= MAX_PROOF_MINUTES:
            await ctx.send(
                f"Duration must be between 1 and {MAX_PROOF_MINUTES} minutes.",
                delete_after=10,
            )
            return
        ch = await self.get_proof_channel(ctx.guild)
        if not ch:
            await ctx.send("Channel '#proof' not found.", delete_after=10)
            return

        # _grant cancels any earlier timer and persists the new deadline so a
        # restart can recover it (bug #8).
        error = await self._grant_or_explain(
            ch,
            winner,
            actor_id=ctx.author.id,
            minutes=duration,
            notify=ctx.channel,
        )
        if error:
            await ctx.send(error, delete_after=20)
            return
        await ctx.send(
            f"{winner.mention} has been granted access to {ch.mention} for **{duration}** minute(s)!",
            delete_after=10,
        )


def _forbidden_text(proof_channel: discord.TextChannel) -> str:
    return (
        f"❌ Discord wouldn't let me change {proof_channel.mention}'s permissions. "
        "Check that I have **Manage Channels** and **Manage Roles**, then try again."
    )


async def _clear_persisted_lock(proof_channel: discord.TextChannel) -> None:
    """Drop the channel's persisted timed-lock deadline. Best-effort."""
    try:
        from utils.db import proof_channel_locks

        await proof_channel_locks.delete_lock(
            proof_channel.guild.id,
            proof_channel.id,
        )
    except Exception:  # noqa: BLE001 — persistence cleanup is best-effort
        logger.exception(
            "proof: failed to clear persisted lock for channel %s",
            proof_channel.id,
        )


async def _emit_prize_audit(
    proof_channel: discord.TextChannel,
    *,
    mutation_type: str,
    new_value: str | None,
    actor_id: int | None,
    actor_type: str = "admin",
) -> None:
    """Audit a prize-access permission change (Q-0209 proof-channel punch #2).

    The lock/unlock is an ephemeral permission-overwrite change rather than a
    DB mutation, so it has no ``*_mutation.py`` seam — but other access
    surfaces audit, so a prize session must leave a trail too. Best-effort:
    an audit-bus failure never blocks the access change.
    """
    from datetime import datetime, timezone
    from uuid import uuid4

    from services.audit_events import emit_audit_action

    guild = proof_channel.guild
    try:
        await emit_audit_action(
            mutation_id=str(uuid4()),
            subsystem="proof_channel",
            mutation_type=mutation_type,
            target=f"channel:{proof_channel.id}",
            scope="guild",
            guild_id=guild.id if guild else None,
            prev_value=None,
            new_value=new_value,
            actor_id=actor_id,
            actor_type=actor_type,
            occurred_at=datetime.now(tz=timezone.utc),
        )
    except Exception:  # noqa: BLE001 — audit is best-effort; never block access
        logger.exception(
            "proof channel: audit emit failed for %s (channel %s); "
            "the permission change is authoritative either way.",
            mutation_type,
            proof_channel.id,
        )


async def setup(bot):
    await bot.add_cog(ProofChannelCog(bot))
    logger.info("ProofChannelCog loaded.")
