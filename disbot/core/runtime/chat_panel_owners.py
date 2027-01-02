"""Who opened a menu that stands in a channel.

A prefix command's menu is readable by everyone there and belongs to the member
who ran it. This memory map covers the running process, including a second menu
whose panel anchor replaced the first one's; anchors cover a restart.
"""

from __future__ import annotations

from collections import OrderedDict

import discord

_OWNERS: OrderedDict[int, int] = OrderedDict()
_LIMIT = 5000


def remember(message: object, user_id: int) -> None:
    """Note who opened the menu on ``message``."""
    message_id = getattr(message, "id", None)
    if not isinstance(message_id, int):
        return
    _OWNERS[message_id] = user_id
    _OWNERS.move_to_end(message_id)
    while len(_OWNERS) > _LIMIT:
        _OWNERS.popitem(last=False)


def owner_of(message_id: int) -> int | None:
    return _OWNERS.get(message_id)


def clear() -> None:
    _OWNERS.clear()


async def opener_of(message_id: int) -> int | None:
    """The opener of a channel menu, or ``None`` for a post nobody owns."""
    owner = _OWNERS.get(message_id)
    if owner is not None:
        return owner
    from core.runtime import message_anchor_manager

    anchor = await message_anchor_manager.get_by_message_id(message_id)
    return anchor["user_id"] if anchor else None


async def refuse_other_member(interaction: discord.Interaction) -> bool:
    """Answer and return ``True`` when someone else's menu was pressed.

    For persistent menus that check permission instead of the anchor.
    """
    message = getattr(interaction, "message", None)
    if message is None or getattr(message.flags, "ephemeral", False) is True:
        return False
    owner = owner_of(message.id)
    if owner is None:
        try:
            owner = await opener_of(message.id)
        except Exception:  # noqa: BLE001 — unknown owner: the permission check holds
            return False
    if owner is None or owner == interaction.user.id:
        return False
    await interaction.response.send_message("This panel isn't yours.", ephemeral=True)
    return True
