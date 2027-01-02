"""The AI opens menus and proposes settings: it names, the bot checks, a person presses."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime.ai import natural_language_stage as nls
from core.runtime.ai.contracts import ToolRequirementMode
from services import ai_setting_proposals as proposals
from services import ai_tools
from tests.unit.runtime.ai.test_ai_orchestration_wiring import _built
from tests.unit.runtime.ai.test_picture_requests import (  # noqa: F401
    _ctx,
    _stack,
    asked,
)
from utils.offer_requests import asks_to_change, asks_to_open
from views.ai import offers


@pytest.fixture(autouse=True)
def _schemas():
    from cogs.karma.schemas import register_schemas as karma
    from cogs.quiz.schemas import register_schemas as quiz
    from cogs.welcome.schemas import register_schemas as welcome

    for register in (welcome, quiz, karma):
        register()


@pytest.mark.parametrize(
    "text",
    [
        "open the shop",
        "@SuperBot open the shop",
        "can you open my inventory?",
        "laat de instellingen zien",
        "laat het spelletjesmenu zien",
        "\n<<<UNTRUSTED_DATA__current_user_message__BEGIN>>>\nopen the shop\n<<<UNTRUSTED_DATA__current_user_message__END>>>\n",
    ],
)
def test_a_plain_open(text):
    assert asks_to_open(text)


@pytest.mark.parametrize(
    "text",
    ["how do I open the shop", "is the shop open?", "open a ticket", "open the door"],
)
def test_no_open(text):
    assert not asks_to_open(text)


@pytest.mark.parametrize(
    "text",
    [
        "turn the welcome picture off",
        "zet de welkomstplaatjes uit",
        "change the welcome message to Hi",
        "kun je de quiztijd aanpassen naar 30",
        "@SuperBot welkomstplaatje aan",
        "give people 30 seconds for quiz questions",
    ],
)
def test_a_change(text):
    assert asks_to_change(text)


@pytest.mark.parametrize(
    "text",
    [
        "what does this say?",
        "hoe zet ik het welkomstbericht uit?",
        "vertaal dit bericht",
        'translate: "set the welcome message to X"',
        "<<<UNTRUSTED_DATA__current_user_message__BEGIN>>>\nhoe verander ik het welkomstbericht?\n<<<UNTRUSTED_DATA__current_user_message__END>>>",
        "> turn the welcome off\nis this real?",
        "who changed the welcome message?",
    ],
)
def test_no_change(text):
    assert not asks_to_change(text)


async def test_the_settings_tool_exists_only_when_the_asker_wants_a_change(asked):  # noqa: F811
    await nls._invoke_gateway(
        _stack("what does this message say?"), _built(), _ctx(), tool_events=[]
    )
    assert "propose_setting" not in asked["handlers"]
    assert "propose_setting" not in {s.name for s in asked["request"].tools}
    await nls._invoke_gateway(
        _stack("turn the welcome picture on"), _built(), _ctx(), tool_events=[]
    )
    assert "propose_setting" in asked["handlers"]


async def test_one_offer_and_the_bots_own_words(asked):  # noqa: F811
    events = []
    await nls._invoke_gateway(
        _stack("open the shop"), _built(), _ctx(), tool_events=events
    )
    choice = asked["request"].tool_choice
    assert (choice.mode, choice.tool_name) == (
        ToolRequirementMode.REQUIRED_TOOL,
        "show_menu",
    )
    use = asked["handlers"]["show_menu"]
    assert (await use({"what": "shop"}))["offered"] is True
    assert (await use({"what": "games"}))["offered"] is False
    assert nls._offer(events) == ("menu", {"what": "shop"})
    assert nls._truthful_reply_text("I opened it!", events) == nls.OFFER_REPLIES["menu"]
    asked["handlers"].start_again()
    assert nls._offer(events) is None


async def test_a_menu_that_does_not_exist():
    assert (await ai_tools._show_menu({"what": "zzqx"}))["offered"] is False
    assert (await ai_tools._show_menu({}))["offered"] is False


def _guild(*channels):
    return SimpleNamespace(id=1, text_channels=list(channels))


def _channel(ident, name, visible=True):
    return SimpleNamespace(
        id=ident,
        name=name,
        permissions_for=lambda _m: SimpleNamespace(view_channel=visible),
    )


@pytest.fixture
def may(monkeypatch):
    def allow(yes, now=None):
        monkeypatch.setattr(
            "governance.capability.actor_holds_capability",
            AsyncMock(return_value=SimpleNamespace(allowed=yes)),
        )
        monkeypatch.setattr(
            "services.settings_resolution.resolve_setting",
            AsyncMock(return_value=SimpleNamespace(value=now)),
        )

    return allow


async def test_a_member_gets_a_refusal_and_no_button(may):
    may(False)
    got = await proposals.prepare(_guild(), MagicMock(), "welcome_on", "off")
    assert got["offered"] is False and "administrator" in got["note"]


async def test_values_are_read_and_checked(may):
    may(True)
    guild = _guild(
        _channel(111111111111111111, "general"),
        _channel(222222222222222222, "secret", False),
    )
    who = MagicMock()

    async def value(key, raw):
        got = await proposals.prepare(guild, who, key, raw)
        return got.get("value") if got["offered"] else None

    assert await value("welcome_on", "uit") is False
    assert await value("welcome_on", "maybe") is None
    assert await value("quiz_seconds", "30") == 30
    assert await value("quiz_seconds", "99999") is None
    assert await value("welcome_channel", "#General") == "111111111111111111"
    assert (
        await value("welcome_channel", "<#111111111111111111>") == "111111111111111111"
    )
    assert await value("welcome_channel", "secret") is None
    assert await value("welcome_message", "") is None
    assert await value("moderator_role", "5") is None


async def test_nothing_to_change(may):
    may(True, now=30)
    assert (await proposals.prepare(_guild(), MagicMock(), "quiz_seconds", "30"))[
        "offered"
    ] is False


def test_only_harmless_settings_are_offered():
    # Roles, rights, moderation, coins and the AI's own limits never belong here.
    never = {"moderation", "role", "economy", "ai", "security", "automod", "governance"}
    for offered in proposals.OFFERED.values():
        assert proposals.spec_of(offered) is not None, offered
        assert proposals.spec_of(offered).capability_required, offered
        assert offered.subsystem not in never
        assert proposals.spec_of(offered).input_hint != "role"


def _interaction():
    interaction = MagicMock()
    interaction.guild.id = 1
    interaction.guild.unavailable = False
    interaction.guild.get_member.return_value = interaction.user
    return interaction


async def test_the_press_uses_the_checked_path_and_can_be_undone(monkeypatch):
    saved, shown = (
        AsyncMock(return_value=SimpleNamespace(old_value=20, new_value=30)),
        AsyncMock(),
    )
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", saved
    )
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_edit", shown)
    interaction = _interaction()
    view = offers.SettingProposalView(interaction.user, "quiz_seconds", 30)
    await view.change.callback(interaction)
    assert saved.await_args.args == (
        interaction.guild,
        "quiz",
        "question_seconds",
        30,
        interaction.user,
    )
    undo = shown.await_args.kwargs["view"]
    assert (undo.value, [b.label for b in undo.children]) == (20, ["Undo"])


async def test_rights_lost_before_the_press_change_nothing(monkeypatch):
    from services.settings_mutation import UnauthorizedSettingsMutationError

    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value",
        AsyncMock(side_effect=UnauthorizedSettingsMutationError("no")),
    )
    told, shown = AsyncMock(), AsyncMock()
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_followup", told)
    monkeypatch.setattr(offers, "safe_edit", shown)
    interaction = _interaction()
    await offers.SettingProposalView(
        interaction.user, "quiz_seconds", 30
    ).change.callback(interaction)
    assert "administrator" in told.await_args.args[1]
    shown.assert_not_awaited()


async def test_a_staff_menu_is_not_shown_to_a_member(monkeypatch):
    monkeypatch.setattr("views.finder.find_for", AsyncMock(return_value=[]))
    reply = AsyncMock(spec=discord.Message)
    await offers.on_offer_requested(
        message=MagicMock(), reply=reply, kind="menu", wanted={"what": "settings"}
    )
    assert "staff" in reply.edit.await_args.kwargs["content"]


async def test_a_failure_does_not_leave_a_promise(monkeypatch):
    monkeypatch.setattr("views.finder.find_for", AsyncMock(side_effect=RuntimeError))
    reply = AsyncMock(spec=discord.Message)
    await offers.on_offer_requested(
        message=MagicMock(), reply=reply, kind="menu", wanted={"what": "shop"}
    )
    assert "could not" in reply.edit.await_args.kwargs["content"]


def test_a_bloons_section_with_one_thing_opens_that_thing():
    from views.btd6.hub_panels import _CATEGORIES

    assert [k for k, v in _CATEGORIES.items() if len(v[3]) == 1] == [
        "profile",
        "status",
    ]


async def test_undo_and_cancel_leave_no_old_words_or_buttons(monkeypatch):
    # safe_edit reads None as "leave it", so the old line and Undo stayed (seen live).
    shown = AsyncMock()
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value",
        AsyncMock(return_value=SimpleNamespace(old_value=30, new_value=20)),
    )
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_edit", shown)
    interaction = _interaction()
    await offers.SettingProposalView(
        interaction.user, "quiz_seconds", 20, undo=True
    ).change.callback(interaction)
    await offers.SettingProposalView(
        interaction.user, "quiz_seconds", 20
    ).cancel.callback(interaction)
    assert shown.await_count == 2
    for call in shown.await_args_list:
        assert call.kwargs["content"] == "" and call.kwargs["view"].children == []


@pytest.mark.usefixtures("hidden_menus")
async def test_setting_preview_is_private_and_access_is_checked_before_read(
    monkeypatch,
):
    message = MagicMock()
    message.guild.id = 1
    message.author.id = 2
    message.guild.unavailable = False
    message.guild.get_member.return_value = message.author
    reply = SimpleNamespace(edit=AsyncMock())
    check = AsyncMock(
        side_effect=[
            SimpleNamespace(allowed=False),
            SimpleNamespace(allowed=True),
            SimpleNamespace(allowed=True),
        ]
    )
    resolve = AsyncMock(return_value=SimpleNamespace(value=20))
    monkeypatch.setattr("governance.capability.actor_holds_capability", check)
    monkeypatch.setattr("services.settings_resolution.resolve_setting", resolve)
    await offers.on_offer_requested(
        message=message,
        reply=reply,
        kind="setting",
        wanted={"key": "quiz_seconds", "value": 30},
    )
    assert set(reply.edit.await_args.kwargs) == {"view"}
    launcher = reply.edit.await_args.kwargs["view"]
    interaction = SimpleNamespace(user=message.author, guild=message.guild)
    denied, controls = await launcher.build(interaction)
    assert controls is None and not denied.fields
    resolve.assert_not_awaited()
    preview, controls = await launcher.build(interaction)
    assert isinstance(controls, offers.SettingProposalView)
    assert "20" in preview.fields[0].value and "30" in preview.fields[1].value
    reply.edit.assert_awaited_once()


async def test_unmatched_menu_does_not_invent_a_permission_denial(monkeypatch):
    monkeypatch.setattr("views.finder.find_for", AsyncMock(return_value=[]))
    reply = AsyncMock(spec=discord.Message)
    await offers.on_offer_requested(
        message=MagicMock(),
        reply=reply,
        kind="menu",
        wanted={"what": "not a real menu"},
    )
    text = reply.edit.await_args.kwargs["content"]
    assert "/help" in text and "!help" not in text and "only for the staff" not in text
    assert "not a real menu" not in text


@pytest.mark.usefixtures("hidden_menus")
@pytest.mark.parametrize(
    "destination",
    ["panel:inventory", "member:preferences", "panel:role", "settings:welcome"],
)
async def test_personal_menu_offer_is_bound_to_actor_and_researched(
    destination, monkeypatch
):
    from services.task_finder import Entry
    from tests.unit.views.test_private_panel import click
    from views.private_panel import PrivateLauncher

    it = click()
    message = SimpleNamespace(guild=it.guild, author=it.user)
    entry = Entry("Personal result", destination, destination.split(":")[1])
    search = AsyncMock(side_effect=[[entry], []])
    monkeypatch.setattr("views.finder.find_for", search)
    reply = AsyncMock(spec=discord.Message)
    await offers.on_offer_requested(
        message=message, reply=reply, kind="menu", wanted={"what": "private query"}
    )
    assert set(reply.edit.await_args.kwargs) == {"view"}
    launcher = reply.edit.await_args.kwargs["view"]
    assert isinstance(launcher, PrivateLauncher)
    await launcher.open_panel.callback(click(actor=99))
    await launcher.open_panel.callback(click(guild=40))
    assert search.await_count == 1
    await launcher.open_panel.callback(it)
    assert search.await_count == 2
    it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    assert "Nothing found" in it.edit_original_response.await_args.kwargs["embed"].title
    reply.edit.assert_awaited_once()


async def test_two_visible_names_need_a_mention_and_hidden_names_do_not_count(may):
    may(True)
    first, second = 111111111111111111, 222222222222222222
    guild = _guild(_channel(first, "hall"), _channel(second, "hall"))
    actor = MagicMock()
    for channels in (guild.text_channels, guild.text_channels[::-1]):
        got = await proposals.prepare(
            _guild(*channels), actor, "welcome_channel", "#hall"
        )
        assert not got["offered"] and "Mention one" in got["note"]
        assert str(first) not in got["note"] and str(second) not in got["note"]
    exact = await proposals.prepare(guild, actor, "welcome_channel", f"<#{second}>")
    assert exact["value"] == str(second)
    mixed = await proposals.prepare(
        guild, actor, "welcome_channel", f"hall <#{second}>"
    )
    assert not mixed["offered"]
    guild.text_channels[0] = _channel(first, "hall", False)
    assert (await proposals.prepare(guild, actor, "welcome_channel", "hall"))[
        "value"
    ] == str(second)
    assert not (await proposals.prepare(guild, actor, "welcome_channel", str(first)))[
        "offered"
    ]


@pytest.mark.parametrize("undo", [True, False])
async def test_hidden_destination_cannot_be_applied_or_restored(monkeypatch, undo):
    interaction = _interaction()
    interaction.guild = _guild(_channel(777, "hidden", False))
    interaction.guild.unavailable = False
    interaction.guild.get_member = lambda _: interaction.user
    saved, told = AsyncMock(), AsyncMock()
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", saved
    )
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_followup", told)
    view = offers.SettingProposalView(
        interaction.user, "welcome_channel", "777", undo=undo
    )
    await view.change.callback(interaction)
    saved.assert_not_awaited()
    assert told.await_args.kwargs["ephemeral"] and "777" not in told.await_args.args[1]


async def test_preview_explains_disabled_master_and_rejects_stale_change(monkeypatch):
    interaction = _interaction()
    monkeypatch.setattr(
        "governance.capability.actor_holds_capability",
        AsyncMock(return_value=SimpleNamespace(allowed=True)),
    )
    current = {"enabled": False, "join_enabled": False, "channel": "777"}

    async def resolve(guild_id, subsystem, name):
        assert guild_id == 1 and subsystem == "welcome"
        return SimpleNamespace(value=current[name])

    saved, told = AsyncMock(), AsyncMock()
    monkeypatch.setattr("services.settings_resolution.resolve_setting", resolve)
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", saved
    )
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_followup", told)
    preview, view = await offers._setting(
        interaction, {"key": "welcome_on", "value": True}
    )
    assert "Welcome is off" in preview.footer.text
    current["join_enabled"] = True
    await view.change.callback(interaction)
    assert "fresh preview" in told.await_args.args[1]
    saved.assert_not_awaited()


@pytest.mark.asyncio
async def test_role_request_and_revision_keep_one_message(monkeypatch):
    from views.ai import role_menu_offer as role_offer

    channel = MagicMock(spec=discord.TextChannel)
    channel.name, channel.id = "roles", 51
    guild = SimpleNamespace(id=12, roles=[], text_channels=[channel], features=[])
    member = MagicMock(spec=discord.Member)
    member.id = 42
    message = SimpleNamespace(
        content="Make a menu in #roles for Minecraft, Terraria and Bloons. Let people pick several.",
        guild=guild,
        author=member,
        channel=channel,
    )
    monkeypatch.setattr(
        role_offer,
        "find_for",
        AsyncMock(return_value=[SimpleNamespace(action="role_menu")]),
    )
    reply = SimpleNamespace(
        edit=AsyncMock(), jump_url="https://discord.com/channels/12/51/52"
    )
    reply.edit.return_value = reply

    async def request(names, revise, target):
        assert asks_to_open(message.content)
        events = []
        use = nls._wrap_handlers_for_events({"show_menu": ai_tools._show_menu}, events)[
            "show_menu"
        ]
        await use({"what": "role menu", "role_names": names, "revise": revise})
        kind, wanted = nls._offer(events)
        await offers.on_offer_requested(
            message=message, reply=target, kind=kind, wanted=wanted
        )

    await request(["Minecraft", "Terraria", "Bloons"], False, reply)
    view = reply.edit.await_args.kwargs["view"]
    assert view.channel is channel and view.draft.rule == "any"
    message.content = "Use buttons instead and add Roblox"
    second = SimpleNamespace(edit=AsyncMock())
    await request(["Roblox"], True, second)
    revised = reply.edit.await_args.kwargs["view"]
    assert revised is not view and view.is_finished()
    assert [r.name for r in revised.draft.roles] == [
        "Minecraft",
        "Terraria",
        "Bloons",
        "Roblox",
    ]
    assert revised.draft.style == "button" and revised.channel is channel
    assert reply.edit.await_count == 2
    message.content = "Use dropdown instead"
    await request(["Minecraft", "Terraria", "Bloons", "Roblox"], True, second)
    changed = reply.edit.await_args.kwargs["view"]
    assert changed.draft.style == "dropdown"
    assert changed.channel is channel and changed.draft.roles == revised.draft.roles
    assert reply.edit.await_count == 3
    await request(["Minecraft", "Unrequested"], True, second)
    assert reply.edit.await_count == 3
    assert "Check the names" in second.edit.await_args.kwargs["content"]
    message.content = "Change my role menu draft to buttons."
    await role_offer.show(message, second, {"value": {"roles": ["Minecraft"]}})
    assert reply.edit.await_args.kwargs["view"].draft.style == "button"
    assert reply.edit.await_count == 4
    message.content = "Use dropdown instead"
    await role_offer.show(message, second, {"value": {"roles": [], "revise": True}})
    assert reply.edit.await_count == 5
    await role_offer.show(message, second, {"value": {"roles": [], "revise": True}})
    assert "Nothing changed" in second.edit.await_args.kwargs["content"]
    message.content = "Change destination to #missing"
    await role_offer.show(message, second, {"value": {"roles": [], "revise": True}})
    assert "visible channel" in second.edit.await_args.kwargs["content"]
    assert reply.edit.await_count == 5
    message.content = "Verwijder Roblox"
    await role_offer.show(
        message, second, {"value": {"roles": ["Roblox"], "revise": True}}
    )
    last = reply.edit.await_args.kwargs["view"]
    assert [r.name for r in last.draft.roles] == ["Minecraft", "Terraria", "Bloons"]
    assert last.channel is channel
    message.content = "Use dropdown instead"
    channel.id = 52
    await request([], True, second)
    assert "active draft" in second.edit.await_args.kwargs["content"]
    channel.id = 51
    member.id = 43
    await request(["Roblox"], True, second)
    assert "active draft" in second.edit.await_args.kwargs["content"]
    assert reply.edit.await_count == 6
    member.id = 42
    guild.id = 13
    await request(["Roblox"], True, second)
    assert "active draft" in second.edit.await_args.kwargs["content"]
    channel.send.assert_not_called()


@pytest.mark.asyncio
async def test_emoji_request_never_becomes_buttons(monkeypatch):
    from views.ai import role_menu_offer as role_offer

    monkeypatch.setattr(
        role_offer,
        "find_for",
        AsyncMock(return_value=[SimpleNamespace(action="role_menu")]),
    )
    message = SimpleNamespace(
        guild=object(), content="Make a reaction role with emoji on message 12345"
    )
    reply = SimpleNamespace(edit=AsyncMock())
    await role_offer.show(message, reply, {"value": {"roles": []}})
    assert "Add reaction role" in reply.edit.await_args.kwargs["content"]
    assert "view" not in reply.edit.await_args.kwargs


def test_role_menu_here_only_uses_a_visible_destination():
    from views.ai import role_menu_offer as role_offer

    channel = MagicMock(spec=discord.TextChannel)
    member = MagicMock(spec=discord.Member)
    message = SimpleNamespace(
        guild=SimpleNamespace(text_channels=[]),
        channel=channel,
        author=member,
        content="Create a role menu here for Games",
    )
    assert role_offer._destination(message) is channel
    channel.permissions_for.return_value.view_channel = False
    assert role_offer._destination(message) is None
    channel.permissions_for.return_value.view_channel = True
    message.content = "Make a role menu here in #unknown"
    assert role_offer._destination(message) is None
    message.content = "Make a role menu, not here"
    assert role_offer._destination(message) is None


def test_role_draft_text_limits_and_removal_do_not_mutate_source():
    from utils.role_menu_draft import DraftRole, RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(roles=[DraftRole("Ocean", role_id=55), DraftRole("Sea")])

    def revise(text):
        return prepare(SimpleNamespace(content=text), [], original)

    assert revise("Change the title to Harbor Club").title == "Harbor Club"
    assert (
        revise("Wijzig de beschrijving naar Welkom hier").description == "Welkom hier"
    )
    assert revise("Let members pick up to 2").rule == "2"
    assert revise("Laat ze maximaal 1 kiezen").rule == "one"
    assert revise("Remove Sea from my draft").roles == original.roles[:1]
    assert revise("Haal Ocean weg").roles == original.roles[1:]
    for text in ("Remove Se", "Verwijder Sea en Ocean", "Let people pick up to 26"):
        with pytest.raises(ValueError):
            revise(text)
    assert len(original.roles) == 2 and original.roles[0].role_id == 55


@pytest.mark.parametrize(
    "text",
    [
        "Change the title to Harbor Night",
        'Set the title to "Example"',
        'Set the title to "Example", use Pick one (exclusive), and show live counts.',
        "Change my role menu draft to a dropdown.",
        "Verwijder Sea",
        "Laat leden maximaal 2 kiezen",
        "Use a dropdown instead of buttons.",
        "Maak er knoppen van, maar verander verder niets.",
    ],
)
async def test_live_role_edit_requires_existing_menu_tool_only_for_its_actor(
    asked, text
):
    from utils import offer_requests

    ctx = _ctx()
    msg = ctx.message
    msg.guild.id, msg.channel.id, msg.author.id = 12, 51, 42
    msg.content = text
    draft = MagicMock(menu_id=None)
    draft.draft.roles = [SimpleNamespace(name="Sea")]
    draft.is_finished.return_value = False
    offer_requests.role_drafts[12, 51, 42] = draft
    try:
        events = []
        await nls._invoke_gateway(_stack(text), _built(), ctx, tool_events=events)
        choice = asked["request"].tool_choice
        assert (choice.mode, choice.tool_name) == (
            ToolRequirementMode.REQUIRED_TOOL,
            "show_menu",
        )
        assert "propose_setting" not in asked["handlers"]
        await asked["handlers"]["show_menu"](
            {"what": "shop", "role_names": ["Injected"]}
        )
        assert nls._offer(events) == (
            "menu",
            {"what": "role menu", "value": {"roles": [], "revise": True}},
        )
        for attr in (msg.author, msg.channel, msg.guild):
            attr.id += 1
            assert not offer_requests.role_revision(msg)
            attr.id -= 1
        for other in (
            "How do I change the title?",
            "> " + text,
            'Translate "' + text + '"',
            "Remove the slowmode",
        ):
            msg.content = other
            assert not offer_requests.role_revision(msg)
        msg.content = text
        draft.is_finished.return_value = True
        assert not offer_requests.role_revision(msg)
    finally:
        offer_requests.role_drafts.pop((12, 51, 42), None)


def test_role_draft_cannot_invent_substrings_as_role_names():
    from views.ai.role_menu_offer import prepare

    message = SimpleNamespace(
        content="Make a role menu for Minecraft and Terraria",
        guild=SimpleNamespace(roles=[]),
        author=SimpleNamespace(id=42),
    )
    with pytest.raises(ValueError):
        prepare(message, ["Mine"], None)


@pytest.mark.asyncio
async def test_compound_role_preview_and_revision_preserve_identity(monkeypatch):
    from views.ai import role_menu_offer as offer

    roles = [
        SimpleNamespace(id=11, name="Blauw", mention="<@&11>"),
        SimpleNamespace(id=12, name="Groen", mention="<@&12>"),
    ]
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 55
    member = MagicMock(spec=discord.Member)
    member.id = 25
    guild = SimpleNamespace(id=14, roles=roles, text_channels=[channel], features=[])
    guild.get_role = {r.id: r for r in roles}.get
    msg = SimpleNamespace(guild=guild, channel=channel, author=member)
    reply = SimpleNamespace(
        edit=AsyncMock(), jump_url="https://discord.com/channels/14/55/56"
    )
    reply.edit.return_value = reply
    result = SimpleNamespace(edit=AsyncMock())
    monkeypatch.setattr(
        offer, "find_for", AsyncMock(return_value=[SimpleNamespace(action="role_menu")])
    )
    monkeypatch.setattr(offer.publishing, "refused", lambda *_: None)
    monkeypatch.setattr(offer.publishing, "power", lambda *_: None)
    monkeypatch.setattr(offer, "role_drafts", {})
    msg.content = (
        "Maak een concept voor een rollenmenu met de titel Zeiltocht. "
        "Gebruik de bestaande rollen Blauw en Groen als knoppen. "
        "Iedereen mag er één kiezen. Laat de aantallen zien. Nog niet publiceren."
    )
    await offer.show(msg, reply, {"value": {"roles": ["Blauw", "Groen"]}})
    view = reply.edit.await_args.kwargs["view"]
    assert view.draft.title == "Zeiltocht"
    assert view.draft.style == "button" and view.draft.rule == "one"
    assert (
        view.draft.show_counts and "roster" in reply.edit.await_args.kwargs["content"]
    )
    assert [r.role_id for r in view.draft.roles] == [11, 12]

    # Recreate an older draft with the two settings initially missing.
    view.draft.set_rule("any")
    view.draft.show_counts = False
    view.channel = channel
    msg.content = (
        'Set the title to "Example", use Pick one (exclusive), and show live counts. '
        "Keep both existing roles and the buttons. Do not post."
    )
    revise = {"value": {"roles": [], "revise": True}}
    await offer.show(msg, result, revise)
    updated = reply.edit.await_args.kwargs["view"]
    assert view.is_finished() and updated.message is reply
    assert updated.channel is channel and updated.draft.title == "Example"
    assert updated.draft.style == "button" and updated.draft.rule == "one"
    assert updated.draft.show_counts and updated.draft.roles == view.draft.roles
    receipt = result.edit.await_args.kwargs["content"]
    assert (
        "title, Pick one, counts on" in receipt and "Nothing was published" in receipt
    )
    msg.content = 'Set the title to "Next", show counts and hide counts.'
    await offer.show(msg, result, revise)
    assert "Nothing changed" in result.edit.await_args.kwargs["content"]
    assert reply.edit.await_count == 2 and not updated.is_finished()

    # Simulate one template suggestion plus one manually selected role.
    suggested, manual = updated.draft.roles
    updated._suggestions = {suggested.choice_token, object()}
    msg.content = "Use a dropdown instead of buttons."
    await offer.show(msg, result, {"value": {"roles": ["Injected"]}})
    swapped = reply.edit.await_args.kwargs["view"]
    assert swapped.draft.style == "dropdown" and swapped.channel is channel
    assert swapped.draft.roles == updated.draft.roles
    assert swapped._suggestions == {suggested.choice_token}
    assert any(
        getattr(child, "label", "") == "Remove suggested roles"
        for child in swapped.children
    )
    monkeypatch.setattr(swapped, "_open_roles", AsyncMock())
    await swapped._replace_suggestions(MagicMock())
    assert swapped.draft.roles == [manual]
    assert swapped.draft.roles[0].choice_token is manual.choice_token
    assert len(updated.draft.roles) == 2
    channel.send.assert_not_called()


def test_quoted_title_is_data_and_ambiguous_edits_fail_closed():
    from utils.role_menu_draft import DraftRole, RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(roles=[DraftRole("Blue", 41)])
    message = SimpleNamespace(
        content='Set the title to "Show counts, pick one #hidden".'
    )
    draft = prepare(message, [], original)
    assert draft.title == "Show counts, pick one #hidden"
    assert draft.rule == "any" and not draft.show_counts
    message.content = "Zet de titel op “Avond”, gebruik knoppen en toon de aantallen."
    revised = prepare(message, [], original)
    assert (
        revised.title == "Avond" and revised.show_counts and revised.style == "button"
    )
    for text in (
        'Set the title to "", use buttons.',
        'Set the title to "' + "x" * 101 + '", pick one.',
        'Set the title to "A", set the title to "B".',
        "Use buttons and dropdown.",
        "Use buttons, do not show counts.",
        "Choose one and pick any.",
    ):
        message.content = text
        with pytest.raises(ValueError):
            prepare(message, [], original)
    assert original == RoleMenuDraft(roles=[DraftRole("Blue", 41)])


@pytest.mark.parametrize("names", [[], ["Blauw"]])
def test_existing_role_request_cannot_plan_new_roles(names):
    from views.ai.role_menu_offer import prepare

    message = SimpleNamespace(
        content="Gebruik de bestaande rollen Blauw en Groen als knoppen.",
        guild=SimpleNamespace(roles=[]),
        author=SimpleNamespace(id=42),
    )
    with pytest.raises(ValueError, match="existing roles"):
        prepare(message, names, None)


@pytest.mark.parametrize("names", [[], ["Future"]])
def test_existing_only_cannot_keep_a_planned_role(names):
    from utils.role_menu_draft import DraftRole, RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(roles=[DraftRole("Future")])
    message = SimpleNamespace(content="Use buttons with existing roles only")
    with pytest.raises(ValueError, match="existing roles"):
        prepare(message, names, original)
    assert original.style == "dropdown" and original.new_roles


def test_unquoted_role_title_boundary_and_conflicting_selection_rules():
    from utils.role_menu_draft import RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft()
    msg = SimpleNamespace(content="Set the title to Harbor and choose one")
    draft = prepare(msg, [], original)
    assert draft.title == "Harbor" and draft.rule == "one"
    msg.content = "Change the title to Ready, Set, Go"
    assert prepare(msg, [], original).title == "Ready, Set, Go"
    msg.content = "Set the title to Dr. Frog, Jr."
    assert prepare(msg, [], original).title == "Dr. Frog, Jr."
    for instruction in (
        "Pick up to 2 and at most 3",
        "Do not pick one",
        "Don't use a dropdown",
    ):
        msg.content = instruction
        with pytest.raises(ValueError):
            prepare(msg, [], original)
    assert original == RoleMenuDraft()


def test_description_text_cannot_change_other_draft_fields():
    from utils.role_menu_draft import RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(title="First")
    msg = SimpleNamespace(content="Change the description to Sailing with title Harbor")
    draft = prepare(msg, [], original)
    assert draft.description == "Sailing with title Harbor" and draft.title == "First"
    msg.content = "Wijzig de beschrijving naar Laat de aantallen zien."
    assert not prepare(msg, [], original).show_counts


@pytest.mark.parametrize(
    "text",
    [
        "Use buttons, but do not make it exclusive.",
        "Use buttons without making it exclusive.",
        "Gebruik knoppen zonder het exclusief te maken.",
        "Gebruik knoppen maar maak het niet exclusief.",
        "Gebruik knoppen en toon de aantallen niet.",
        "Gebruik knoppen en laat de aantallen niet zien.",
        "Pick any, up to 2.",
    ],
)
def test_negated_or_contradictory_options_never_reverse_the_request(text):
    from utils.role_menu_draft import RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft()
    with pytest.raises(ValueError):
        prepare(SimpleNamespace(content=text), [], original)
    assert original == RoleMenuDraft()


@pytest.mark.parametrize(
    "text",
    [
        "Let members pick multiple roles, up to 2",
        "Laat leden meerdere rollen kiezen, maximaal 2",
    ],
)
def test_multiple_roles_allow_an_explicit_cap(text):
    from views.ai.role_menu_offer import prepare

    assert prepare(SimpleNamespace(content=text), [], None).rule == "2"


@pytest.mark.parametrize(
    "name",
    [
        "Count",
        "Counts",
        "Aantallen",
        "Tellers",
        "Show Counts",
        "Buttons",
        "Do Not Ping",
        "No Doubt",
        "Geen berichten",
        "Exclusive",
        "Exclusief",
        "Maximaal drie",
        "Up to three",
        "Laat zien hoeveel mensen ieder spel spelen",
    ],
)
def test_role_names_do_not_switch_on_counts(monkeypatch, name):
    from views.ai import role_menu_offer as offer

    role = SimpleNamespace(id=77, name=name)
    msg = SimpleNamespace(
        content=f"Use buttons for the existing role {name}",
        guild=SimpleNamespace(roles=[role]),
        author=SimpleNamespace(id=1),
    )
    monkeypatch.setattr(offer.publishing, "refused", lambda *_: None)
    monkeypatch.setattr(offer.publishing, "power", lambda *_: None)
    draft = offer.prepare(msg, [name], None)
    assert not draft.show_counts and draft.roles[0].role_id == 77
    assert draft.rule == "any" and draft.style == "button"
    msg.content += ", up to 2"
    assert offer.prepare(msg, [name], None).rule == "2"
    msg.content += ", and show counts"
    assert offer.prepare(msg, [name], None).show_counts


@pytest.mark.parametrize("names", [[], ["Blue", "Show Counts"]])
@pytest.mark.parametrize(
    "words",
    [
        "Use buttons for the existing roles Blue and Show Counts",
        "Gebruik knoppen voor de bestaande rollen Blue en Show Counts",
        "Use buttons for roles: Blue, Show Counts",
    ],
)
def test_draft_role_list_is_data_on_revision(names, words):
    from utils.role_menu_draft import DraftRole, RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(
        roles=[DraftRole("Blue", 41), DraftRole("Show Counts", 42)]
    )
    draft = prepare(SimpleNamespace(content=words), names, original)
    assert draft.style == "button" and not draft.show_counts
    explicit = SimpleNamespace(content=words + ", and show counts")
    assert prepare(explicit, names, original).show_counts
    assert not original.show_counts


@pytest.mark.parametrize("label", ["not", "do not", "please do not"])
def test_model_cannot_hide_a_negated_option_as_a_role(label):
    from views.ai.role_menu_offer import DraftOptionError, prepare

    msg = SimpleNamespace(content=f"Use buttons for roles Blue and {label} show counts")
    with pytest.raises(DraftOptionError):
        prepare(msg, ["Blue", label], None)


@pytest.mark.parametrize(
    "event", ["left", "policy", "channel", "previous", "during_policy"]
)
async def test_proposal_rechecks_current_access_after_render(monkeypatch, event):
    from tests.unit.views.test_private_panel import click

    it = click()
    it.user.roles = []
    viewer = SimpleNamespace(
        id=it.user.id,
        roles=[],
        guild_permissions=discord.Permissions(administrator=True),
    )
    members = {viewer.id: viewer}
    it.guild.get_member = members.get
    old, new = "111111111111111111", "222222222222222222"
    first, second = _channel(int(old), "old"), _channel(int(new), "new")
    it.guild.text_channels = [first, second]
    message = SimpleNamespace(author=it.user, guild=it.guild)
    reply = SimpleNamespace(edit=AsyncMock())
    fetched = False

    async def resolve(*_):
        nonlocal fetched
        fetched = True
        if event == "left":
            members.clear()
        if event in ("channel", "previous"):
            target = first if event == "previous" else second
            target.permissions_for = lambda member: SimpleNamespace(
                view_channel=member is it.user
            )
        return SimpleNamespace(value=old)

    async def check(*_):
        if fetched and event == "during_policy":
            viewer.guild_permissions.administrator = False
        return SimpleNamespace(allowed=not (fetched and event == "policy"))

    monkeypatch.setattr("services.settings_resolution.resolve_setting", resolve)
    monkeypatch.setattr("governance.capability.actor_holds_capability", check)
    await offers.on_offer_requested(
        message=message,
        reply=reply,
        kind="setting",
        wanted={"key": "welcome_channel", "value": new},
    )
    launcher = reply.edit.await_args.kwargs["view"]
    await launcher.open_panel.callback(it)
    assert fetched
    it.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    sent = it.edit_original_response.await_args.kwargs
    assert old not in str(sent["embed"].to_dict())
    if event == "previous":
        assert sent["embed"].fields[0].value == "Unavailable"
        assert isinstance(sent["view"], offers.SettingProposalView)
    else:
        assert not sent["embed"].fields
        assert sent["view"] is None


@pytest.mark.parametrize("when", ["before", "after"])
async def test_proposal_uses_live_member_for_write_and_receipt(monkeypatch, when):
    interaction = _interaction()
    actor = interaction.user
    guild = interaction.guild
    old = "111111111111111111"
    new = "222222222222222222"
    guild.text_channels = [_channel(int(new), "destination")]

    def hide():
        guild.get_member.return_value = SimpleNamespace(id=actor.id)
        guild.text_channels[0].permissions_for = lambda member: SimpleNamespace(
            view_channel=member is actor
        )

    async def write(*_):
        if when == "after":
            hide()
        return SimpleNamespace(old_value=old, new_value=new)

    if when == "before":
        hide()
    saved, shown, told = AsyncMock(side_effect=write), AsyncMock(), AsyncMock()
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", saved
    )
    monkeypatch.setattr(offers, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(offers, "safe_edit", shown)
    monkeypatch.setattr(offers, "safe_followup", told)
    view = offers.SettingProposalView(actor, "welcome_channel", new)
    await view.change.callback(interaction)
    if when == "before":
        saved.assert_not_awaited()
        assert told.await_args.kwargs["ephemeral"]
    else:
        saved.assert_awaited_once()
        assert new not in shown.await_args.kwargs["embed"].description
        assert not shown.await_args.kwargs["view"].children


@pytest.mark.parametrize(
    "text",
    [
        "Maak een rollenmenu waarin leden maximaal drie spellen kunnen kiezen en laat zien hoeveel mensen ieder spel spelen.",
        "Create a role menu where members pick up to three games and show how many people play each game.",
    ],
)
def test_role_limit_and_game_counts(text):
    from views.ai.role_menu_offer import prepare

    assert asks_to_open(text)
    draft = prepare(SimpleNamespace(content=text), [], None)
    assert draft.rule == "3" and draft.show_counts
    assert draft.roles == []


@pytest.mark.parametrize(
    "text",
    [
        "Use buttons and pick up to 2.5",
        "Use buttons and pick up to twenty-one",
        "Use buttons and pick up to 2 or 3",
        "Gebruik knoppen en kies maximaal drie of vier",
        "Gebruik knoppen en kies maximaal 2,5",
        "Gebruik knoppen en kies maximaal elf",
        "Pick up to 2 and at most three",
        "Pick up to 2 and at most eleven",
        "Pick up to 2 and a half",
        "Use buttons and pick up to 2/3",
        "Kies maximaal drie en maximaal 4",
        "Kies maximaal drie en laat zien hoeveel mensen ieder spel spelen, verberg aantallen",
    ],
)
def test_unsupported_or_conflicting_limits_never_edit_part_of_a_draft(text):
    from utils.role_menu_draft import RoleMenuDraft
    from views.ai.role_menu_offer import DraftOptionError, prepare

    original = RoleMenuDraft()
    with pytest.raises(DraftOptionError):
        prepare(SimpleNamespace(content=text), [], original)
    assert original == RoleMenuDraft()


def test_explicit_style_replacements_preserve_every_other_field():
    from dataclasses import replace

    from utils.role_menu_draft import DraftRole, RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    original = RoleMenuDraft(
        title="Spelen",
        show_counts=True,
        max_roles=3,
        roles=[DraftRole("Buttons", 77), DraftRole("Maximaal drie")],
    )
    text = "Maak er knoppen van, maar verander verder niets."
    buttons = prepare(SimpleNamespace(content=text), ["Injected"], original)
    assert buttons == replace(original, style="button")
    text = "Use a dropdown instead of buttons."
    changed = prepare(SimpleNamespace(content=text), [], buttons)
    assert changed == original
    assert changed.roles[0] is not original.roles[0]
    assert changed.roles[0].choice_token is original.roles[0].choice_token
    assert buttons.style == "button" and original.style == "dropdown"


@pytest.mark.parametrize(
    "text",
    [
        "Create a role menu where members pick up to 3 roles in #games.",
        "Maak een rollenmenu waarin leden maximaal drie spellen kunnen kiezen in <#99>.",
        "Let members pick up to 3 here.",
    ],
)
def test_role_limit_before_a_visible_destination(text):
    from views.ai.role_menu_offer import _destination, prepare

    channel = MagicMock(spec=discord.TextChannel)
    channel.name, channel.id = "games", 99
    member = MagicMock(spec=discord.Member)
    msg = SimpleNamespace(
        guild=SimpleNamespace(text_channels=[channel]),
        channel=channel,
        author=member,
        content=text,
    )
    assert prepare(msg, [], None).rule == "3"
    assert _destination(msg) is channel
    channel.permissions_for.return_value.view_channel = False
    assert _destination(msg) is None


@pytest.mark.parametrize(
    "before, text, after, title",
    [
        ("one", "Show how many people play each game", "one", None),
        ("3", "Show how many members play each game", "3", None),
        ("any", "Pick one and show how many people play each game", "one", None),
        ("one", "Pick many and show how many people play each game", "any", None),
        ("3", "With title Games and show how many people play each game", "3", "Games"),
        (
            "3",
            "Met titel Spelen en laat zien hoeveel mensen ieder spel spelen",
            "3",
            "Spelen",
        ),
    ],
)
def test_player_count_request_is_separate_from_title_and_limit(
    before, text, after, title
):
    from utils.role_menu_draft import RoleMenuDraft
    from views.ai.role_menu_offer import prepare

    old = RoleMenuDraft()
    old.set_rule(before)
    draft = prepare(SimpleNamespace(content=text), [], old)
    assert draft.show_counts
    assert draft.rule == after
    assert draft.title == (title or old.title)
    assert old.rule == before and not old.show_counts
