"""Tests for the reaction-roles refinement views (owner direction, 2026-06-21).

CI-safe with no Discord gateway:

* ``_BindEmotesView`` binds **several emotes on one message, each to its own
  role**, walking the typed emotes in order.

The role-menu builder has its own tests in ``test_role_menu_builder.py``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from views.roles import reaction_panel


class _FakeRole:
    def __init__(self, rid: int, name: str = "Role") -> None:
        self.id = rid
        self.name = name

    def is_default(self) -> bool:
        return False


def _panel(roles: list[_FakeRole]) -> SimpleNamespace:
    guild = SimpleNamespace(id=1, roles=roles)
    ctx = SimpleNamespace(author=SimpleNamespace(id=42), guild=guild)
    return SimpleNamespace(ctx=ctx, _rerender=AsyncMock())


@pytest.mark.asyncio
async def test_bind_emotes_view_binds_each_emote_to_its_own_role() -> None:
    panel = _panel([_FakeRole(10, "A"), _FakeRole(20, "B")])
    with patch.object(reaction_panel, "can_bind", return_value=True):
        view = reaction_panel._BindEmotesView(panel, 555, ["💀", "❤️"])
    guild = panel.ctx.guild
    guild.unavailable = False
    guild.me = SimpleNamespace(id=9)
    panel.ctx.author.guild_permissions = discord.Permissions(manage_roles=True)
    guild.get_member = lambda uid: panel.ctx.author if uid == 42 else None
    # The first prompt names the first emote + its position in the run.
    assert "💀" in view.prompt()
    assert "1/2" in view.prompt()

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=42),
        client=SimpleNamespace(get_guild=lambda gid: guild),
        response=SimpleNamespace(edit_message=AsyncMock()),
        edit_original_response=AsyncMock(),
        guild_id=1,
        channel=MagicMock(spec=discord.TextChannel),  # Messageable → reaction-seeding is skipped
    )

    with (
        patch.object(reaction_panel, "_can_manage", return_value=True),
        patch.object(reaction_panel, "can_bind", return_value=True),
        patch.object(view, "_add_reactions", new=AsyncMock(return_value="")),
        patch("services.reaction_role_service.bind_emoji", new=AsyncMock()) as bind,
        patch.object(
            reaction_panel.resources,
            "resolve_role",
            side_effect=lambda guild, role_id: _FakeRole(role_id, f"R{role_id}"),
        ),
    ):
        await view._on_pick(interaction, 10)  # 💀 → role 10, advance
        assert view.index == 1
        assert "❤️" in view.prompt()
        await view._on_pick(interaction, 20)  # ❤️ → role 20, finish

    assert bind.await_count == 2
    assert bind.await_args_list[0].args == (1, 555, "💀", 10)
    assert bind.await_args_list[1].args == (1, 555, "❤️", 20)
    panel._rerender.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["new", "id", "emoji"])
@pytest.mark.parametrize("allowed,guild_id", [(False, 1), (True, 2)])
async def test_open_reaction_forms_recheck_access(kind, allowed, guild_id):
    panel = _panel([])
    modal = {
        "new": reaction_panel._NewMessageModal(panel),
        "id": reaction_panel._AddBindingModal(panel),
        "emoji": reaction_panel._EmotesModal(panel, 555),
    }[kind]
    interaction = MagicMock(guild_id=guild_id)
    interaction.response.send_message = AsyncMock()
    with patch.object(reaction_panel, "_can_manage", return_value=allowed):
        await modal.on_submit(interaction)
    interaction.channel.send.assert_not_called()
    interaction.response.send_message.assert_awaited_once()
    reply = interaction.response.send_message.await_args
    assert reply.kwargs["ephemeral"] and "Manage Roles" in reply.args[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["_do_remove", "_pick_mode", "_apply_mode"])
async def test_open_reaction_picker_refuses_after_revocation(action):
    interaction = MagicMock()
    interaction.response.send_message = AsyncMock()
    with (
        patch.object(reaction_panel, "_can_manage", return_value=False),
        patch("services.reaction_role_service.unbind_emoji") as remove,
        patch("services.reaction_role_service.set_message_mode") as change,
    ):
        await getattr(reaction_panel.ReactionRolesPanel, action)(_panel([]), interaction, ["555"])
    remove.assert_not_called()
    change.assert_not_called()
    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
async def test_new_post_suppresses_mentions_and_explains_next_step():
    modal = reaction_panel._NewMessageModal(_panel([_FakeRole(10)]))
    modal.text_in._value = "@everyone"
    modal.emoji_in._value = "🔥"
    interaction = MagicMock(guild_id=1)
    interaction.channel = MagicMock(spec=discord.TextChannel)
    interaction.channel.send = AsyncMock(return_value=SimpleNamespace(id=555))
    interaction.response.send_message = AsyncMock()
    with patch.object(reaction_panel, "_can_manage", return_value=True), patch.object(reaction_panel, "can_bind", return_value=True):
        await modal.on_submit(interaction)
    sent = interaction.channel.send.await_args.kwargs
    assert sent["allowed_mentions"].to_dict() == {"parse": []}
    receipt = interaction.response.send_message.await_args.kwargs
    assert receipt["ephemeral"] and "No roles linked yet" in receipt["content"]


@pytest.mark.asyncio
async def test_no_assignable_choices_does_not_post_a_message():
    modal = reaction_panel._NewMessageModal(_panel([_FakeRole(30)]))
    modal.emoji_in._value = "🔥"
    interaction = MagicMock(guild_id=1)
    interaction.response.send_message = AsyncMock()
    with patch.object(reaction_panel, "_can_manage", return_value=True), patch.object(reaction_panel, "can_bind", return_value=False):
        await modal.on_submit(interaction)
    interaction.channel.send.assert_not_called()
    reply = interaction.response.send_message.await_args
    assert "Create" in reply.args[0] and reply.kwargs["ephemeral"]


@pytest.mark.asyncio
async def test_unlinked_mode_can_only_be_cleared():
    from services import reaction_role_service as service

    panel = _panel([])
    panel._apply_mode = AsyncMock()
    panel._pick_mode = AsyncMock()
    interaction = MagicMock()
    interaction.user.id = 42
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    with (
        patch.object(reaction_panel, "_can_manage", return_value=True),
        patch.object(service, "list_bindings", AsyncMock(return_value=[])),
        patch.object(service, "list_message_modes", AsyncMock(return_value={555:"unique"})),
        patch.object(service, "clear_message_mode") as clear,
        patch.object(service, "set_message_mode") as change,
        patch.object(reaction_panel, "PaginatedSelectView") as picker,
    ):
        cls = reaction_panel.ReactionRolesPanel
        await cls.mode_btn(panel, interaction, None)
        assert [o.value for o in picker.call_args.args[1]] == ["555"]
        await cls._pick_mode(panel, interaction, ["555"])
        assert [o.value for o in picker.call_args.args[1]] == ["555:normal"]
        await cls._apply_mode(panel, interaction, ["555:verify"])
        change.assert_not_called()
        clear.assert_not_called()
        await cls._apply_mode(panel, interaction, ["555:normal"])
        clear.assert_awaited_once_with(guild_id=1, message_id=555, actor_id=42)


@pytest.mark.asyncio
async def test_unique_receipt_explains_how_to_switch_back() -> None:
    from services import reaction_role_service as service

    panel = _panel([])
    interaction = MagicMock()
    interaction.response.edit_message = AsyncMock()
    with (
        patch.object(reaction_panel, "_can_manage", return_value=True),
        patch.object(
            service, "list_bindings", AsyncMock(return_value=[{"message_id": 555}])
        ),
        patch.object(service, "set_message_mode") as change,
    ):
        await reaction_panel.ReactionRolesPanel._apply_mode(
            panel, interaction, ["555:unique"]
        )
    change.assert_awaited_once()
    reply = interaction.response.edit_message.await_args.kwargs
    assert "stay highlighted" in reply["content"]
    assert "remove the old reaction and add it again" in reply["content"]
    assert reply["view"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "change",
    ["actor_left", "rejoin", "permission", "staff", "hierarchy", "replaced", "reconnect", "expired", "same"],
)
async def test_picker_rechecks_live_actor_and_role_after_fetch(monkeypatch, change):
    panel = _panel([])
    guild = panel.ctx.guild
    guild.unavailable = False
    guild.owner_id = 99
    guild.me = SimpleNamespace(
        top_role=SimpleNamespace(position=8),
        guild_permissions=discord.Permissions(manage_roles=True),
    )

    def member():
        actor = MagicMock(spec=discord.Member, id=42)
        actor.guild = guild
        actor.joined_at = 1
        actor.guild_permissions = discord.Permissions(manage_roles=True)
        actor.top_role = SimpleNamespace(position=5)
        return actor

    def choice(rid=10):
        role = _FakeRole(rid, "Games")
        role.guild = guild
        role.position = 2
        role.permissions = discord.Permissions.none()
        return role

    old, live = member(), member()
    panel.ctx.author = old
    guild.roles = [choice()]
    guild.get_role = lambda rid: next((r for r in guild.roles if r.id == rid), None)
    guild.get_member = lambda uid: old
    client = SimpleNamespace(get_guild=lambda gid: guild)
    channel = MagicMock(spec=discord.TextChannel)
    response = SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock())
    interaction = SimpleNamespace(
        user=old, guild_id=1, channel=channel, response=response, client=client,
    )
    monkeypatch.setattr(reaction_panel, "attach_role_select", lambda *a, **k: None)
    view = reaction_panel._BindEmotesView(panel, 555, ["⭐", "🎮"])

    async def fetch(mid):
        guild.get_member = lambda uid: None if change == "actor_left" else live
        guild.roles = [choice(11 if change == "replaced" else 10)]
        if change == "rejoin":
            live.joined_at = 2
        elif change == "permission":
            live.guild_permissions.manage_roles = False
        elif change == "staff":
            guild.roles[0].permissions.manage_messages = True
        elif change == "hierarchy":
            live.top_role.position = 1
        elif change == "reconnect":
            client.get_guild = lambda gid: SimpleNamespace(id=guild.id)
        elif change == "expired":
            view.stop()

    channel.fetch_message = AsyncMock(side_effect=fetch)
    with patch("services.reaction_role_service.bind_emoji", new=AsyncMock()) as bind:
        await view._on_pick(interaction, 10)
    channel.fetch_message.assert_awaited_once_with(555)
    assert not view._binding
    if change == "same":
        bind.assert_awaited_once_with(1, 555, "⭐", 10, actor_id=42)
        assert view.index == 1 and view.bound == [("⭐", "Games")]
        response.edit_message.assert_awaited_once()
        response.send_message.assert_not_awaited()
    else:
        bind.assert_not_awaited()
        assert view.index == 0 and not view.bound
        assert response.send_message.await_args.kwargs["ephemeral"] is True
        response.edit_message.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("removed", [True, False])
async def test_unlink_retains_message_emoji_and_role_from_the_private_picker(removed):
    panel = _panel([])
    panel._do_remove = reaction_panel.ReactionRolesPanel._do_remove.__get__(panel)
    emoji = "<a:wave:123456789012345678>"
    rows = [
        {"message_id": 555, "emoji": emoji, "role_id": 42},
        {"message_id": 556, "emoji": emoji, "role_id": 43},
    ]
    interaction = MagicMock(guild_id=1)
    interaction.user = panel.ctx.author
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    with (
        patch.object(reaction_panel, "_can_manage", return_value=True),
        patch.object(reaction_panel.resources, "resolve_role", return_value=_FakeRole(42)),
        patch("services.reaction_role_service.list_bindings", return_value=rows),
        patch("services.reaction_role_service.unbind_emoji", return_value=removed) as unlink,
        patch.object(reaction_panel, "PaginatedSelectView") as picker,
    ):
        await reaction_panel.ReactionRolesPanel.remove_btn(panel, interaction, None)
        assert interaction.response.send_message.await_args.kwargs["ephemeral"]
        _, choices, choose = picker.call_args.args
        assert [c.description for c in choices] == [
            "Message ID: 555 · Role ID: 42",
            "Message ID: 556 · Role ID: 43",
        ]
        rows[1]["role_id"] = 44
        await choose(interaction, ["bogus"])
        unlink.assert_not_awaited()
        await choose(interaction, [choices[1].value])
        unlink.assert_awaited_once_with(1, 556, emoji, actor_id=42, expected_role_id=43)
        receipt = interaction.response.edit_message.await_args.kwargs
        assert ("Unlinked" if removed else "Nothing was removed") in receipt["content"]
        assert receipt["view"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("allowed,guild_id", [(False, 1), (True, 2)])
async def test_unlink_checks_permission_and_server_again_on_pick(allowed, guild_id):
    panel = _panel([])
    panel._do_remove = reaction_panel.ReactionRolesPanel._do_remove.__get__(panel)
    rows = [{"message_id": 555, "emoji": "🎮", "role_id": 42}]
    opening = MagicMock(guild_id=1)
    opening.response.send_message = AsyncMock()
    pick = MagicMock(guild_id=guild_id)
    pick.response.send_message = AsyncMock()
    with (
        patch.object(reaction_panel, "_can_manage", side_effect=[True, allowed]),
        patch.object(reaction_panel.resources, "resolve_role", return_value=_FakeRole(42)),
        patch("services.reaction_role_service.list_bindings", return_value=rows),
        patch("services.reaction_role_service.unbind_emoji") as unlink,
        patch.object(reaction_panel, "PaginatedSelectView") as picker,
    ):
        await reaction_panel.ReactionRolesPanel.remove_btn(panel, opening, None)
        _, choices, choose = picker.call_args.args
        await choose(pick, [choices[0].value])
        unlink.assert_not_awaited()
        panel._rerender.assert_not_awaited()
        assert pick.response.send_message.await_args.kwargs["ephemeral"]
