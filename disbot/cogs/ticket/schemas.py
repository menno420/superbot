"""Ticket SubsystemSchema — the "Help desk" domain panel.

The help desk keeps its configuration (staff role, log channel, enabled
flag, launcher panel) in its own ticket tables behind ``ticket_service``,
not in scalar settings. Declaring a :class:`DomainPanelSpec` lists the
help desk in ``!settings`` and opens the same setup panel ``!ticketsetup``
opens.
"""

from __future__ import annotations

from core.runtime.subsystem_schema import DomainPanelSpec, SubsystemSchema

TICKET_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="ticket",
    domain_panels=(
        DomainPanelSpec(
            name="Help desk setup",
            description=(
                "Staff role, ticket log channel, turning tickets on or off, "
                "and posting the Open-a-ticket panel."
            ),
            capability_required="ticket.config.update",
            opener="views.settings.domain_openers:open_ticket_config",
        ),
    ),
    version=1,
)


def register_schemas() -> None:
    """Register the ticket subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(TICKET_CONFIG_SCHEMA)


__all__ = ["TICKET_CONFIG_SCHEMA", "register_schemas"]
