"""Ticket Engine Discord callbacks with real isolated receipts and a fake provider."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest
from tools.game_sim.workshop import FARMER, GHOST, GUILD, fake, pin

from services.adventure import encounter, proposal, workshop_ai
from services.adventure.encounter import Encounter
from views.adventure import station


@pytest.fixture
async def party(monkeypatch):
    seats = await pin(1, FARMER, ()), await pin(2, GHOST, ("phase", "telekinesis"))
    game = Encounter(GUILD, seats)
    world = SimpleNamespace(
        raw=game.save(),
        say=AsyncMock(),
        edit=AsyncMock(),
        anchor=SimpleNamespace(edit=AsyncMock()),
        reserve=AsyncMock(return_value=True),
        saved=0,
    )

    async def load(press):
        if press.channel.id != 5:
            raise PermissionError
        return Encounter.restore(GUILD, seats, world.raw)

    async def commit(press, updated, before):
        if before != world.raw:
            return False
        world.saved += 1
        world.raw = updated.save()
        return True

    async def suggest(req, **kwargs):
        assert await kwargs["permitted_and_consented"]()
        assert await kwargs["reserve_action"](4)
        assert kwargs["channel_id"] == 5
        reply = await fake(req)
        reply["data"]["intent"] = "private reading"
        return reply

    monkeypatch.setattr(station, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(station, "safe_edit", world.edit)
    monkeypatch.setattr(station, "safe_followup", world.say)
    monkeypatch.setattr(workshop_ai, "suggest", suggest)
    world.view = station.StationView(
        game, load, commit, world.reserve, SimpleNamespace(id=1)
    )
    world.press = SimpleNamespace(
        guild_id=GUILD,
        channel=SimpleNamespace(id=5),
        message=world.anchor,
        user=SimpleNamespace(id=1),
        response=SimpleNamespace(send_modal=AsyncMock()),
    )
    return world


async def write(world, text):
    await world.view.write.callback(world.press)
    modal = world.press.response.send_modal.await_args.args[0]
    modal.typed._value = text
    await modal.on_submit(world.press)
    assert world.say.await_args.kwargs["ephemeral"]
    return world.say.await_args.kwargs.get("view")


async def test_two_seats_confirm_only_then_journal_after_escape(party, monkeypatch):
    script = (
        (
            "I shout that someone on the platform hasn't paid for their ticket!",
            "distract",
            "engine",
            "player_1",
        ),
        (
            "While it's distracted, I wrap the chain around its drive wheel and attach it to the emergency brake.",
            "immobilize",
            "engine",
            "chain",
        ),
        (
            "We escape together through the exit before it can free itself.",
            "escape",
            "party",
            "exit",
        ),
    )

    async def interpret(request, **kwargs):
        assert await kwargs["permitted_and_consented"]()
        assert await kwargs["reserve_action"](4)

        async def generate(prompt):
            line, op, target, source = script[request["revision"]]
            assert prompt["input"]["player_says"] == line
            return dict(
                outcome="propose",
                intent="private reading",
                effects=[dict(op=op, target=target, source=source)],
                say="",
                question="",
            )

        return await proposal.ask(request, generate=generate)

    monkeypatch.setattr(workshop_ai, "suggest", interpret)
    for i, (line, *_) in enumerate(script):
        party.press.user = SimpleNamespace(id=i % 2 + 1)
        preview = await write(party, line)
        party.reserve.assert_awaited_with(party.press, 4, party.raw)
        assert party.saved == i
        assert "private reading" in party.say.await_args.args[1]
        await preview.yes.callback(party.press)
        await preview.yes.callback(party.press)
        assert party.saved == i + 1
        update = party.anchor.edit.await_args.kwargs
        text = update["embed"].description
        assert "private reading" not in text and "turnips" not in text
        assert len(text) < 800
        if i == 1:
            assert "P1 distraction +4" in text and "telekinesis +2" in text
            assert "9 + 10 vs 15" in text and "Cannot pursue" in text
            assert "Escape now" in text and "Hissing valve" not in text
        party.view = update["view"]
    assert party.reserve.await_count == 3
    assert "Escaped together" in text and "Party contributions" in text
    assert [b.label for b in party.view.children] == ["Journal"]
    await party.view.journal.callback(party.press)
    journal = party.say.await_args.kwargs["view"]
    assert len(journal.entries) == 3
    assert "d20 14" in journal.entries[0]
    assert "9 + 10" in journal.entries[1]
    assert party.say.await_args.kwargs["ephemeral"]
    party.press.user = SimpleNamespace(id=3)
    await party.view.journal.callback(party.press)
    assert "view" not in party.say.await_args.kwargs


async def test_wrong_owner_channel_cancel_timeout_and_replacement(party, monkeypatch):
    old = await write(party, "distract")
    party.press.user = SimpleNamespace(id=2)
    assert not await old.interaction_check(
        SimpleNamespace(
            user=party.press.user, response=SimpleNamespace(send_message=AsyncMock())
        )
    )
    await party.view.write.callback(party.press)
    assert party.press.response.send_modal.await_count == 1
    party.press.user = SimpleNamespace(id=1)
    party.press.channel.id = 6
    await old.yes.callback(party.press)
    party.press.channel.id = 5
    earlier = await write(party, "escape")
    latest = await write(party, "distract")
    await earlier.yes.callback(party.press)
    await latest.cancel.callback(party.press)
    await latest.yes.callback(party.press)
    expired = await write(party, "distract")
    monkeypatch.setattr(encounter, "monotonic", lambda: expired.ticket.expires)
    await expired.yes.callback(party.press)
    assert party.saved == 0
    party.anchor.edit.assert_not_awaited()


async def test_unsupported_and_failed_delivery_do_not_force_another_move(party):
    assert await write(party, "I open a portal to the moon") is None
    assert "No turn used" in party.say.await_args.args[1]
    assert party.saved == 0
    quick = next(b for b in party.view.children if b.label == "Distract")
    await quick.callback(party.press)
    preview = party.say.await_args.kwargs["view"]
    party.anchor.edit.side_effect = discord.Forbidden(
        SimpleNamespace(status=403, reason="gone"), "gone"
    )
    await preview.yes.callback(party.press)
    assert "Turn saved" in party.edit.await_args.kwargs["content"]
    assert "/adventure" in party.edit.await_args.kwargs["content"]
    assert party.saved == party.reserve.await_count == 1
    await quick.callback(party.press)
    assert "view" not in party.say.await_args.kwargs


async def test_novel_valve_action_and_late_reply_replaced_by_a_button(
    party, monkeypatch
):
    async def interpret(request, **kwargs):
        assert (
            request["text"] == "Bleed off the boiler's pressure using the hissing knob."
        )
        return dict(
            v=1,
            kind="action",
            revision=request["revision"],
            status="propose",
            data=dict(
                intent="Drain the boiler",
                effects=[dict(op="vent", target="engine", source="valve")],
            ),
        )

    monkeypatch.setattr(workshop_ai, "suggest", interpret)
    text = "Bleed off the boiler's pressure using the hissing knob."
    preview = await write(party, text)
    assert preview.ticket.plan.op == "vent"
    assert "wits" in preview.ticket.summary
    await preview.cancel.callback(party.press)

    async def late(request, **kwargs):
        await party.view.preview(party.press, party.anchor, op="escape")
        assert not await kwargs["permitted_and_consented"]()
        return await interpret(request, **kwargs)

    monkeypatch.setattr(workshop_ai, "suggest", late)
    assert await write(party, text) is None
    assert party.saved == 0
    party.anchor.edit.assert_not_awaited()


async def test_newer_game_wins_compare_and_swap(party):
    preview = await write(party, "distract")
    party.view.commit = AsyncMock(return_value=False)
    await preview.yes.callback(party.press)
    assert "Reopen" in party.edit.await_args.kwargs["content"]
    party.anchor.edit.assert_not_awaited()
    assert party.saved == 0
