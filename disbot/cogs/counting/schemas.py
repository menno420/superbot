"""Counting SubsystemSchema — the "Counting game" domain panel.

Counting's configuration (which channels count, the mode, turn-taking and
reset-on-wrong toggles) lives in the counting tables and is edited from
the counting hub panel. Declaring a :class:`DomainPanelSpec` lists it in
``!settings``; with no opener the Settings button opens the counting cog's
own hub panel (``build_help_menu_view``).
"""

from __future__ import annotations

from core.runtime.subsystem_schema import DomainPanelSpec, SubsystemSchema

COUNTING_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="counting",
    domain_panels=(
        DomainPanelSpec(
            name="Counting game",
            description=(
                "Start or stop counting in a channel, pick the mode, and "
                "toggle turn-taking and reset-on-wrong-number."
            ),
        ),
    ),
    version=1,
)


def register_schemas() -> None:
    """Register the counting subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(COUNTING_CONFIG_SCHEMA)


__all__ = ["COUNTING_CONFIG_SCHEMA", "register_schemas"]
