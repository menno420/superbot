"""What a stored moderation action is called in plain words.

One list for a member's history (``services.moderation_helpers``) and for the staff log
(``services.change_words``).
"""

from __future__ import annotations

#: ``auto_delete:<rule>`` rows are removals by the bot itself.
ACTIONS: dict[str, tuple[str, str]] = {
    "warn": ("⚠️", "Warned"),
    "timeout": ("⏳", "Timed out"),
    "kick": ("👢", "Kicked"),
    "ban": ("🚫", "Banned"),
    "unban": ("✅", "Unbanned"),
    "clearwarnings": ("⬛", "Warnings cleared"),
    "clear_warnings": ("⬛", "Warnings cleared"),
    "post_action_cleanup": ("🧽", "Recent messages removed"),
    "cleanup_history": ("🧹", "Messages cleaned up"),
}
RULES: dict[str, str] = {
    "cleanup.prohibited_words": "blocked word",
    "cleanup.word_list": "word on a list",
    "cleanup.command_access": "command not allowed there",
    "cleanup.command_policy": "command not allowed there",
    "automod.spam": "spam",
    "automod.cross_channel_spam": "spam across channels",
    "automod.duplicate": "repeated message",
    "automod.invite_link": "invite link",
    "automod.caps": "caps",
    "automod.mass_mentions": "mass ping",
    "image_moderation": "picture",
    "chain.violation": "broke the word chain rules",
    "counting.invalid": "wrong count",
}


def action_words(action: str) -> tuple[str, str]:
    """``(emoji, words)`` for a stored action."""
    root, _, rule = action.partition(":")
    if root in ("auto_delete", "flag"):
        why = RULES.get(rule) or RULES.get(rule.partition(".")[0], "automatic rule")
        if root == "flag":
            return "🚩", f"Reported to staff ({why})"
        return "🗑️", f"Message removed ({why})"
    return ACTIONS.get(root, ("•", root.replace("_", " ").capitalize()))


__all__ = ["ACTIONS", "RULES", "action_words"]
