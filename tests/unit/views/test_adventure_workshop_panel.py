"""Private Adventure character UI over the real workshop replay and fake I/O."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.adventure.workshop import Workshop
from views.adventure import workshop as panel


SCOPE = (71, 13)
ORIGIN = "A librarian whose books weigh nothing while she remembers the title."


@pytest.fixture
async def world(monkeypatch):
    s = SimpleNamespace(
        version=0,
        raw=Workshop(*SCOPE).to_json(*SCOPE),
        selected=None,
        i=SimpleNamespace(
            permissions=SimpleNamespace(view_channel=True),
            guild_id=71,
            user=SimpleNamespace(id=13),
            channel=SimpleNamespace(id=22),
            message=SimpleNamespace(flags=SimpleNamespace(ephemeral=True)),
            response=SimpleNamespace(is_done=lambda: False, send_modal=AsyncMock()),
            edit_original_response=AsyncMock(),
        ),
        edit=AsyncMock(),
        defer=AsyncMock(return_value=True),
        say=AsyncMock(),
        ai=AsyncMock(),
    )

    async def load(*scope):
        assert scope == SCOPE
        return SimpleNamespace(
            version=s.version,
            workshop=Workshop.from_json(*scope, s.raw),
            selected=s.selected,
        )

    async def save(roster):
        if s.version != roster.version:
            raise ValueError("Conflict")
        s.selected = roster.selected
        s.raw = roster.workshop.to_json(*SCOPE)
        roster.version += 1
        s.version = roster.version

    monkeypatch.setattr(panel, "safe_edit", s.edit)
    monkeypatch.setattr(panel, "safe_followup", s.say)
    monkeypatch.setattr(panel, "safe_defer", s.defer)
    monkeypatch.setattr(
        panel.command_routing, "feature_refusal", AsyncMock(return_value=None)
    )
    monkeypatch.setattr(panel, "load_roster", load)
    monkeypatch.setattr(panel, "save_roster", save)
    monkeypatch.setattr(panel.workshop_ai, "suggest", s.ai)
    await panel.open_workshop(s.i)
    s.home = s.i.edit_original_response.await_args.kwargs["view"]
    s.latest = lambda: s.edit.await_args.kwargs["view"]
    s.drafts = lambda: Workshop.from_json(*SCOPE, s.raw).drafts(*SCOPE)
    return s


async def press(view, world, op):
    button = next(item for item in view.children if getattr(item, "op", None) == op)
    await button.callback(world.i)


async def create(s, powers="", name="Mira", source=None):
    await press(source or s.home, s, "create")
    form = s.i.response.send_modal.await_args.args[0]
    for box, value in zip(
        form.inputs, [name, ORIGIN, "100 0 0 0", powers, "mage"], strict=True
    ):
        assert len(box.label) <= 45
        box._value = value
    await form.on_submit(s.i)
    return s.latest()


async def test_private_entry_even_from_public_launcher_and_private_followups(world):
    s = world
    s.i.message.flags.ephemeral = False
    await panel.open_workshop(s.i)
    s.defer.assert_awaited_with(s.i, ephemeral=True, thinking=True)
    s.edit.assert_not_awaited()
    await press(s.home, s, "create")
    s.i.response.send_modal.assert_not_awaited()
    assert s.say.await_args.kwargs["ephemeral"] is True


@pytest.mark.parametrize("who,where", [(99, 71), (13, 72)])
async def test_cross_member_or_server_modal_submit_is_denied(world, who, where):
    s = world
    await press(s.home, s, "create")
    modal = s.i.response.send_modal.await_args.args[0]
    for field, value in zip(
        modal.inputs, ["Echo", ORIGIN, "25 25 25 25", "", "mage"], strict=True
    ):
        field._value = value
    s.i.user.id = who
    s.i.guild_id = where
    await modal.on_submit(s.i)
    assert s.version == 0
    s.ai.assert_not_awaited()
    s.edit.assert_not_awaited()
    assert s.say.await_args.kwargs["ephemeral"]


async def test_create_extreme_review_confirm_retry_select_and_reuse(world):
    s = world
    view = await create(s)
    assert "Might 100 (+4)" in str(view.embed().to_dict())
    await press(view, s, "basic")
    reviewed = s.latest()
    assert s.drafts()[1].reviewed
    await press(reviewed, s, "confirm")
    assert s.selected == 1 and s.version == 3
    await press(reviewed, s, "confirm")
    assert s.version == 3 and "changed" in s.say.await_args.args[1]
    await press(s.latest(), s, "home")
    second = await create(s, name="Rain", source=s.latest())
    await press(second, s, "basic")
    await press(s.latest(), s, "confirm")
    assert s.selected == 2
    await press(s.latest(), s, "home")
    picker = next(c for c in s.latest().children if isinstance(c, panel.Picker))
    picker._values = ["1"]
    await picker.callback(s.i)
    await press(s.latest(), s, "select")
    assert s.selected == 1 and len(s.drafts()) == 2
    s.ai.assert_not_awaited()


async def test_ai_can_suggest_without_overwriting_then_review_latest(world):
    s = world
    view = await create(s, "phase telekinesis")
    assert "basic" not in [getattr(c, "op", None) for c in view.children]
    assert "AI checks" in str(view.embed().to_dict())

    async def suggest(req, **kw):
        assert await kw["permitted_and_consented"]()
        assert kw["channel_id"] == 22
        reply = dict(v=1, kind=req["kind"], revision=req["revision"], status="propose")
        if req["kind"] == "interview":
            assert req["text"] == "My bell moves iron."
            return dict(
                reply,
                message="Can it lift a chain?",
                data={"changes": {"reasoning": "My bell moves iron."}},
            )
        effects = [
            dict(op=op, source="innate", target="self") for op in req["draft"]["powers"]
        ]
        if req["revision"] == 1:
            return dict(
                reply,
                message="How do you lift it?",
                data=dict(verdict="revise", reasons=["Explain the bell."], effects=[]),
            )
        assert req["draft"]["reasoning"] == "My bell moves iron."
        assert "My bell moves iron." in req["history"]
        return dict(
            reply,
            message="Works.",
            data=dict(verdict="accept", reasons=[], effects=effects),
        )

    s.ai.side_effect = suggest
    await press(view, s, "review")
    assert not s.drafts()[1].reviewed and s.drafts()[1].reasons == (
        "Explain the bell.",
    )
    await press(s.latest(), s, "interview")
    question = s.i.response.send_modal.await_args.args[0]
    question.question._value = "My bell moves iron."
    await question.on_submit(s.i)
    assert s.drafts()[1].revision.concept.reasoning == ORIGIN
    # A fresh panel may be in a stricter channel. Keep the saved discussion
    # for the next moderated request, never reprint a previous AI suggestion.
    reopened = panel.Characters(s.i.user, SCOPE[0], await panel.load_roster(*SCOPE), 1)
    assert "My bell moves iron." not in str(reopened.embed().to_dict())
    assert all(getattr(item, "op", None) != "suggestion" for item in reopened.children)
    assert "Discussion saved" in str(reopened.embed().to_dict())
    await press(s.latest(), s, "suggestion")
    proposal = s.i.response.send_modal.await_args.args[0]
    for box in proposal.inputs:
        box._value = box.default
    await proposal.on_submit(s.i)
    await press(s.latest(), s, "review")
    await press(s.latest(), s, "confirm")
    assert s.selected == 1 and s.drafts()[1].revision.number == 2
    assert "Telekinesis" in str(s.latest().embed().to_dict())


async def test_unavailable_ai_and_late_reply_cannot_replace_draft(world):
    s = world
    view = await create(s, "phase")
    s.ai.return_value = {"status": "unavailable"}
    await press(view, s, "review")
    assert "unavailable" in s.say.await_args.args[1] and s.version == 1

    async def late(req, **kw):
        s.version += 1
        assert not await kw["permitted_and_consented"]()
        return dict(
            v=1,
            kind="review",
            revision=1,
            status="propose",
            message="Yes",
            data=dict(
                verdict="accept",
                reasons=[],
                effects=[dict(op="phase", target="self", source="innate")],
            ),
        )

    s.ai.side_effect = late
    await press(view, s, "review")
    assert "changed" in s.say.await_args.args[1] and not s.drafts()[1].reviewed


@pytest.mark.parametrize(
    "stats,powers",
    [
        ("101 0 0 0", ""),
        ("0.5 0 1 98", ""),
        ("25 25 25 25", "fire"),
        ("25 25 25 25", "phase phase"),
    ],
)
def test_bad_input(stats, powers):
    with pytest.raises(ValueError):
        panel._parse("Echo", ORIGIN, stats, powers, "mage")


def test_local_review_requires_powerless_current_owner_draft():
    ws = Workshop(*SCOPE)
    c, powers = panel._parse("Ghost", ORIGIN, "100 0 0 0", "phase", "mage")
    ws.edit(*SCOPE, 1, c, seen=0, powers=powers)
    with pytest.raises(ValueError):
        ws.review_basic(*SCOPE, 1, seen=1)
    with pytest.raises(PermissionError):
        ws.drafts(71, 99)
    with pytest.raises(ValueError):
        ws.confirm(*SCOPE, 1, seen=1)


async def test_bad_stats_retry_preserves_story_without_storing_it(world):
    s = world
    await press(s.home, s, "create")
    form = s.i.response.send_modal.await_args.args[0]
    values = ["Rune", ORIGIN, "101 0 0 0", "", "scout"]
    for field, value in zip(form.inputs, values, strict=True):
        field._value = value
    await form.on_submit(s.i)
    assert s.version == 0 and ORIGIN not in s.raw
    response = s.say.await_args.kwargs
    assert response["ephemeral"]
    await response["view"].correct.callback(s.i)
    retry = s.i.response.send_modal.await_args.args[0]
    assert [field.default for field in retry.inputs] == values


async def test_quota_feedback_is_private_and_does_not_spend_a_revision(world):
    s = world
    view = await create(s, "overload")
    s.ai.return_value = dict(
        status="unavailable", message="No Adventure AI texts left here."
    )
    await press(view, s, "review")
    assert s.version == 1
    assert s.say.await_args.kwargs["ephemeral"]
    assert "No Adventure AI texts" in s.say.await_args.args[1]


async def test_guild_disable_after_open_blocks_ai_and_review(world, monkeypatch):
    s = world
    view = await create(s)
    monkeypatch.setattr(
        panel.command_routing, "feature_refusal", AsyncMock(return_value="Disabled")
    )
    await press(view, s, "review")
    await press(view, s, "basic")
    s.ai.assert_not_awaited()
    assert s.version == 1
