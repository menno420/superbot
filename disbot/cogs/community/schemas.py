"""Community SubsystemSchema — the "Starboard" domain panel.

The starboard (hall-of-fame channel, star threshold, self-stars, ignored
channels) is stored by ``starboard_service`` and edited in its own config
panel; it has no subsystem of its own and sits under Community. Declaring a
:class:`DomainPanelSpec` lists it in ``!settings`` and opens the same panel
``!starboard panel`` opens.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import DomainPanelSpec, SubsystemSchema

COMMUNITY_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="community",
    domain_panels=(
        DomainPanelSpec(
            name="Starboard",
            description=(
                "Hall-of-fame channel, how many stars a message needs, "
                "self-stars, and channels to ignore."
            ),
            opener="views.settings.domain_openers:open_starboard_config",
        ),
    ),
    version=1,
)


def register_schemas() -> None:
    """Register the community subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(COMMUNITY_CONFIG_SCHEMA)


__all__ = ["COMMUNITY_CONFIG_SCHEMA", "register_schemas"]
