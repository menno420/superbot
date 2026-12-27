"""The setup draft on a real database: remove one version of a row, not its successor."""

import os

import pytest

from services import setup_draft
from services.setup_operations import SetupOperation
from utils import db

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990011


def _op(name, value):
    return SetupOperation("set_setting", "moderation", setting_name=name, value=value)


async def _stage(name, value):
    await setup_draft.append(_op(name, value), guild_id=GUILD, actor_id=7, label=name)


async def test_discard_removes_what_was_shown_and_keeps_a_newer_version():
    await db.init()
    try:
        await setup_draft.clear(GUILD)
        await _stage("dm_on_action", "true")
        await _stage("require_reason", "true")
        shown = await setup_draft.list_rows(GUILD)
        await _stage("require_reason", "false")  # edited after it was shown

        assert await setup_draft.discard(GUILD, shown) == 1
        left = await setup_draft.list_rows(GUILD)
        assert [(row.op.setting_name, row.op.value) for row in left] == [
            ("require_reason", "false")
        ]
        assert left[0].id == shown[1].id
        assert left[0].seq != shown[1].seq
        assert await setup_draft.discard(GUILD, []) == 0
    finally:
        await setup_draft.clear(GUILD)
        await db.close()
