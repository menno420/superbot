"""One switch per feature for the whole server: which one it is, and how it is saved.

A feature can be kept from working in two places. Every feature has a choice in
:mod:`services.command_routing`: its commands and menus. Some also have a main setting
of their own, and that one decides whether they do their work. For those the setting is
the switch, and an old "off" in the routing is taken away when somebody switches them on.

:func:`switch` is what a page with one switch calls. It writes nothing itself: both
writers it uses check, save and audit as they always do.
"""

from __future__ import annotations

from typing import Any

from services import command_routing

#: Feature → the setting that is its switch.
OWN_SWITCH = {
    "ai": "ai_enabled",
    "automod": "enabled",
    "counters": "enabled",
    "image_moderation": "enabled",
    "karma": "enabled",
    "logging": "enabled",
    "proof_channel": "giveaways_enabled",
    "security": "enabled",
    "swearjar": "enabled",
    "uwulock": "enabled",
    "welcome": "enabled",
}

#: These go on with their work while their commands are off: they listen to the server,
#: and nothing but their own setting stops them.
RUNS_WITHOUT_COMMANDS = frozenset(
    {
        "automod",
        "cleanup",
        "counters",
        "image_moderation",
        "logging",
        "security",
        "welcome",
    },
)


class NeedsAnotherFeatureError(Exception):
    """The feature can't work while another one is off."""

    def __init__(self, feature: str) -> None:
        super().__init__(feature)
        self.feature = feature


async def switch(guild: Any, member: Any, feature: str, on: bool) -> str:
    """Switch *feature* on or off for the whole server.

    A nonempty warning means the setting was saved but the outcome needs
    review. Never continue to enable commands after a failed projection.

    The caller has checked that *member* is an administrator. Raises
    :class:`NeedsAnotherFeatureError`, or what the settings pipeline raises.
    """
    setting = OWN_SWITCH.get(feature)
    why = None
    if on:
        rules = await command_routing.get_rules(guild.id)
        why = command_routing.switched_off(
            rules,
            feature,
            channel_id=None,
            category_id=None,
        )
        if why is not None and why.feature not in command_routing.GROUPS | {feature}:
            raise NeedsAnotherFeatureError(why.feature)
    if setting is not None:
        from services.settings_mutation import SettingsMutationPipeline, save_warning

        result = await SettingsMutationPipeline().set_value(
            guild, feature, setting, on, member
        )
        if warning := save_warning(result):
            return warning
    if setting is None or why is not None:
        try:
            await command_routing.set_policy(
                guild_id=guild.id,
                scope_type="guild",
                scope_id=None,
                cog_name=feature,
                enabled=on,
                actor_id=member.id,
            )
        except Exception:
            if setting is None:
                raise
            return (
                "The setting was saved. Command access could not be confirmed. "
                "Reload and review this feature before retrying."
            )
    return ""


__all__ = ["OWN_SWITCH", "RUNS_WITHOUT_COMMANDS", "NeedsAnotherFeatureError", "switch"]
