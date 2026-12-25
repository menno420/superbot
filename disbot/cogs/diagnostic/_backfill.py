"""Orchestration for ``!platform backfill`` (legacy-pointer → binding migration).

Kept out of ``diagnostic_cog.py`` (which is at the 800-LOC cog ceiling) and out of
``_platform_embeds.py`` (pure renderers): this helper does channel I/O + the
audited service mutation, so it lives in its own module. The cog command is a thin
wrapper that delegates here.

It completes the P0-3 pointer-lane convergence (plan §8): the retired
``xp.announce_channel`` / ``economy.log_channel`` pointers fall back to legacy KV
until their binding rows exist; ``apply`` writes those rows via the audited
``services.binding_backfill.apply_backfill`` seam, clearing the Config-arbitration
fallback consistency warning.

``!platform backfill all`` / ``!platform backfill apply all`` do the same for every
server at once. Platform owner only, and the result goes to a DM, because it names
other servers.
"""

from __future__ import annotations

import logging
from typing import Any

import discord
from discord.ext import commands

from cogs.diagnostic._platform_embeds import (
    build_backfill_apply_embed,
    build_backfill_dryrun_embed,
)
from views.private_panel import private_report

logger = logging.getLogger("bot.cogs.diagnostic.backfill")

# Nothing left to do for a setting in one of these states.
_SETTLED = frozenset({"both_absent", "binding_only", "match"})
_STATE_TEXT = {
    "candidate_valid": "ready to move",
    "candidate_invalid_target_missing": "points to a channel that no longer exists",
    "disagree": "old and new place name different channels; the new one is used",
}


async def _all_servers_lines(
    bot: Any,
    *,
    apply: bool,
    actor_id: int,
) -> tuple[list[str], int]:
    """One line per setting that is not settled, and how many can be / were moved.

    One server that fails never stops the others.
    """
    from services import binding_backfill

    lines: list[str] = []
    count = 0
    for guild in bot.guilds:
        name = discord.utils.escape_markdown(guild.name)
        if guild.unavailable:
            lines.append(f"**{name}**: not reachable now, skipped")
            continue
        try:
            summary = await binding_backfill.dry_run(guild)
            todo = [c for c in summary.candidates if c.classification not in _SETTLED]
            moved: dict[str, str] = {}
            reason = "no result"
            if apply and any(c.classification == "candidate_valid" for c in todo):
                result = await binding_backfill.apply_backfill(guild, actor_id=actor_id)
                moved = {w.legacy_key: w.write_status for w in result.writes}
                reason = result.error or reason
        except Exception as exc:  # noqa: BLE001 — isolate one bad server
            logger.warning("backfill failed for guild %s", guild.id, exc_info=True)
            lines.append(f"**{name}**: failed ({type(exc).__name__})")
            continue
        for c in todo:
            state = _STATE_TEXT.get(c.classification, c.classification)
            if c.classification == "candidate_valid":
                if not apply:
                    count += 1
                elif moved.get(c.legacy_key) == binding_backfill.WRITE_STATUS_WRITTEN:
                    count += 1
                    state = "moved"
                else:
                    state = f"not moved ({moved.get(c.legacy_key, reason)})"
            lines.append(f"**{name}** · `{c.subsystem}.{c.binding_name}`: {state}")
    return lines, count


async def _handle_all_servers(ctx: Any, *, apply: bool) -> None:
    from config import is_platform_owner

    if not is_platform_owner(ctx.author.id):
        await ctx.send("🚫 Only the bot owner can do this for all servers.")
        return
    lines, count = await _all_servers_lines(
        ctx.bot,
        apply=apply,
        actor_id=ctx.author.id,
    )
    if apply:
        head = f"**{count}** setting(s) moved to the new place."
    elif count:
        head = (
            f"**{count}** setting(s) can move to the new place. Nothing changed yet; "
            "`!platform backfill apply all` moves them."
        )
    else:
        head = "Nothing to move."
    paginator = commands.Paginator(prefix="", suffix="", max_size=1900)
    for line in (head, *lines):
        paginator.add_line(line)
    try:
        for page in paginator.pages:
            await ctx.author.send(page, allowed_mentions=discord.AllowedMentions.none())
    except discord.Forbidden:
        await ctx.send("I cannot DM you the report. Check your DMs before retrying.")
        return
    await ctx.send("The report is in your DMs.")


async def handle_platform_backfill(ctx: Any, action: str, scope: str = "") -> None:
    """Dry-run (default) or ``apply`` the binding backfill for ``ctx.guild``.

    ``action == "apply"`` writes the ``candidate_valid`` rows (idempotent,
    advisory-lock guarded, audited as ``actor_type='backfill'``); anything else
    is a read-only dry-run preview.
    """
    from services import binding_backfill

    words = {action.lower(), scope.lower()}
    if "all" in words:
        await _handle_all_servers(ctx, apply="apply" in words)
        return

    if ctx.guild is None:
        await ctx.send("⚠️ This command must be run in a guild.", delete_after=15)
        return

    if action.lower() == "apply":
        try:
            result = await binding_backfill.apply_backfill(
                ctx.guild,
                actor_id=ctx.author.id,
            )
        except binding_backfill.BackfillLockHeldError:
            await ctx.send(
                "⏳ A backfill is already running for this guild — "
                "try again in a moment.",
                delete_after=15,
            )
            return
        await private_report(ctx, embed=build_backfill_apply_embed(result))
        return

    summary = await binding_backfill.dry_run(ctx.guild)
    await private_report(ctx, embed=build_backfill_dryrun_embed(summary))
