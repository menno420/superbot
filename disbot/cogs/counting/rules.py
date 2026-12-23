"""The ``!count_rules`` screen."""

from __future__ import annotations

import discord


def build_rules_embed() -> discord.Embed:
    """What a player may write, and when a count is right."""
    embed = discord.Embed(title="Counting Game Rules", color=discord.Color.green())
    embed.add_field(
        name="1. Follow the Sequence",
        value="Provide the correct next number based on the game mode.",
        inline=False,
    )
    embed.add_field(
        name="2. Taking Turns",
        value="If enabled, users must take turns before counting again.",
        inline=False,
    )
    embed.add_field(
        name="3. Mode-Specific Rules",
        value="Each counting mode has unique rules (e.g., Fibonacci sequence, squares).",
        inline=False,
    )
    embed.add_field(
        name="4. Get Creative",
        value=(
            "Words, Roman numerals, number emoji and maths all count: "
            "`twenty-one`, `XXI`, `√441`, `5! - 99`, `log₂(8) * 7`, "
            "`|-21|`, `⌊21.9⌋`, `1 + 2 + ... + 6`, `Σ(n=1 to 6) n`, "
            "`∫₀¹ 21 dx`. With an `=`, both sides must be equal."
        ),
        inline=False,
    )
    embed.add_field(
        name="5. Respect the Channel",
        value="Use only the designated counting channel for the game.",
        inline=False,
    )
    embed.add_field(
        name="6. Have Fun!",
        value="Enjoy the game and encourage others to participate.",
        inline=False,
    )
    return embed
