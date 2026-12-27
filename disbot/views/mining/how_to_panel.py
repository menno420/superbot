"""Mining How-to panel — a one-screen "how mining works" guide for new players.

Mining completion-cert punch-list #1 (``docs/planning/feature-completion/units/mining.md``):
the hub already carries an inline ``_ACTIONS_GUIDE`` routing list and per-panel blurbs, but
there was no single dedicated 📖 How-to button at the hub — the bar Fishing/Blackjack already
meet. This adds it: a static, one-screen onboarding guide reached from the main hub, returning
via the established "↩ Mining Hub" back button (mirrors ``character_hub``).

A child of the mining hub: ``HubView`` + ``SUBSYSTEM = "mining"`` (invoker lock + standard nav),
no game logic of its own. The back button swaps to a nav-carrying view (``MiningHubView``), so it
is not a dead-end terminal handler (the #1529 ``no_dead_end`` arch guard).
"""

from __future__ import annotations

import discord

from utils.ui_constants import MINING_COLOR
from views.base import HubView

_HOW_TO = (
    "**1. ⛏️ Mine**\nThe arrows dig: each one moves you one step and gives you what was "
    "there. **Deeper** goes down a level, where the ore is better. You need a light for that.\n\n"
    "**2. 🌲 Harvest**\nGives wood. A pickaxe takes 2 wood and 3 stone, a torch 2 wood.\n\n"
    "**3. 🔨 Workshop**\nCraft gear from what you found, repair it, or sell ore for coins.\n\n"
    "**4. 🧰 Gear**\n**Equip Best** puts on the best you own.\n\n"
    "**5. 🧍 Character**\nYour things, skills, vault and home.\n\n"
    "**Good to know**\n"
    "• Digging costs energy ⚡. It comes back by itself.\n"
    "• Tools wear out. Repair them before they break.\n"
    "• The menu always says what to do next."
)


def build_how_to_embed() -> discord.Embed:
    """The static "how mining works" onboarding guide (no per-player state)."""
    return discord.Embed(
        title="📖 How mining works",
        description=_HOW_TO,
        color=MINING_COLOR,
    )


class MiningHowToView(HubView):
    """The How-to panel — a static guide with a back button to the mining hub."""

    SUBSYSTEM = "mining"

    def __init__(self, author: discord.Member | discord.User, guild_id: int) -> None:
        super().__init__(author)
        self.guild_id = guild_id

    @discord.ui.button(label="↩ Mining Hub", style=discord.ButtonStyle.secondary, row=2)
    async def back_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        from views.mining.main_panel import MiningHubView, build_overview_embed

        embed = await build_overview_embed(
            self._author.id,
            self.guild_id,
            name=getattr(self._author, "display_name", None),
        )
        await interaction.response.edit_message(
            embed=embed,
            view=MiningHubView(owner_id=interaction.user.id),
            attachments=[],
        )
        self.stop()


__all__ = ["MiningHowToView", "build_how_to_embed"]
