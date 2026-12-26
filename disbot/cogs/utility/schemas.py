"""Where a server wants news about SuperBot."""

from __future__ import annotations

from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)
from utils.settings_keys import WHATS_NEW_FOR

CAPABILITY = "utility.news.configure"
#: Nobody is told anything until staff choose it.
AUDIENCES = ("off", "staff", "everyone")

UTILITY_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="utility",
    bindings=(
        BindingSpec(
            name="news_channel",
            kind=BindingKind.CHANNEL,
            required=False,
            hint="Where I post what is new in SuperBot, at most once a day.",
            capability_required=CAPABILITY,
            label="News about SuperBot",
        ),
    ),
    settings=(
        SettingSpec(
            name="news_for",
            value_type=str,
            default="off",
            settings_key=WHATS_NEW_FOR,
            capability_required=CAPABILITY,
            hint=(
                "Who the news about SuperBot is for: off, staff (also setup and "
                "moderation), or everyone (only what members can use). "
                "Choose the channel with /whatsnew."
            ),
            allowed_values=AUDIENCES,
            label="News about SuperBot is for",
        ),
    ),
    version=1,
)


def register_schemas() -> None:
    from core.runtime import subsystem_schema

    subsystem_schema.register(UTILITY_CONFIG_SCHEMA)


__all__ = ["AUDIENCES", "CAPABILITY", "UTILITY_CONFIG_SCHEMA", "register_schemas"]
