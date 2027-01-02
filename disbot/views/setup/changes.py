"""The screens for prepared setup changes: ready, check, busy and result.

Pattern: ``before_after_diff``. Text comes from
:mod:`services.setup_change_text`, signs from :class:`State`.
"""

from __future__ import annotations

from collections.abc import Sequence

import discord

from services.setup_advisor_review import DraftReview
from services.setup_change_text import ChangeText
from utils.progress import count_bar
from utils.ux_patterns.states import State

_FIELD = 1000
NOTHING_YET = "Nothing has changed yet."


def plural(count: int, noun: str = "change") -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def clip(lines: Sequence[str]) -> str:
    """Whole lines that fit one field, and how many are left."""
    shown: list[str] = []
    size = 0
    for line in lines:
        if size + len(line) + 1 > _FIELD - 20:
            break
        shown.append(line)
        size += len(line) + 1
    if len(shown) < len(lines):
        shown.append(f"and {len(lines) - len(shown)} more")
    return "\n".join(shown) or "…"


def _joined(titles: list[str]) -> str:
    return (
        titles[0] if len(titles) == 1 else f"{', '.join(titles[:-1])} and {titles[-1]}"
    )


def _together(texts: Sequence[ChangeText], *, compare: bool) -> list[str]:
    """One line per result: three logs that share a channel are one line."""
    found: dict[tuple[str, str], list[ChangeText]] = {}
    for text in texts:
        found.setdefault((text.now if compare else "", text.after), []).append(text)
    lines = []
    for (now, after), same in found.items():
        if len(same) == 1 or after in ("on", "off"):
            lines += [t.compare() if compare else t.line() for t in same]
            continue
        titles = _joined([t.title for t in same])
        lines.append(f"{titles}: {now} → {after}" if compare else f"{titles} → {after}")
    return lines


def _reasons(blocked: Sequence[ChangeText]) -> list[str]:
    """Each reason once, with everything it stops."""
    found: dict[str, list[str]] = {}
    for text in blocked:
        found.setdefault(text.blocked, []).append(text.title)
    return [f"{_joined(titles)}: {why}" for why, titles in found.items()]


def _by_group(texts: Sequence[ChangeText]) -> dict[str, list[ChangeText]]:
    groups: dict[str, list[ChangeText]] = {}
    for text in texts:
        groups.setdefault(text.group, []).append(text)
    return groups


def ready_embed(texts: Sequence[ChangeText], *, kept: int = 0) -> discord.Embed:
    """Short: what is prepared, right after taking suggestions."""
    new = [text for text in texts if text.changes]
    embed = discord.Embed(
        title=State.PREPARED.says(f"{plural(len(new))} ready"),
        description=f"**{NOTHING_YET}**",
        color=State.PREPARED.color,
    )
    if not new:
        embed.title = State.WORKING.says("Already set up this way")
        embed.description = "These suggestions would change nothing."
        embed.color = State.WORKING.color
    for group, items in list(_by_group(new).items())[:20]:
        embed.add_field(
            name=f"{group} · {len(items)}",
            value=clip(_together(items, compare=False)),
            inline=False,
        )
    if kept:
        embed.add_field(
            name="Your own choices stay",
            value=f"{plural(kept, 'suggestion')} skipped, because you already chose those yourself.",
            inline=False,
        )
    if new:
        embed.set_footer(text="Next: check them, then apply.")
    return embed


def all_changes_blocked(texts: Sequence[ChangeText]) -> bool:
    changes = [text for text in texts if text.changes]
    return bool(changes) and all(text.blocked for text in changes)


def check_embed(texts: Sequence[ChangeText]) -> discord.Embed:
    """Now and after, for everything that would really change."""
    if not texts:
        return discord.Embed(
            title="No changes prepared",
            description="Choose something in the setup steps, then come back here.",
            color=State.OFF.color,
        )
    new = [text for text in texts if text.changes]
    same = len(texts) - len(new)
    embed = discord.Embed(
        title=f"Apply {'this' if len(new) == 1 else 'these'} {plural(len(new))}?",
        description=f"{State.PREPARED.sign} **{NOTHING_YET}**",
        color=State.PREPARED.color,
    )
    if not new:
        embed.title = State.WORKING.says("Everything is already set this way")
        embed.description = "Applying would change nothing."
    elif same:
        embed.description += (
            f" {same} of the {len(texts)} {'is' if same == 1 else 'are'} "
            "already set this way and left out."
        )
    groups = _by_group(new)
    for group, items in list(groups.items())[:20]:
        embed.add_field(
            name=group, value=clip(_together(items, compare=True)), inline=False
        )
    if blocked := [text for text in new if text.blocked]:
        embed.add_field(
            name=State.BLOCKED.says("These will not work yet"),
            value=clip(_reasons(blocked)),
            inline=False,
        )
    if all_changes_blocked(new):
        embed.title = State.BLOCKED.says("No changes can be applied yet")
        embed.color = State.BLOCKED.color
        embed.add_field(
            name="What to do next",
            value="Go back to choose another option. If permissions change, reopen Check changes.",
            inline=False,
        )
    elif new:
        made = any(text.creates for text in new)
        embed.add_field(
            name="Changing your mind later",
            value="Settings can be changed back at any time."
            + (" Something new stays until you delete it." if made else ""),
            inline=False,
        )
    return embed


def checked_embed(review: DraftReview, *, same: bool = True) -> discord.Embed:
    """What the check of the prepared changes found.

    ``same`` is false when the draft changed after the screen was opened.
    """
    fails, unknown = review.having("fails"), review.having("unknown")
    if fails:
        state, title = State.BLOCKED, "Not everything will work"
    elif unknown:
        state, title = State.UNKNOWN, "I could not check everything"
    elif review.all_work:
        state, title = State.WORKING, "This can work"
    else:
        state, title = State.OFF, "Nothing to check"
    embed = discord.Embed(
        title=state.says(title), description=review.summary, color=state.color
    )
    for name, found in (
        (State.BLOCKED.says("Will not work"), fails),
        (State.UNKNOWN.says("Not checked"), unknown),
    ):
        if found:
            reasons: dict[str, list[str]] = {}
            for check in found:
                reasons.setdefault(check.why, []).append(check.title)
            embed.add_field(
                name=name,
                value=clip(
                    [f"{_joined(titles)}: {why}" for why, titles in reasons.items()]
                ),
                inline=False,
            )
    if not same:
        embed.add_field(
            name="Your prepared changes are newer than this screen",
            value="I checked the newest ones. Open **Check changes** again to see them.",
            inline=False,
        )
    embed.set_footer(text="Only a check. Nothing was changed or sent anywhere.")
    return embed


def one_embed(text: ChangeText, number: int, total: int) -> discord.Embed:
    """One change with everything known about it."""
    embed = discord.Embed(
        title=State.PREPARED.says(f"{text.group} · {number} of {total}"),
        description=f"**{text.title}**",
        color=State.PREPARED.color,
    )
    now = f"{text.now} → **{text.after.replace('**', '')}**"
    embed.add_field(
        name="Now → after",
        value=now if text.changes else f"{text.after} (already set this way)",
        inline=False,
    )
    for name, value in (
        ("Why SuperBot suggests it", text.why),
        ("What it does", text.detail),
        (State.BLOCKED.says("Will not work yet"), text.blocked),
    ):
        if value:
            embed.add_field(name=name, value=value[:_FIELD], inline=False)
    embed.set_footer(text=NOTHING_YET)
    return embed


def busy_embed(done: int, total: int) -> discord.Embed:
    return discord.Embed(
        title=State.BUSY.says("Applying your changes"),
        description=count_bar(done, total),
        color=State.BUSY.color,
    )


def result_embed(
    applied: Sequence[str],
    failed: Sequence[str],
    *,
    waiting: int = 0,
    warnings: Sequence[str] = (),
) -> discord.Embed:
    """What is live, what is not, and what was not looked at."""
    total = len(applied) + len(failed)
    if warnings:
        state = State.PARTLY
        embed = discord.Embed(
            title=state.says("Check before continuing"),
            description="Review these results before making more changes.",
            color=state.color,
        )
        embed.add_field(name="Needs checking", value=clip(warnings), inline=False)
    elif not failed:
        state = State.WORKING
        verb = "is" if total == 1 else "are"
        what = f"{plural(total)} {verb} live" if total else "All set"
        embed = discord.Embed(title=state.says(what), color=state.color)
    elif applied:
        state = State.PARTLY
        embed = discord.Embed(
            title=state.says(f"{len(applied)} of {plural(total)} are live"),
            description="What worked stays. What did not is still prepared, so you can try again.",
            color=state.color,
        )
    else:
        state = State.BLOCKED
        embed = discord.Embed(
            title=state.says("Nothing was changed"),
            description="Your choices are still prepared, so you can try again.",
            color=state.color,
        )
    if applied:
        embed.add_field(name="Live now", value=clip(applied), inline=False)
    if failed:
        embed.add_field(name="Didn't work", value=clip(failed), inline=False)
    elif applied and not warnings:
        embed.add_field(
            name="What next",
            value="Members can type `/help`. Run `/setup` any time to change something.",
            inline=False,
        )
    if waiting:
        verb = "was" if waiting == 1 else "were"
        embed.add_field(
            name=State.PREPARED.says("Added in the meantime"),
            value=(
                f"{plural(waiting, 'newer change')} {verb} added after you opened "
                "this and not applied. Open **Check changes** to see."
            ),
            inline=False,
        )
    return embed


__all__ = [
    "NOTHING_YET",
    "all_changes_blocked",
    "busy_embed",
    "check_embed",
    "checked_embed",
    "clip",
    "one_embed",
    "plural",
    "ready_embed",
    "result_embed",
]
