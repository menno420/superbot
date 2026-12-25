"""Convert a BTD6 response object into a Discord embed.

Lives in ``utils/`` so both ``cogs/btd6/`` (the existing tower / hero /
round prefix+slash commands) and ``views/btd6/`` (the PR 2 drill-down
detail views) can render the same response shape without crossing
layer boundaries.

The input ``response`` is duck-typed: any object with the
:class:`services.btd6_response_builder.BTD6Response` attributes works.
Typing it as ``Any`` preserves the utils → services boundary.
"""

from __future__ import annotations

from typing import Any

import discord

from utils.btd6.fact_text import fact_kind, readable_fact


def _extra_facts(response: Any) -> list[str]:
    """The grounding facts the answer does not already tell, ready to read."""
    repeats = getattr(response, "repeats", ()) or ()
    subject = getattr(response, "subject", "")
    lines: list[str] = []
    for fact in getattr(response, "live_facts", ()) or ():
        text = readable_fact(fact)
        if not text or text == response.short_answer or text in lines:
            continue
        # "Dart Monkey …" repeats the Dart Monkey answer; a second tower in the
        # same question does not. Paragon lines carry the paragon's own name.
        kind = fact_kind(fact)
        about_subject = text.startswith((f"{subject} ", f"{subject}'s ", f"{subject}:"))
        if kind in repeats and (about_subject or kind.startswith("btd6_paragon")):
            if not any(marker in text for marker in _NEVER_A_REPEAT):
                continue
        lines.append(text)
    return lines


# Said only in the facts, never in the answer above them.
_NEVER_A_REPEAT = ("first sent on round", "late-game/freeplay scaling")


def response_to_embed(response: Any) -> discord.Embed:
    """Convert a :class:`BTD6Response` into a Discord embed."""
    color = {
        "high": discord.Color.green(),
        "medium": discord.Color.gold(),
        "low": discord.Color.light_grey(),
    }.get(response.confidence, discord.Color.light_grey())
    embed = discord.Embed(
        title=response.title,
        description=response.short_answer,
        color=color,
    )
    if response.why_it_matters:
        embed.add_field(
            name="Why it matters",
            value=response.why_it_matters,
            inline=False,
        )
    for name, value in getattr(response, "fields", ()) or ():
        if value:
            embed.add_field(name=name, value=value[:1024], inline=False)
    if response.recommended_options:
        embed.add_field(
            name="Recommended options",
            value="\n".join(f"• {opt}" for opt in response.recommended_options),
            inline=False,
        )
    if response.common_mistakes:
        embed.add_field(
            name="Common mistakes",
            value="\n".join(f"• {m}" for m in response.common_mistakes),
            inline=False,
        )
    if response.version_sensitivity:
        embed.add_field(
            name="Version sensitivity",
            value=response.version_sensitivity,
            inline=False,
        )
    live_facts = _extra_facts(response)
    if live_facts:
        value = "\n".join(f"• {fact}" for fact in live_facts)
        if len(value) > 1024:
            kept: list[str] = []
            running = 0
            for fact in live_facts:
                line = f"• {fact}"
                if running + len(line) + 1 > 990:
                    break
                kept.append(line)
                running += len(line) + 1
            dropped = len(live_facts) - len(kept)
            value = "\n".join(kept) + f"\n… ({dropped} more)"
        embed.add_field(name="More details", value=value, inline=False)
    if response.follow_up:
        embed.add_field(name="Follow-up", value=response.follow_up, inline=False)
    if response.sources:
        embed.set_footer(text=" · ".join(response.sources))
    return embed


__all__ = ["response_to_embed"]
