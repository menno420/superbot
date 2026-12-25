"""Global slash-tree sync rendering for ``!syncslash global``.

Extracted from ``cogs/admin_cog.py`` to keep that file under the S4.6 800-LOC
ceiling. The module owns the *logic + operator-message rendering* for the
``global`` scope; the cog method stays a thin "run it and send the string".

The default (un-forced) global path flows through the diff-gated
:func:`services.command_tree_sync.auto_sync_if_changed` — the same helper the
startup auto-sync uses — so a manual sync only burns a (rate-limited) global
sync when the command *paths* actually changed, and previews the diff. ``force``
keeps the old unconditional ``tree.sync()`` for parameter/description-only
changes the conservative path-diff deliberately misses.
"""

from __future__ import annotations

import discord
from discord.ext import commands

from services import command_tree_sync
from utils.ui_constants import INFO_COLOR
from views.private_panel import private_report


def format_sync_diff(
    added: tuple[str, ...],
    removed: tuple[str, ...],
) -> str:
    """One-line ``+N added / -M removed`` summary with a short path preview."""
    summary = f"+{len(added)} added, -{len(removed)} removed"
    preview = list(added[:5]) + [f"-{p}" for p in removed[:5]]
    if preview:
        summary += " — " + ", ".join(f"`{p}`" for p in preview)
    return summary


async def run_global_sync(bot: object, *, force: bool) -> str:
    """Sync (or diff-check) the global command tree and return the operator
    message to display. Never raises — a sync failure is rendered as text.
    """
    tree = bot.tree  # type: ignore[attr-defined]

    if force:
        try:
            command_tree_sync.use_plain_texts(tree)
            synced = await tree.sync()
        except discord.HTTPException as exc:
            return f"⚠️ Global sync failed: `{type(exc).__name__}`: {exc}"
        return (
            f"✅ Force-synced **{len(synced)}** slash commands globally. "
            "Propagation may take up to an hour."
        )

    outcome = await command_tree_sync.auto_sync_if_changed(bot, enabled=True)
    if outcome.reason == "fetch_failed":
        return (
            "⚠️ Couldn't fetch the live command list from Discord (logged). "
            "Try again, or `!syncslash global force` to sync anyway."
        )
    if outcome.reason == "unchanged":
        return (
            "✅ Global command tree already in sync — nothing to do. "
            "(Use `!syncslash global force` to resync changes to a "
            "parameter's type or limits, which the diff doesn't see.)"
        )

    diff = format_sync_diff(outcome.added, outcome.removed)
    if outcome.reworded:
        diff += f", {len(outcome.reworded)} texts changed"
    if outcome.reason == "sync_failed":
        return (
            f"⚠️ The tree changed ({diff}) but `tree.sync()` failed (logged). "
            "Try again shortly."
        )
    return (
        f"✅ Synced global slash commands ({diff}). Propagation may take up to an hour."
    )


async def send_command_list(
    bot: commands.Bot, ctx: commands.Context, scope: str
) -> None:
    """Render the local command tree privately, including context menus."""
    scope = scope.lower()
    if scope not in ("guild", "global"):
        await private_report(ctx, "❌ Invalid scope. Use `guild` or `global`.")
        return

    if scope == "global":
        commands_list = list(bot.tree.get_commands())
        title = "📋 Global Slash Commands"
    else:
        guild = ctx.guild
        if guild is None:
            await private_report(ctx, "❌ `guild` scope requires a guild context.")
            return
        commands_list = list(bot.tree.get_commands(guild=guild))
        title = f"📋 Guild Slash Commands — {guild.name}"

    if not commands_list:
        if scope == "guild":
            await private_report(
                ctx,
                "_No guild-local slash commands registered._ "
                "Most slash commands may be in the global tree. "
                "Use `!syncslash guild` to copy global commands into this guild "
                "and sync them immediately.",
            )
        else:
            await private_report(ctx, "_No global slash commands registered._")
        return

    ordered = sorted(commands_list, key=lambda c: c.name)
    lines = [
        f"`/{cmd.name}` — {getattr(cmd, 'description', None) or '_no description_'}"
        for cmd in ordered
    ]
    embed = discord.Embed(
        title=title,
        description="\n".join(lines),
        color=INFO_COLOR,
    )
    embed.set_footer(text=f"{len(commands_list)} commands.")
    await private_report(ctx, embed=embed)
