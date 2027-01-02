"""Help SubsystemSchema — the "Help appearance" domain panel (audit Phase 5).

Help's guild configuration is the HLP-3 overlay (hide / rename /
re-describe, stored in ``help_overlay`` behind the audited
``services/help_overlay_mutation`` seam) — a dedicated-panel domain, not
scalar settings. Declaring a :class:`DomainPanelSpec` makes the Settings
hub discover **Help appearance** as a domain-config group (the #654
declaration model), routing operators to the same editor the staff hub's
``✏️ Help editor`` button opens.
"""

from __future__ import annotations

from core.runtime.participation_schema import (
    ParticipationSchema,
    PreferenceSpec,
    PreferenceValueType,
)
from core.runtime.subsystem_schema import (
    DomainPanelSpec,
    SettingSpec,
    SubsystemSchema,
)
from utils.settings_keys.help import HELP_PRIVATE_MENUS

HELP_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="help",
    settings=(
        SettingSpec(
            name="private_menus",
            value_type=bool,
            default=False,
            settings_key=HELP_PRIVATE_MENUS,
            capability_required="help.settings.configure",
            label="Hide menus opened with ! commands",
            hint=(
                "Off: menus open in the channel for everyone to see. "
                "On: members press a button to open them privately. "
                "Slash commands keep their own privacy either way."
            ),
        ),
    ),
    domain_panels=(
        DomainPanelSpec(
            name="Help appearance",
            description=(
                "Hide, rename, or re-describe Help entries for this server "
                "(display-only — never affects permissions or execution). "
                "Edited in the Help editor panel; every write is audited."
            ),
            capability_required="help.settings.configure",
            opener="views.settings.domain_openers:open_help_editor",
        ),
    ),
    version=1,
)


HELP_LOOK = PreferenceSpec(
    name="home_look",
    description="How Help looks for me",
    value_type=PreferenceValueType.ENUM,
    default="guided",
    allowed_values=("guided", "compact"),
    value_labels=("Guided: what each part is for", "Short list"),
)


def register_schemas() -> None:
    """Register the Help subsystem schemas. Idempotent."""
    from core.runtime import participation_schema, subsystem_schema
    from services.member_menu import CREATURE_INVITES, DUELS, INVITES, MENU, WALLET

    subsystem_schema.register(HELP_CONFIG_SCHEMA)
    participation_schema.register(
        ParticipationSchema(
            subsystem="help",
            preference_specs=(
                HELP_LOOK,
                MENU,
                INVITES,
                DUELS,
                CREATURE_INVITES,
                WALLET,
            ),
        ),
    )


__all__ = ["HELP_CONFIG_SCHEMA", "HELP_LOOK", "register_schemas"]
