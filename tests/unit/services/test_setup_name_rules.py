"""The channel-name rules against the features that really exist.

Seven of the ten old rules pointed at a slot no feature had, and nobody noticed: the
tests used a schema made up to fit them. These use the registered ones.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

from core.runtime import subsystem_schema
from services import setup_plan
from services.guild_snapshot import ChannelMeta, GuildSnapshot
from services.setup_operations import operations_from_recommendations

_COGS = Path(__file__).resolve().parents[3] / "disbot" / "cogs"


@pytest.fixture
def real_schemas():
    saved = subsystem_schema.all_schemas()
    subsystem_schema._reset_for_tests()
    for path in sorted(_COGS.glob("*/schemas.py")):
        importlib.import_module(f"cogs.{path.parent.name}.schemas").register_schemas()
    yield subsystem_schema.all_schemas()
    subsystem_schema._reset_for_tests()
    for schema in saved.values():
        subsystem_schema.register(schema)


def channel(id_: int, name: str, **changes) -> ChannelMeta:
    values = {
        "type": "text",
        "topic": None,
        "parent_category": None,
        "position": id_,
        "bot_can_view": True,
        "bot_can_send": True,
        "bot_can_embed": True,
        "private_log": "log" in name,
        "public": "log" not in name,
    }
    return ChannelMeta(id=id_, name=name, **{**values, **changes})


def server(*channels: ChannelMeta) -> GuildSnapshot:
    return GuildSnapshot(guild_id=1, guild_name="T", owner_id=9, channels=channels)


async def suggest(*channels: ChannelMeta):
    return await setup_plan.DeterministicAdvisor().suggest(server(*channels))


@pytest.mark.asyncio
async def test_every_rule_gives_a_change_that_can_be_prepared(real_schemas):
    for number, rule in enumerate(setup_plan._CHANNEL_RULES, 1):
        draft = await suggest(channel(number, rule.tokens[0]))
        assert draft.dropped == (), rule
        [rec] = draft.recommendations
        assert (rec.subsystem, rec.binding_name) == (rule.subsystem, rule.binding_name)
        [op] = operations_from_recommendations([rec])
        assert op.kind == ("set_setting" if rule.setting else "bind_channel")


@pytest.mark.asyncio
async def test_the_welcome_channel_is_a_setting(real_schemas):
    draft = await suggest(channel(7, "welcome"))
    [op] = operations_from_recommendations(list(draft.recommendations))
    assert (op.subsystem, op.setting_name, op.value) == ("welcome", "channel", "7")
    spec = next(s for s in real_schemas["welcome"].settings if s.name == "channel")
    spec.validator(op.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("welcome", {"bot_can_send": False}),
        ("welcome", {"bot_can_embed": False}),
        ("welcome", {"type": "voice"}),
        ("mod-log", {"private_log": False}),
    ],
)
async def test_a_channel_that_can_not_do_the_job_is_left_out(real_schemas, name, changes):
    draft = await suggest(channel(1, name, **changes))
    assert draft.recommendations == ()
    assert len(draft.dropped) == 1


@pytest.mark.asyncio
async def test_a_worse_name_that_works_beats_a_better_one_that_does_not(real_schemas):
    draft = await suggest(
        channel(1, "welcome", bot_can_send=False), channel(2, "welcome-hall")
    )
    assert [rec.target_id for rec in draft.recommendations] == [2]
    assert draft.dropped == ()


@pytest.mark.asyncio
async def test_ordinary_channels_give_no_suggestion(real_schemas):
    names = ("rules", "general", "bot-commands", "counting", "shop", "staff")
    draft = await suggest(*(channel(n, name) for n, name in enumerate(names, 1)))
    assert draft.recommendations == ()
    assert draft.dropped == ()
