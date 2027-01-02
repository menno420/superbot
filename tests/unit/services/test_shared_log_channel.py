"""BUG-0039: several logs in one new channel. Only the first one worked.

Provisioning refuses to create a log whose name is taken, since that channel may
be public. The suggested plan asks for ``#bot-logs`` more than once.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from services.setup_operations import _apply_resource_create
from tests.support.setup_server import make_server
from views.setup.sections.logging_presets import _build_create_op, _LOGGING_BINDINGS

LOGS = [entry for entry in _LOGGING_BINDINGS if entry.intent == "general_logs"]


class Pipeline:
    """Creates a private channel; refuses a taken name, like the real one."""

    asked: list = []

    async def provision(self, guild, request, _actor, **_kwargs):
        self.asked.append(request)
        if request.mode == "create":
            taken = [c for c in guild.text_channels if c.name == request.custom_name]
            if taken:
                return SimpleNamespace(outcome="permission_blocked", mutation_id="m")
            guild.add(50, request.custom_name, private=True)
        return SimpleNamespace(outcome="success", mutation_id="m")


async def _apply_all(guild):
    Pipeline.asked = []
    with (
        patch("services.resource_provisioning.ResourceProvisioningPipeline", Pipeline),
        patch("services.server_logging.log_staff_roles", AsyncMock(return_value=[])),
    ):
        return [
            await _apply_resource_create(
                _build_create_op(entry, resource_name="bot-logs"),
                guild=guild,
                actor=None,
                actor_type="user",
                label=entry.binding_name,
            )
            for entry in LOGS
        ]


@pytest.mark.asyncio
async def test_the_general_logs_share_the_channel_the_first_one_made():
    guild = make_server()
    results = await _apply_all(guild)
    assert [r.status for r in results] == ["applied"] * len(LOGS)
    assert [(r.mode, r.existing_id) for r in Pipeline.asked] == [
        ("create", None),
        *[("use_existing", 50)] * (len(LOGS) - 1),
    ]
    assert [c.name for c in guild.text_channels] == ["bot-logs"]


@pytest.mark.asyncio
async def test_a_public_channel_with_that_name_is_still_refused():
    guild = make_server()
    guild.add(12, "bot-logs")
    results = await _apply_all(guild)
    assert [r.status for r in results] == ["failed"] * len(LOGS)
    assert all(r.mode == "create" for r in Pipeline.asked)
