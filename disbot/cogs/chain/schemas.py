"""Chain SubsystemSchema — the "Word chains" domain panel.

Word-chain configuration (which channels run a chain, the allowed word and
the word limit) lives in the chain tables and is edited from the chain
management panel. Declaring a :class:`DomainPanelSpec` lists it in
``!settings``; with no opener the Settings button opens the chain cog's
own panel (``build_help_menu_view``).
"""

from __future__ import annotations

from core.runtime.subsystem_schema import DomainPanelSpec, SubsystemSchema

CHAIN_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="chain",
    domain_panels=(
        DomainPanelSpec(
            name="Word chains",
            description="Create or delete word chains and set their word limits.",
        ),
    ),
    version=1,
)


def register_schemas() -> None:
    """Register the chain subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(CHAIN_CONFIG_SCHEMA)


__all__ = ["CHAIN_CONFIG_SCHEMA", "register_schemas"]
