"""PR 1 — Help/Games Actionability Contract.

Replaces the discoverability-only floor with an actionability invariant:
every visible game subsystem's Help/Games panel must contain at least
one button that starts a real action (modal, select, playable view).

Router-only panels (which only swap an embed in place with "type
``!command``" instructions) and empty ``discord.ui.View()`` returns are
no longer acceptable.

Classification categories (one per terminal button):

* ``action_modal``     — opens a :class:`discord.ui.Modal`
* ``action_new_view``  — spawns a new playable view (e.g. ``_RpsView``,
  ``BlackjackView``, ``DeathmatchPanelView``) via
  ``interaction.response.edit_message(view=<other>)``
* ``action_external``  — sends a new message, opens a select, or
  delegates to a follow-up flow
* ``navigation``       — Back/Overview/Cancel — moves inside the hub
  graph (allowed, skipped from the action-count requirement)
* ``read_only``        — Rules/Stats/Status/Leaderboard — informational
  surface (allowed alongside an action button)
* ``instruction_only`` — only swaps to a ``"type !command"`` embed
  (FAILS the contract)
* ``empty_view``       — ``build_help_menu_view`` returned a View with
  no buttons (FAILS)
* ``unknown``          — could not classify under the current stub

Strict targets: ``blackjack``, ``rps_tournament`` (display "Rock
Paper Scissors"), ``deathmatch``, ``mining``, ``counting``, ``chain`` —
plus ``fishing`` and ``creature``, homed under the Games hub by the
help-menu regrouping (PR #1290).

Fishing and Creature also exercise the primary game callback directly.

Owner/admin dangerous operations that must remain prefix-only should
be added to ``COMMAND_REFERENCE_ALLOWLIST`` with a one-line
justification.
"""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

_DISBOT = Path(__file__).parents[3] / "disbot"
if str(_DISBOT) not in sys.path:
    sys.path.insert(0, str(_DISBOT))


# ---------------------------------------------------------------------------
# Classification constants
# ---------------------------------------------------------------------------

ACTION_MODAL = "action_modal"
ACTION_NEW_VIEW = "action_new_view"
ACTION_EXTERNAL = "action_external"
NAVIGATION = "navigation"
READ_ONLY = "read_only"
INSTRUCTION_ONLY = "instruction_only"
EMPTY_VIEW = "empty_view"
UNKNOWN = "unknown"

ACTION_CLASSES = frozenset({ACTION_MODAL, ACTION_NEW_VIEW, ACTION_EXTERNAL})

# Labels signalling pure navigation inside the hub graph.
NAVIGATION_LABEL_TOKENS = (
    "back",
    "overview",
    "cancel",
    "close",
    "↩",
    "◀",
)

# Labels signalling a read-only diagnostic surface.
READ_ONLY_LABEL_TOKENS = (
    "rules",
    "help",
    "stats",
    "status",
    "leaderboard",
    "info",
)

# Owner/admin dangerous operations that may stay prefix-only — entries
# here intentionally bypass the actionability contract. Add a one-line
# justification per entry. Empty today; populated only when a real case
# arises.
COMMAND_REFERENCE_ALLOWLIST: dict[str, str] = {}


# ---------------------------------------------------------------------------
# Stub interaction
# ---------------------------------------------------------------------------


def _stub_interaction(user_id: int = 111, guild_id: int = 222) -> MagicMock:
    """A best-effort stand-in for :class:`discord.Interaction`.

    Mocks ``response.send_modal``/``edit_message``/``send_message`` and
    ``followup.send`` as :class:`AsyncMock` so the classifier can read
    ``await_count`` and ``call_args`` after the callback returns.
    """
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = SimpleNamespace(
        id=user_id,
        display_name="tester",
        display_avatar=SimpleNamespace(url="http://x"),
        guild_permissions=SimpleNamespace(administrator=True),
        mention="<@111>",
        bot=False,
    )
    interaction.guild = MagicMock()
    interaction.guild.id = guild_id
    interaction.guild_id = guild_id
    interaction.channel = MagicMock()
    interaction.channel.id = 333
    interaction.channel.mention = "#test"
    interaction.client = MagicMock()
    interaction.message = MagicMock(id=444)
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.send_modal = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------


def _label_matches(label: str, tokens: tuple[str, ...]) -> bool:
    lower = (label or "").lower()
    return any(token in lower for token in tokens)


def _embed_is_instruction_only(embed: discord.Embed | None) -> bool:
    """An embed is instruction-only when its visible text is dominated
    by typed-command examples (``!`` or ``/`` prefixed tokens) with no
    playable affordance signals.
    """
    if embed is None:
        return False
    parts: list[str] = []
    if embed.description:
        parts.append(embed.description)
    for f in embed.fields:
        parts.append(f.name or "")
        parts.append(f.value or "")
    if embed.footer and embed.footer.text:
        parts.append(embed.footer.text)
    text = "\n".join(parts)
    if "!" not in text and "/" not in text:
        return False
    affordance_signals = (
        "press ",
        "click ",
        "tap ",
        "pick ",
        "use the buttons",
        "use the menu",
        "your move",
        "your turn",
        "your hand",
        "your hp",
        "rock",
        "paper",
        "scissors",
        "accept",
        "decline",
    )
    lower = text.lower()
    if any(sig in lower for sig in affordance_signals):
        return False
    return True


async def _classify_button(button: discord.ui.Button, panel: discord.ui.View) -> str:
    """Classify a single button by running its callback against a stub
    interaction and inspecting the recorded calls.
    """
    label = button.label or ""
    custom_id = button.custom_id or ""
    if custom_id in COMMAND_REFERENCE_ALLOWLIST:
        return READ_ONLY
    if _label_matches(label, NAVIGATION_LABEL_TOKENS):
        return NAVIGATION

    interaction = _stub_interaction()
    try:
        await button.callback(interaction)  # type: ignore[misc]
    except Exception:
        # Callback raised — likely needs richer guild/db state. Fall
        # through to inspect whether any response method was *attempted*
        # before the failure.
        pass

    if interaction.response.send_modal.await_count > 0:
        return ACTION_MODAL
    if interaction.response.send_message.await_count > 0:
        return ACTION_EXTERNAL
    if interaction.followup.send.await_count > 0:
        return ACTION_EXTERNAL

    if interaction.response.edit_message.await_count > 0:
        args, kwargs = interaction.response.edit_message.call_args
        new_view = kwargs.get("view")
        new_embed = kwargs.get("embed")
        if new_view is not None and new_view is not panel:
            return ACTION_NEW_VIEW
        if _label_matches(label, READ_ONLY_LABEL_TOKENS):
            return READ_ONLY
        if _embed_is_instruction_only(new_embed):
            return INSTRUCTION_ONLY
        return UNKNOWN

    return UNKNOWN


async def classify_panel(panel: discord.ui.View) -> dict[str, str]:
    """Classify every :class:`discord.ui.Button` child of ``panel``."""
    result: dict[str, str] = {}
    for child in panel.children:
        if not isinstance(child, discord.ui.Button):
            continue
        key = child.custom_id or child.label or f"<unnamed:{id(child)}>"
        result[key] = await _classify_button(child, panel)
    return result


def _panel_has_action(classification: dict[str, str]) -> bool:
    return any(c in ACTION_CLASSES for c in classification.values())


def _punchlist(
    subsystem: str,
    embed: discord.Embed,
    view: discord.ui.View,
    cls: dict[str, str],
) -> str:
    button_count = sum(1 for c in view.children if isinstance(c, discord.ui.Button))
    return (
        f"Subsystem {subsystem!r} panel is not actionable.\n"
        f"  view type:       {type(view).__name__}\n"
        f"  buttons total:   {button_count}\n"
        f"  classifications: {cls}\n"
        f"  embed title:     {embed.title!r}\n"
        f"  fail reason:     no button classifies as action_*\n"
        f"  expected:        at least one button opens a modal, spawns "
        f"a new playable view, or sends a real action message."
    )


# ---------------------------------------------------------------------------
# Cog construction
# ---------------------------------------------------------------------------


@contextlib.contextmanager
def _panel_construction_patches(subsystem: str):
    """Context manager patching DB / external calls that some panels
    invoke during ``build_help_menu_view`` / ``build_embed``.

    The actionability contract is about button shape, not DB state, so
    we stub out reads with empty/default results so the panel can be
    constructed without a live pool.
    """
    patches: list = []
    if subsystem == "fishing":
        from utils.fishing import venue

        patches.extend(
            [
                patch("cogs.fishing_cog.fishing_workflow.get_energy", return_value=10),
                patch(
                    "cogs.fishing_cog.fishing_workflow.get_venue",
                    return_value=venue.profile_for("shore"),
                ),
            ]
        )
    if subsystem == "creature":
        patches.append(
            patch("cogs.creature_cog.load_progress", return_value=(0, 1, {}))
        )
    if subsystem == "chain":
        patches.append(
            patch(
                "cogs.chain_cog.db.get_all_chain_channels",
                new=AsyncMock(return_value=[]),
            )
        )
    if subsystem == "casino":
        # The Casino hub's "New Poker Table" button posts a public channel
        # message (launch_table → channel.send) before its ephemeral ack; stub
        # the launch so the classifier reaches the response action without a
        # live channel/bot.
        patches.append(
            patch(
                "views.casino.hub.poker_table.launch_table",
                new=AsyncMock(return_value=MagicMock()),
            )
        )
        patches.append(
            patch(
                "views.casino.hub.poker_table.get_table",
                new=MagicMock(return_value=None),
            )
        )
    if subsystem == "farm":
        from services.farm_workflow import FarmStatus
        from utils.farm import FarmState

        patches.append(
            patch(
                "views.farm.menu.farm_workflow.get_status",
                new=AsyncMock(
                    return_value=FarmStatus(
                        state=FarmState(1, 0, 0, 0),
                        eggs_gained=0,
                        elapsed_seconds=0,
                        at_capacity=False,
                    ),
                ),
            )
        )
        patches.append(
            patch(
                "views.farm.menu.db.get_coins",
                new=AsyncMock(return_value=0),
            )
        )
    with contextlib.ExitStack() as stack:
        for p in patches:
            stack.enter_context(p)
        yield


async def _build_panel_for(
    subsystem: str,
) -> tuple[discord.Embed, discord.ui.View]:
    """Instantiate the canonical cog for ``subsystem`` and call its
    ``build_help_menu_view``.
    """
    interaction = _stub_interaction()
    if subsystem == "blackjack":
        from cogs.blackjack_cog import BlackjackCog

        cog = BlackjackCog(MagicMock())
    elif subsystem in ("rps_tournament", "rps"):
        from cogs.rps_tournament_cog import RPSTournamentCog

        cog = RPSTournamentCog(MagicMock())
    elif subsystem in ("deathmatch", "dm"):
        from cogs.deathmatch_cog import Deathmatch

        cog = Deathmatch(MagicMock())
    elif subsystem == "mining":
        from cogs.mining_cog import MiningCog

        cog = MiningCog(MagicMock())
    elif subsystem == "counting":
        from cogs.counting_cog import CountingCog

        # Staff get the controls; a member only looks (test_member_panels).
        cog = CountingCog(MagicMock(is_owner=AsyncMock(return_value=True)))
        # Pre-seed a channel so the panel shows the active-channel
        # action buttons (Toggle, Reset, Disable) rather than only
        # the channel-select + refresh buttons.
        cog.count_data = {
            str(interaction.guild.id): {
                "channels": {
                    str(interaction.channel.id): {
                        "mode": "normal",
                        "current_count": 0,
                        "last_user": None,
                        "taking_turns": False,
                        "leaderboard": {},
                        "reset_on_wrong_count": False,
                        "step": 1,
                        "sequence_index": 0,
                    }
                }
            }
        }
    elif subsystem == "chain":
        from cogs.chain_cog import ChainCog

        cog = ChainCog(MagicMock())
    elif subsystem == "fishing":
        from cogs.fishing_cog import FishingCog

        cog = FishingCog(MagicMock())
    elif subsystem == "creature":
        from cogs.creature_cog import CreatureCog

        cog = CreatureCog(MagicMock())
    elif subsystem == "farm":
        from cogs.farm_cog import FarmCog

        cog = FarmCog(MagicMock())
    elif subsystem == "adventure":
        from cogs.adventure_cog import AdventureCog

        cog = AdventureCog(MagicMock())
    elif subsystem == "quiz":
        from cogs.quiz_cog import QuizCog
        from services.quiz.config import QuizPolicy

        cog = QuizCog(MagicMock())
        cog.policy = AsyncMock(return_value=QuizPolicy())
    elif subsystem == "casino":
        from cogs.casino_cog import CasinoCog

        cog = CasinoCog(MagicMock())
    else:
        raise NotImplementedError(
            f"No cog mapping for actionability target {subsystem!r}. "
            "Update _build_panel_for when adding a new Games child."
        )

    with _panel_construction_patches(subsystem):
        embed, view = await cog.build_help_menu_view(interaction)
    return embed, view


# ---------------------------------------------------------------------------
# Per-subsystem actionability tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "subsystem",
    [
        pytest.param("rps_tournament"),
        pytest.param("blackjack"),
        # Casino hub's "New Poker Table" button launches a multiplayer table
        # (a real action), so it is a strict target from day one.
        pytest.param("casino"),
        pytest.param("deathmatch"),
        pytest.param("mining"),
        pytest.param("counting"),
        pytest.param("chain"),
        pytest.param("farm"),
        # Quiz menu: Quick play · Choose · Challenge · With everybody.
        pytest.param("quiz"),
        # Adventure menu: New adventure · My adventures.
        pytest.param("adventure"),
        pytest.param("fishing"),
        pytest.param("creature"),
    ],
)
async def test_games_subsystem_panel_is_actionable(subsystem: str) -> None:
    embed, view = await _build_panel_for(subsystem)
    button_count = sum(1 for c in view.children if isinstance(c, discord.ui.Button))
    assert button_count > 0, (
        f"Subsystem {subsystem!r} returned a panel with zero Button "
        f"children — Help → Games → {subsystem} cannot reach any "
        "action."
    )
    if subsystem == "fishing":
        with patch(
            "views.fishing.menu.prepare_cast",
            return_value=(discord.Embed(), MagicMock()),
        ):
            cls = await classify_panel(view)
    else:
        cls = await classify_panel(view)
    assert _panel_has_action(cls), _punchlist(subsystem, embed, view, cls)


@pytest.mark.asyncio
async def test_help_cast_starts_the_minigame_in_place() -> None:
    _, panel = await _build_panel_for("fishing")
    interaction = _stub_interaction()
    cast = next(button for button in panel.children if button.label == "Cast")
    assert not cast.disabled
    embed, game = discord.Embed(), MagicMock()
    with patch(
        "views.fishing.menu.prepare_cast", return_value=(embed, game)
    ) as prepare:
        await cast.callback(interaction)
    prepare.assert_awaited_once_with(interaction.user.id, interaction.guild.id)
    interaction.response.edit_message.assert_awaited_once_with(embed=embed, view=game)
    game.start.assert_called_once_with(interaction)
    assert panel.is_finished()


@pytest.mark.asyncio
async def test_help_catch_shows_result_and_keeps_menu() -> None:
    from services.creature_workflow import CatchResult
    from utils.creatures import CREATURES

    _, panel = await _build_panel_for("creature")
    interaction = _stub_interaction()
    catch = next(button for button in panel.children if button.label == "Catch")
    assert not catch.disabled
    result = CatchResult(CREATURES[0], caught=True)
    with patch(
        "views.creature.menu.creature_workflow.catch", return_value=result
    ) as attempt:
        await catch.callback(interaction)
    attempt.assert_awaited_once_with(interaction.user.id, interaction.guild.id)
    interaction.response.edit_message.assert_awaited_once()
    shown = interaction.response.edit_message.await_args.kwargs
    assert shown["view"] is panel
    assert CREATURES[0].name in shown["embed"].description
    assert not panel.is_finished()


# ---------------------------------------------------------------------------
# Regression catches — specific known failures
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_blackjack_panel_solo_free_spawns_new_view() -> None:
    """PR 5 regression pin: Solo Free Play must spawn ``BlackjackView``
    (a new playable view) rather than swap an instruction embed in
    place.
    """
    from views.games import blackjack_panel

    panel = blackjack_panel.BlackjackPanelView(
        SimpleNamespace(id=111, display_name="tester")
    )
    btn = next(
        c
        for c in panel.children
        if isinstance(c, discord.ui.Button)
        and (c.custom_id or "").endswith(":solo_free")
    )
    klass = await _classify_button(btn, panel)
    assert klass in ACTION_CLASSES, (
        f"BlackjackPanelView 'Solo Free Play' button classifies as "
        f"{klass!r}; must be action_* — should spawn BlackjackView "
        "directly."
    )


@pytest.mark.asyncio
async def test_blackjack_panel_solo_bet_opens_preset_view() -> None:
    """PR 5 regression pin: Solo Bet must open the preset sub-view."""
    from views.games import blackjack_panel

    panel = blackjack_panel.BlackjackPanelView(
        SimpleNamespace(id=111, display_name="tester")
    )
    btn = next(
        c
        for c in panel.children
        if isinstance(c, discord.ui.Button)
        and (c.custom_id or "").endswith(":solo_bet")
    )
    klass = await _classify_button(btn, panel)
    assert klass in ACTION_CLASSES, (
        f"BlackjackPanelView 'Solo Bet' button classifies as {klass!r}; "
        "must be action_* — should open the bet preset sub-view."
    )


@pytest.mark.asyncio
async def test_rps_panel_quick_play_spawns_new_view() -> None:
    """PR 4 regression pin: Quick Play must spawn ``_RpsView`` (a new
    playable view) rather than swap an instruction embed in place.
    """
    from views.games import rps_panel

    panel = rps_panel.RPSPanelView(SimpleNamespace(id=111, display_name="tester"))
    btn = next(
        c
        for c in panel.children
        if isinstance(c, discord.ui.Button)
        and (c.custom_id or "").endswith(":quick_play")
    )
    klass = await _classify_button(btn, panel)
    assert klass in ACTION_CLASSES, (
        f"RPSPanelView 'Quick Play' button classifies as {klass!r}; "
        "must be action_* — should spawn _RpsView directly."
    )


@pytest.mark.asyncio
async def test_rps_panel_challenge_button_opens_new_view() -> None:
    """PR 4 regression pin: Challenge Player must open a sub-view
    (not just swap embeds).
    """
    from views.games import rps_panel

    panel = rps_panel.RPSPanelView(SimpleNamespace(id=111, display_name="tester"))
    btn = next(
        c
        for c in panel.children
        if isinstance(c, discord.ui.Button)
        and (c.custom_id or "").endswith(":challenge")
    )
    klass = await _classify_button(btn, panel)
    assert klass in ACTION_CLASSES, (
        f"RPSPanelView 'Challenge Player' button classifies as "
        f"{klass!r}; must be action_* — should open the UserSelect "
        "sub-view."
    )


@pytest.mark.asyncio
async def test_deathmatch_panel_is_not_empty_view() -> None:
    """PR 6 regression pin: ``Deathmatch.build_help_menu_view`` must
    return a view with actual buttons (no longer an empty
    ``discord.ui.View()``).
    """
    from cogs.deathmatch_cog import Deathmatch

    cog = Deathmatch(MagicMock())
    _embed, view = await cog.build_help_menu_view(_stub_interaction())
    has_buttons = any(isinstance(c, discord.ui.Button) for c in view.children)
    assert has_buttons, (
        "Deathmatch.build_help_menu_view returns an empty View "
        f"(type={type(view).__name__}); PR 6 expects DeathmatchPanelView "
        "with Fight Bot / Challenge Player / Rules buttons."
    )


@pytest.mark.asyncio
async def test_deathmatch_panel_fight_bot_spawns_new_view() -> None:
    """PR 6 regression pin: Fight Bot must spawn ``_BotDuelView``."""
    from services.fights.duel import Duelist
    from views.games import deathmatch_panel

    panel = deathmatch_panel.DeathmatchPanelView(
        SimpleNamespace(id=111, display_name="tester")
    )
    btn = next(
        c
        for c in panel.children
        if isinstance(c, discord.ui.Button)
        and (c.custom_id or "").endswith(":fight_bot")
    )
    # Fight Bot now reads the player's gear and skill points
    # before spawning the duel — stub that DB read so the classifier reaches
    # the view-spawn.
    with patch(
        "views.games.deathmatch_panel.character_service.duelist",
        AsyncMock(return_value=Duelist(111, "tester")),
    ):
        klass = await _classify_button(btn, panel)
    assert klass in ACTION_CLASSES, (
        f"DeathmatchPanelView 'Fight Bot' button classifies as "
        f"{klass!r}; must be action_* — should spawn _BotDuelView."
    )


# ---------------------------------------------------------------------------
# Coverage gate — the strict target list must mirror SUBSYSTEMS
# ---------------------------------------------------------------------------


def _games_subsystems_from_registry() -> set[str]:
    """All visible subsystems with ``parent_hub == "games"``."""
    from utils.subsystem_registry import SUBSYSTEMS

    return {
        name
        for name, meta in SUBSYSTEMS.items()
        if meta.get("parent_hub") == "games"
        and meta.get("visibility_mode") != "internal"
    }


def test_actionability_targets_match_registry_games_children() -> None:
    """The strict actionability target list must equal the set of
    visible Games-hub children in SUBSYSTEMS.

    If a new game is added without updating the parametrize list, the
    contract would silently skip it. This test is the alarm: it forces
    the new game into the test_games_subsystem_panel_is_actionable
    parameter list.
    """
    registry_games = _games_subsystems_from_registry()
    # M1 of the BTD6-top-level + AI-central-policy initiative
    # promoted BTD6 to its own top-level hub; it is no longer a
    # Games child. The actionability contract for BTD6 lives in
    # the BTD6 cog's own tests now.
    expected = {
        "blackjack",
        "casino",
        "rps_tournament",
        "deathmatch",
        "mining",
        "counting",
        "chain",
        # Idle chicken farm — actionable from day one (FarmMenuView).
        "farm",
        "quiz",
        "adventure",
        # Homed under Games by the help-menu regrouping (PR #1290); carried as
        # Both have primary gameplay callbacks.
        "fishing",
        "creature",
    }
    new_in_registry = registry_games - expected
    removed_from_registry = expected - registry_games
    assert not new_in_registry, (
        "New Games subsystems found that are not covered by the "
        f"actionability contract: {sorted(new_in_registry)}. Add them "
        "to test_games_subsystem_panel_is_actionable's parameter list."
    )
    assert not removed_from_registry, (
        "Games subsystems referenced by the actionability contract no "
        f"longer exist in SUBSYSTEMS: {sorted(removed_from_registry)}. "
        "Remove them from test_games_subsystem_panel_is_actionable."
    )
