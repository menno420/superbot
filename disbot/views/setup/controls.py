"""Retire transient wizard controls without touching a newer Discord message.

A private wizard may have no stored message ID. Track only live dispatchers,
not messages, settings or permissions. A worker restart drops both the views
and these weak references. Persistent welcome / resume buttons stay usable.
"""

from __future__ import annotations

from weakref import WeakKeyDictionary

import discord

Control = discord.ui.View | discord.ui.Modal
_owners: WeakKeyDictionary[Control, tuple[int, int]] = WeakKeyDictionary()


async def _expired(interaction: discord.Interaction) -> bool:
    await interaction.response.send_message(
        "This setup screen is closed. Use /setup to see your current choices.",
        ephemeral=True,
    )
    return False


def retire(guild_id: int, user_id: int | None = None) -> None:
    """Reject old presses, including on other admins' copies after a reset."""
    for control, (guild, owner) in list(_owners.items()):
        if guild == guild_id and (user_id is None or owner == user_id):
            # stop() alone leaves an unexplained interaction failure. Editing
            # the message here could overwrite a newer screen on that anchor.
            control.interaction_check = _expired  # type: ignore[method-assign]
            del _owners[control]


def track(view: discord.ui.View, member: discord.Member | discord.User) -> None:
    if not isinstance(member, discord.Member) or view in _owners:
        return
    guild_id = getattr(member.guild, "id", None)
    if guild_id is None:
        return
    _owners[view] = (guild_id, member.id)
    # A click sent before an anchor edit can arrive afterwards. Give each
    # review its own IDs, so Discord cannot route an old Apply press
    # to the next review. Other panels may parse their semantic IDs.
    for item in view.children:
        key = getattr(item, "custom_id", None)
        if key and key.startswith(("setup_final_review:", "setup_complete:")):
            item.custom_id = f"{key[:66]}:{view.id}"  # type: ignore[attr-defined]


def inherit(parent: discord.ui.View | None, child: Control) -> None:
    """Nested selectors and forms belong to the same draft as their parent."""
    if parent is None:
        return
    if parent.interaction_check is _expired:
        child.interaction_check = _expired  # type: ignore[method-assign]
    elif parent in _owners:
        _owners[child] = _owners[parent]
