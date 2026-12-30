"""The shared 📦 Role Packs bulk-create flow (views.roles._role_pack_flow).

CI-safe with no Discord gateway: the category step swaps to a role multiselect,
and committing creates one role per picked name through the audited
``ensure_role`` seam, then hands the new ids to the ``on_created`` hook.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from utils import role_packs
from views.roles import _role_pack_flow
from views.roles._role_pack_flow import RolePackView


def _interaction() -> SimpleNamespace:
    return SimpleNamespace(
        user=SimpleNamespace(
            id=42,
            guild_permissions=SimpleNamespace(manage_roles=True, administrator=False),
        ),
        response=SimpleNamespace(
            is_done=lambda: False,
            defer=AsyncMock(),
            edit_message=AsyncMock(),
            send_message=AsyncMock(),
        ),
        followup=SimpleNamespace(send=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


def _view(on_created=None) -> RolePackView:
    return RolePackView(
        SimpleNamespace(id=42),
        SimpleNamespace(id=1),
        on_created=on_created,
    )


@pytest.mark.asyncio
async def test_on_pack_swaps_to_role_multiselect() -> None:
    view = _view()
    interaction = _interaction()
    await view._on_pack(interaction, "pronouns")
    assert view._pack is role_packs.get_pack("pronouns")
    interaction.response.edit_message.assert_awaited_once()
    # The category select is gone; a multiselect now occupies the view.
    assert not any(
        isinstance(c, _role_pack_flow._PackCategorySelect) for c in view.children
    )


@pytest.mark.asyncio
async def test_commit_creates_each_role_and_runs_hook() -> None:
    on_created = AsyncMock()
    view = _view(on_created=on_created)
    view._pack = role_packs.get_pack("pronouns")
    interaction = _interaction()

    ids = iter([101, 102])
    ensure = AsyncMock(side_effect=lambda *a, **k: (next(ids), True, ""))
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await _role_pack_flow._commit_pack_roles(
            interaction,
            view,
            ["He/Him", "She/Her"],
        )

    assert ensure.await_count == 2
    # Names + appearance come straight from the catalogue spec.
    created_names = {c.kwargs["name"] for c in ensure.await_args_list}
    assert created_names == {"He/Him", "She/Her"}
    interaction.response.defer.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()
    on_created.assert_awaited_once()
    assert on_created.await_args.args[1] == [101, 102]


@pytest.mark.asyncio
async def test_commit_requires_manage_roles() -> None:
    view = _view()
    view._pack = role_packs.get_pack("pronouns")
    interaction = _interaction()
    interaction.user.guild_permissions = SimpleNamespace(
        manage_roles=False,
        administrator=False,
    )
    ensure = AsyncMock()
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await _role_pack_flow._commit_pack_roles(interaction, view, ["He/Him"])
    ensure.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_commit_with_no_names_is_a_noop() -> None:
    view = _view()
    view._pack = role_packs.get_pack("pronouns")
    interaction = _interaction()
    ensure = AsyncMock()
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await _role_pack_flow._commit_pack_roles(interaction, view, [])
    ensure.assert_not_awaited()
    interaction.response.send_message.assert_awaited_once()


# ---------------------------------------------------------------------------
# Custom bulk creation
# ---------------------------------------------------------------------------


def test_parse_role_names_splits_dedups_and_caps() -> None:
    raw = "Artist\nWriter, Gamer\n artist \n\nWriter"
    # newlines + commas split; case-insensitive dedup; first-seen order kept.
    assert _role_pack_flow._parse_role_names(raw) == ["Artist", "Writer", "Gamer"]
    # batch cap drops extras.
    many = ",".join(f"R{i}" for i in range(40))
    assert len(_role_pack_flow._parse_role_names(many, limit=25)) == 25
    assert _role_pack_flow._parse_role_names("   \n , ") == []


@pytest.mark.asyncio
async def test_custom_bulk_commit_applies_colour_and_runs_hook() -> None:
    import discord

    on_created = AsyncMock()
    flow = _view(on_created=on_created)
    bulk = _role_pack_flow._BulkColourView(flow, ["Artist", "Writer"])
    interaction = _interaction()

    ids = iter([201, 202])
    ensure = AsyncMock(side_effect=lambda *a, **k: (next(ids), True, ""))
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await _role_pack_flow._review_custom_roles(
            interaction,
            bulk,
            discord.Color(0x3498DB),
        )
        ensure.assert_not_awaited()
        review = interaction.response.edit_message.await_args.kwargs["view"]
        await review.confirm_btn.callback(interaction)
        await review.confirm_btn.callback(interaction)
        interaction.edit_original_response.assert_awaited_once()
        interaction.followup.send.assert_not_awaited()

    assert ensure.await_count == 2
    names = [c.kwargs["name"] for c in ensure.await_args_list]
    assert names == ["Artist", "Writer"]
    # The chosen preset colour is applied to every role in the batch.
    assert all(
        c.kwargs["color"] == discord.Color(0x3498DB) for c in ensure.await_args_list
    )
    on_created.assert_awaited_once()
    assert on_created.await_args.args[1] == [201, 202]


@pytest.mark.asyncio
async def test_custom_bulk_commit_no_colour_uses_default() -> None:
    import discord

    flow = _view()
    bulk = _role_pack_flow._BulkColourView(flow, ["Artist"])
    interaction = _interaction()
    ensure = AsyncMock(return_value=(301, True, ""))
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await _role_pack_flow._review_custom_roles(interaction, bulk, None)
        ensure.assert_not_awaited()
        review = interaction.response.edit_message.await_args.kwargs["view"]
        await review.confirm_btn.callback(interaction)
    assert ensure.await_args.kwargs["color"] == discord.Color.default()


@pytest.mark.asyncio
async def test_per_role_colour_walk_creates_each_with_its_colour() -> None:
    import discord

    on_created = AsyncMock()
    flow = _view(on_created=on_created)
    walker = _role_pack_flow._PerRoleColourView(flow, ["Artist", "Writer"])
    # The first step names the first role + its position in the walk.
    assert "Artist" in walker.prompt()
    assert "1/2" in walker.prompt()

    interaction = _interaction()
    ids = iter([401, 402])
    ensure = AsyncMock(side_effect=lambda *a, **k: (next(ids), True, ""))
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await walker._on_pick(interaction, "#e74c3c")  # Artist → red, advance
        assert walker.index == 1
        assert "Writer" in walker.prompt()
        await walker._on_pick(interaction, "")  # Writer → no colour, review
        ensure.assert_not_awaited()
        review = interaction.response.edit_message.await_args.kwargs["view"]
        await review.confirm_btn.callback(interaction)

    assert ensure.await_count == 2
    assert [c.kwargs["name"] for c in ensure.await_args_list] == ["Artist", "Writer"]
    colours = [c.kwargs["color"] for c in ensure.await_args_list]
    assert colours[0] == discord.Color(0xE74C3C)  # picked colour
    assert colours[1] == discord.Color.default()  # "no colour" → default
    on_created.assert_awaited_once()
    assert on_created.await_args.args[1] == [401, 402]


@pytest.mark.asyncio
async def test_pack_review_back_preserves_draft_and_invalidates_old_confirmation() -> (
    None
):
    hook = AsyncMock()
    flow = _view(hook)
    interaction = _interaction()
    await flow._on_pack(interaction, "pronouns")
    with patch("services.reaction_role_service.ensure_role") as ensure:
        await flow._on_roles(interaction, ["He/Him"])
        reply = interaction.response.edit_message.await_args.kwargs
        assert "He/Him" in reply["content"]
        review = reply["view"]
        await review.back_btn.callback(interaction)
        new = interaction.response.edit_message.await_args.kwargs["view"]
        assert new.on_created is hook
        assert new._pack is None
        await review.confirm_btn.callback(interaction)
        await new._on_pack(interaction, "pronouns")
        await new.back_btn.callback(interaction)
        await new._on_roles(interaction, ["She/Her"])
        assert interaction.response.edit_message.await_args.kwargs["view"]._pack is None
        ensure.assert_not_called()
        hook.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("permitted", [True, False])
async def test_pack_review_rechecks_authority_and_commits_once(permitted: bool) -> None:
    hook = AsyncMock()
    flow = _view(hook)
    interaction = _interaction()
    await flow._on_pack(interaction, "pronouns")
    ensure = AsyncMock(return_value=(123, False, ""))
    with patch("services.reaction_role_service.ensure_role", new=ensure):
        await flow._on_roles(interaction, ["He/Him"])
        ensure.assert_not_called()
        review = interaction.response.edit_message.await_args.kwargs["view"]
        with patch.object(_role_pack_flow, "_can_manage", return_value=permitted):
            await review.confirm_btn.callback(interaction)
            await review.confirm_btn.callback(interaction)
    assert interaction.response.edit_message.await_args.kwargs["view"] is None
    if permitted:
        ensure.assert_awaited_once()
        hook.assert_awaited_once_with(interaction, [123])
        assert (
            "Reused" in interaction.edit_original_response.await_args.kwargs["content"]
        )
    else:
        ensure.assert_not_called()
        hook.assert_not_called()
        assert (
            "Nothing changed"
            in interaction.response.edit_message.await_args.kwargs["content"]
        )


@pytest.mark.asyncio
async def test_custom_modal_replaces_pack_picker_and_cannot_replay() -> None:
    flow = _view()
    interaction = _interaction()
    modal = _role_pack_flow._CustomBulkModal(flow)
    modal.names_in._value = "Artist, Writer"
    await modal.on_submit(interaction)
    await modal.on_submit(interaction)
    interaction.response.send_message.assert_not_awaited()
    interaction.response.edit_message.assert_awaited_once()
    bulk = interaction.response.edit_message.await_args.kwargs["view"]
    assert bulk.names == ["Artist", "Writer"]
    assert flow.is_finished()


@pytest.mark.asyncio
@pytest.mark.parametrize("revoke_at", ["last_pick", "confirmation", "back"])
async def test_custom_colours_reject_stale_events_and_revoked_access(revoke_at) -> None:
    hook = AsyncMock()
    bulk = _role_pack_flow._BulkColourView(_view(hook), ["Artist", "Writer"])
    interaction = _interaction()
    with patch("services.reaction_role_service.ensure_role") as ensure:
        await bulk.per_role_btn.callback(interaction)
        walker = interaction.response.edit_message.await_args.kwargs["view"]
        await bulk.no_colour_btn.callback(interaction)
        interaction.response.edit_message.assert_awaited_once()
        stale = walker.children[0]
        await walker._on_pick(interaction, "#e74c3c")
        await stale.callback(interaction)
        assert walker.index == 1
        if revoke_at == "last_pick":
            interaction.user.guild_permissions.manage_roles = False
        await walker._on_pick(interaction, "")
        if revoke_at != "last_pick":
            reply = interaction.response.edit_message.await_args.kwargs
            assert "Artist" in reply["embed"].description
            assert "Writer" in reply["embed"].description
            review = reply["view"]
            if revoke_at == "back":
                await review.back_btn.callback(interaction)
            else:
                interaction.user.guild_permissions.manage_roles = False
            await review.confirm_btn.callback(interaction)
        result = interaction.response.edit_message.await_args.kwargs
        if revoke_at == "back":
            assert isinstance(result["view"], RolePackView)
        else:
            assert "Nothing changed" in result["content"]
            assert result["view"] is None
        assert result["embed"] is None
        ensure.assert_not_called()
        hook.assert_not_called()


@pytest.mark.asyncio
async def test_custom_review_labels_existing_roles_and_can_revise_one_colour():
    flow = _view()
    flow.guild.roles = [SimpleNamespace(name="Writer", id=92)]
    interaction = _interaction()
    bulk = _role_pack_flow._BulkColourView(flow, ["Artist", "Writer"])
    assert "Back to packs" in [getattr(c, "label", "") for c in bulk.children]
    await bulk.per_role_btn.callback(interaction)
    walker = interaction.response.edit_message.await_args.kwargs["view"]
    await walker._on_pick(interaction, "#3498db")
    await walker.previous_btn.callback(interaction)
    assert walker.index == 0
    await walker._on_pick(interaction, "#e74c3c")
    await walker._on_pick(interaction, "#3498db")
    reply = interaction.response.edit_message.await_args.kwargs
    lines = reply["embed"].description.splitlines()
    assert "Artist" in lines[0] and "Red" in lines[0] and "#e74c3c" in lines[0]
    assert "Writer" in lines[1] and "unchanged" in lines[1] and "Blue" not in lines[1]
    await reply["view"].back_btn.callback(interaction)
    assert isinstance(
        interaction.response.edit_message.await_args.kwargs["view"], RolePackView
    )


@pytest.mark.asyncio
async def test_custom_review_cannot_create_a_role_that_was_to_be_reused():
    flow = _view()
    flow.guild.roles = [SimpleNamespace(name="Writer", id=92)]
    interaction = _interaction()
    bulk = _role_pack_flow._BulkColourView(flow, ["Writer"])
    await bulk.no_colour_btn.callback(interaction)
    review = interaction.response.edit_message.await_args.kwargs["view"]
    flow.guild.roles.clear()
    with patch("services.reaction_role_service.ensure_role") as ensure:
        await review.confirm_btn.callback(interaction)
        ensure.assert_not_called()
    assert "changed" in interaction.response.edit_message.await_args.kwargs["content"]


@pytest.mark.asyncio
async def test_role_appearing_mid_batch_is_not_silently_adopted():
    flow = _view(AsyncMock())
    flow.guild.roles = []
    interaction = _interaction()
    bulk = _role_pack_flow._BulkColourView(flow, ["Writer", "Artist"])
    await bulk.no_colour_btn.callback(interaction)
    review = interaction.response.edit_message.await_args.kwargs["view"]

    async def create(*args, **kwargs):
        flow.guild.roles.append(SimpleNamespace(name="Artist", id=94))
        return 93, True, ""

    with patch("services.reaction_role_service.ensure_role", side_effect=create) as ensure:
        await review.confirm_btn.callback(interaction)
        ensure.assert_awaited_once()
    flow.on_created.assert_awaited_once_with(interaction, [93])
    assert "Artist" in interaction.edit_original_response.await_args.kwargs["content"]


@pytest.mark.asyncio
@pytest.mark.parametrize("names", [",".join(str(i) for i in range(26)), "x" * 101])
async def test_custom_modal_never_truncates_choices_silently(names):
    flow = _view()
    interaction = _interaction()
    modal = _role_pack_flow._CustomBulkModal(flow)
    modal.names_in._value = names
    await modal.on_submit(interaction)
    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]
    assert not flow.is_finished()


@pytest.mark.asyncio
async def test_pack_stops_when_cached_delegation_changes_mid_batch():
    flow = _view(AsyncMock())
    interaction = _interaction()
    current = _interaction().user
    flow.guild.get_member = lambda uid: current

    async def create(*args, **kwargs):
        current.guild_permissions.manage_roles = False
        return 93, True, ""

    with patch("services.reaction_role_service.ensure_role", side_effect=create) as ensure:
        await _role_pack_flow._create_roles(
            interaction, flow, [("Writer", None, False), ("Artist", None, False)],
            reason="test",
        )
        ensure.assert_awaited_once()
    assert "Manage Roles" in interaction.followup.send.await_args.args[0]
    flow.on_created.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_pack_keeps_confirmed_ids_after_lost_create_response():
    flow = _view(AsyncMock())
    flow.guild.roles = []
    interaction = _interaction()
    bulk = _role_pack_flow._BulkColourView(flow, ["Writer", "Artist"])
    await bulk.no_colour_btn.callback(interaction)
    review = interaction.response.edit_message.await_args.kwargs["view"]
    applied = SimpleNamespace(applied=[SimpleNamespace(target_id=93)])

    async def create(guild, request, *args, **kwargs):
        guild.roles.append(SimpleNamespace(name=request.name, id=92 + len(guild.roles) + 1))
        if request.name == "Artist":
            raise TimeoutError
        return applied

    with patch("services.role_lifecycle_service.RoleLifecycleService.apply", side_effect=create) as make:
        await review.confirm_btn.callback(interaction)
        assert make.await_count == 2
    flow.on_created.assert_awaited_once_with(interaction, [93])
    receipt = interaction.edit_original_response.await_args.kwargs["content"]
    assert "Created Writer" in receipt and "Artist: Creation not confirmed" in receipt


@pytest.mark.asyncio
@pytest.mark.parametrize("during", [True, False])
async def test_pack_never_picks_first_namesake(during):
    flow = _view(AsyncMock())
    flow.guild.roles = [SimpleNamespace(name="Writer", id=1)]
    other = SimpleNamespace(name="Writer", id=2)
    if not during:
        flow.guild.roles.append(other)
    interaction = _interaction()
    bulk = _role_pack_flow._BulkColourView(flow, ["Writer"])
    await bulk.no_colour_btn.callback(interaction)
    review = interaction.response.edit_message.await_args.kwargs["view"]
    if during:
        flow.guild.roles.append(other)
    await review.confirm_btn.callback(interaction)
    flow.on_created.assert_not_awaited()
    if during:
        assert "changed" in interaction.response.edit_message.await_args.kwargs["content"]
    else:
        assert "Several" in interaction.edit_original_response.await_args.kwargs["content"]
