"""Giveaway message: the embed and its public Enter button.

:class:`GiveawayEntryView` is an anchor-free :class:`PersistentView` (the
``TicketLauncherView`` precedent): one static custom_id, registered once at
boot with ``bot.add_view``, so the button keeps working across restarts for
every member. Which giveaway a click belongs to is read from the clicked
message's id — the view itself holds no state.
"""

from __future__ import annotations

import logging
from datetime import datetime

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.persistent_views import PersistentView, register
from services import giveaway_service
from services.giveaway_config import GIVEAWAY_EMOJI
from services.giveaway_rules import (
    Check,
    GiveawayRules,
    MemberFacts,
    chance_lines,
    checks,
    is_bypassed,
    missing,
    requirement_lines,
    tickets,
)
from views.base import BaseView

logger = logging.getLogger("bot.views.giveaways")

GIVEAWAY_COLOR = discord.Color.from_rgb(235, 69, 158)
ENDED_COLOR = discord.Color.dark_grey()
ENTER_CUSTOM_ID = "giveaway:enter"
CHANCES_CUSTOM_ID = "giveaway:chances"
CHANCES_EMOJI = "\U0001f39f️"  # 🎟️


def _ts(when: datetime, style: str) -> str:
    return f"<t:{int(when.timestamp())}:{style}>"


def running_embed(giveaway: giveaway_service.Giveaway, entries: int) -> discord.Embed:
    """The live giveaway: prize, end time, winners, host, entry count."""
    lines = [
        f"**{giveaway.prize}**",
        "",
        f"Click **{GIVEAWAY_EMOJI} Enter** to join.",
        f"Ends {_ts(giveaway.ends_at, 'R')} ({_ts(giveaway.ends_at, 'f')})",
        f"Winners: **{giveaway.winners_count}**",
        f"Hosted by <@{giveaway.host_id}>",
    ]
    lines.append(f"Entries: **{entries:,}**")
    # In the description, not in fields: those hold too little for many roles.
    for title, rules in (
        ("Who can enter", requirement_lines(giveaway.rules, giveaway.created_at)),
        ("Tickets", chance_lines(giveaway.rules)),
    ):
        if rules:
            lines += ["", f"**{title}**", _bullets(rules)]
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway",
        description="\n".join(lines),
        color=GIVEAWAY_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def ended_embed(
    giveaway: giveaway_service.Giveaway,
    entries: int,
    winner_ids: list[int],
    *,
    rerolled: bool = False,
) -> discord.Embed:
    """The finished giveaway: who won (or that nobody could)."""
    if winner_ids:
        label = "New winner" if rerolled else "Winner"
        if len(winner_ids) > 1:
            label += "s"
        won = f"{label}: " + ", ".join(f"<@{w}>" for w in winner_ids)
    else:
        won = "No valid entries — nobody won."
    lines = [
        f"**{giveaway.prize}**",
        "",
        won,
        f"Hosted by <@{giveaway.host_id}>",
        f"Entries: **{entries:,}**",
    ]
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway ended",
        description="\n".join(lines),
        color=ENDED_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def cancelled_embed(giveaway: giveaway_service.Giveaway) -> discord.Embed:
    embed = discord.Embed(
        title=f"{GIVEAWAY_EMOJI} Giveaway cancelled",
        description=f"~~**{giveaway.prize}**~~\n\nThis giveaway was cancelled — nobody won.",
        color=ENDED_COLOR,
    )
    embed.set_footer(text=f"Giveaway #{giveaway.id}")
    return embed


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"• {line}" for line in lines)


def refusal_embed(missing: list[Check]) -> discord.Embed:
    """Why this member cannot enter: exactly what is missing."""
    return discord.Embed(
        title="You can't enter this giveaway yet",
        description="What is missing:\n" + _bullets([_check_text(c) for c in missing]),
        color=ENDED_COLOR,
    )


def _check_text(check: Check) -> str:
    return f"{check.need} ({check.have})" if check.have else check.need


def tickets_text(rules: GiveawayRules, facts: MemberFacts) -> str:
    """A member's own number of tickets and the sum behind it."""
    if not rules.has_chances:
        return "Everybody has the same chance here."
    mine = tickets(rules, facts)
    word = "ticket" if mine.total == 1 else "tickets"
    return f"You have **{mine.total} {word}**:\n{_bullets(list(mine.lines))}"


def chances_embed(
    giveaway: giveaway_service.Giveaway,
    facts: MemberFacts,
    *,
    entered: bool,
) -> discord.Embed:
    """The private answer to **My chances**: requirements, tickets, entered."""
    rules, started = giveaway.rules, giveaway.created_at
    lacking = missing(rules, facts, started)
    lines = [f"**{giveaway.prize}**"]
    if rules.has_requirements:
        rows = [
            f"{'✅' if c.ok else '❌'} {_check_text(c)}"
            for c in checks(rules, facts, started)
        ]
        if is_bypassed(rules, facts):
            rows = ["✅ You have a role that can enter without the requirements"]
        lines += ["", "**Can you enter?**", *rows]
    lines += [
        "",
        "**Your tickets**",
        "None until everything above is ✅." if lacking else tickets_text(rules, facts),
    ]
    embed = discord.Embed(
        title=f"{CHANCES_EMOJI} Your chances",
        description="\n".join(lines),
        color=GIVEAWAY_COLOR,
    )
    if entered and lacking:
        status = (
            "You entered, but like this you can't win. It is checked again at the draw."
        )
    elif entered:
        status = "You entered. This is counted again at the draw."
    elif lacking:
        status = "You did not enter yet."
    else:
        status = "You did not enter yet. Press Enter to join."
    embed.set_footer(text=status)
    return embed


def _cog(interaction: discord.Interaction):  # -> ProofChannelCog | None
    client = interaction.client
    get_cog = getattr(client, "get_cog", None)
    return get_cog("ProofChannelCog") if get_cog else None


async def _own_facts(
    interaction: discord.Interaction,
    giveaway: giveaway_service.Giveaway,
) -> MemberFacts:
    user = interaction.user
    return (await giveaway_service.load_facts(giveaway, {user.id: user}))[user.id]


async def _clicked(
    interaction: discord.Interaction,
) -> giveaway_service.Giveaway | None:
    """The running giveaway under the pressed button (already deferred);
    ``None`` when it is over, and then the member has been told.
    """
    message = interaction.message
    giveaway = await giveaway_service.get_by_message(message.id) if message else None
    if giveaway is not None and giveaway.running:
        return giveaway
    await safe_followup(interaction, "This giveaway has ended.", ephemeral=True)
    return None


@register
class GiveawayEntryView(PersistentView):
    """The public buttons under every running giveaway.

    Without a giveaway it carries every button: that is the instance
    registered at boot. **My chances** is left out when there is nothing to
    explain (no requirements and equal chances).
    """

    SUBSYSTEM = "proof_channel"
    PANEL_ID = "giveaway_entry"
    # Public buttons for every member — no Help / Back-to-hub controls.
    STANDARD_NAV = False

    def __init__(self, giveaway: giveaway_service.Giveaway | None = None) -> None:
        super().__init__()
        if giveaway is not None and not (
            giveaway.rules.has_requirements or giveaway.rules.has_chances
        ):
            self.remove_item(self.chances)

    @discord.ui.button(
        label="Enter",
        style=discord.ButtonStyle.primary,
        emoji=GIVEAWAY_EMOJI,
        custom_id=ENTER_CUSTOM_ID,
    )
    async def enter(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        # Answer Discord first: the rules may take a few reads.
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        giveaway = await _clicked(interaction)
        if giveaway is None:
            return
        user = interaction.user
        if getattr(user, "bot", False):
            return
        facts = await _own_facts(interaction, giveaway)
        if await giveaway_service.is_entered(giveaway.id, user.id):
            await safe_followup(
                interaction,
                embed=chances_embed(giveaway, facts, entered=True),
                view=LeaveGiveawayView(giveaway.id, user),
                ephemeral=True,
            )
            return
        lacking = missing(giveaway.rules, facts, giveaway.created_at)
        if lacking:
            await safe_followup(
                interaction, embed=refusal_embed(lacking), ephemeral=True
            )
            return
        if await giveaway_service.enter(giveaway, user.id) == giveaway_service.CLOSED:
            await safe_followup(interaction, "This giveaway has ended.", ephemeral=True)
            return
        count = await giveaway_service.entry_count(giveaway.id)
        text = f"{GIVEAWAY_EMOJI} You're in! (Entries so far: {count:,})"
        if giveaway.rules.has_chances:
            text += f"\n{tickets_text(giveaway.rules, facts)}"
        if giveaway.rules.has_requirements or giveaway.rules.has_chances:
            text += "\n-# This is counted again at the draw."
        await safe_followup(interaction, text, ephemeral=True)
        cog = _cog(interaction)
        if cog is not None:
            cog.request_giveaway_refresh(giveaway.id)

    @discord.ui.button(
        label="My chances",
        style=discord.ButtonStyle.secondary,
        emoji=CHANCES_EMOJI,
        custom_id=CHANCES_CUSTOM_ID,
    )
    async def chances(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        giveaway = await _clicked(interaction)
        if giveaway is None:
            return
        facts = await _own_facts(interaction, giveaway)
        entered = await giveaway_service.is_entered(giveaway.id, interaction.user.id)
        await safe_followup(
            interaction,
            embed=chances_embed(giveaway, facts, entered=entered),
            ephemeral=True,
        )


class LeaveGiveawayView(BaseView):
    """Ephemeral follow-up for a member who clicked Enter twice."""

    def __init__(self, giveaway_id: int, user: discord.abc.User) -> None:
        super().__init__(user, timeout=120)  # type: ignore[arg-type]
        self.giveaway_id = giveaway_id
        self.user_id = user.id

    @discord.ui.button(label="Leave the giveaway", style=discord.ButtonStyle.secondary)
    async def leave(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if interaction.user.id != self.user_id:  # ephemeral, but be strict
            await interaction.response.send_message("Not your entry.", ephemeral=True)
            return
        giveaway = await giveaway_service.get(self.giveaway_id)
        if giveaway is None or not giveaway.running:
            await interaction.response.edit_message(
                content="This giveaway has ended.",
                embed=None,
                view=None,
            )
            return
        left = await giveaway_service.leave(giveaway, self.user_id)
        await interaction.response.edit_message(
            content="You left the giveaway."
            if left
            else "No change. Entries are closed or you already left.",
            embed=None,
            view=None,
        )
        cog = _cog(interaction)
        if cog is not None:
            cog.request_giveaway_refresh(giveaway.id)


__all__ = [
    "CHANCES_CUSTOM_ID",
    "ENTER_CUSTOM_ID",
    "GiveawayEntryView",
    "LeaveGiveawayView",
    "cancelled_embed",
    "chances_embed",
    "ended_embed",
    "refusal_embed",
    "running_embed",
    "tickets_text",
]
