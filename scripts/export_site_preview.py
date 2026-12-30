#!/usr/bin/env python3.10
"""Record what the bot really answers, for the website's preview and demo server.

The public site shows a small Discord-like chat, and the control panel has a demo
server to look around in. Both must show the bot as it is, so nothing here is typed
over by hand: this script runs the bot's own reply builders, picture renderers and
control API with made-up members and no Discord, database, network or AI.

Writes::

    botsite/data/preview.json          the chat scenes
    botsite/site/v2/img/*              the pictures in them
    dashboard/data/demo.json           the demo server, as the control API answers it

Run it again after changing one of those replies::

    python3.10 scripts/export_site_preview.py

``tests/unit/scripts/test_export_site_preview.py`` fails when the committed files no
longer match the bot. Unlike ``export_dashboard_data.py`` this one imports ``disbot``;
the two websites still never do.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PREVIEW_JSON = REPO_ROOT / "botsite" / "data" / "preview.json"
IMAGE_DIR = REPO_ROOT / "botsite" / "site" / "v2" / "img"
DEMO_JSON = REPO_ROOT / "dashboard" / "data" / "demo.json"

SERVER = "Treehouse"
GUILD_ID = 1
YOU, ROBIN, SAM = 101, 102, 103
NAMES = {YOU: "you", ROBIN: "Robin", SAM: "Sam"}


def _use_bot() -> None:
    """Make ``disbot`` importable; its config wants a token to exist, never uses it."""
    os.environ.setdefault("DISCORD_BOT_TOKEN_PRODUCTION", "not-a-token")
    path = str(REPO_ROOT / "disbot")
    if path not in sys.path:
        sys.path.insert(0, path)


# --- turning a Discord message into something a web page can draw ------------


def _plain(text: str | None) -> str:
    """Names for mention codes and words for time codes; Discord does the same."""
    out = str(text or "").replace("\u200b", "")
    out = re.sub(r"<@!?(\d+)>", lambda m: "@" + NAMES.get(int(m[1]), "member"), out)
    out = re.sub(r"<t:\d+:R>", "in 2 hours", out)
    return re.sub(r" ?\(<t:\d+:\w>\)", "", out)


def _embed(embed: Any, image: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "color": f"#{embed.color.value:06x}" if embed.color else "#5865f2",
        "title": _plain(embed.title),
        "text": _plain(embed.description),
        "fields": [
            {"name": _plain(f.name), "value": _plain(f.value), "inline": bool(f.inline)}
            for f in embed.fields
        ],
        "footer": _plain(embed.footer.text),
    }
    if image:
        out["image"] = image
    return {k: v for k, v in out.items() if v}


def _buttons(view: Any, goes_to: dict[str, str]) -> list[dict[str, str]]:
    """The view's own buttons; the ones in ``goes_to`` work in the preview."""
    return [
        {
            "label": " ".join(filter(None, [str(b.emoji or ""), b.label or ""])),
            "style": b.style.name,
            "next": goes_to.get(b.label or "", ""),
        }
        for b in view.children
        if getattr(b, "label", None) and not b.disabled
    ]


def _member(user_id: int, name: str) -> Any:
    guild = SimpleNamespace(id=GUILD_ID, name=SERVER)
    return SimpleNamespace(
        id=user_id,
        display_name=name,
        mention=f"<@{user_id}>",
        guild=guild,
        display_avatar=SimpleNamespace(url="https://example.invalid/avatar.png"),
    )


# --- the scenes --------------------------------------------------------------


async def _rank(images: dict[str, bytes]) -> dict[str, Any]:
    from services import xp_helpers

    data = xp_helpers.RankCardData(
        display_name="Robin",
        avatar_url="https://example.invalid/avatar.png",
        xp_rank=3,
        co_rank=5,
        level=12,
        total_xp=9480,
        messages=1312,
        earned="2,750 earned",
        current=640,
        needed=1100,
    )
    member = _member(ROBIN, "Robin")
    with (
        patch.object(xp_helpers, "build_rank_card_data", AsyncMock(return_value=data)),
        patch.object(xp_helpers, "fetch_avatar_png", AsyncMock(return_value=None)),
    ):
        embed, card = await xp_helpers.build_rank_response(member, member.guild, "both")
    images["rank.png"] = card.fp.read()
    shown = _embed(embed, "rank.png")
    shown["alt"] = card.description
    return {"start": {"embed": shown}}


async def _welcome(images: dict[str, bytes]) -> dict[str, Any]:
    from services import welcome_config, welcome_service

    member = _member(ROBIN, "Robin")
    policy = SimpleNamespace(join_message=welcome_config.DEFAULT_JOIN_MESSAGE)
    embed = welcome_service.format_join_embed(member, policy, 128)
    card = welcome_service.render_join_card(member, 128)
    images["welcome.jpg"] = card.fp.read()
    shown = _embed(embed, "welcome.jpg")
    shown["alt"] = f"Welcome card for Robin, member 128 of {SERVER}"
    return {"start": {"embed": shown}}


async def _warn(_images: dict[str, bytes]) -> dict[str, Any]:
    from services.moderation_helpers import render_warn_outcome_lines
    from services.moderation_service import WarnOutcome

    def said(outcome: Any) -> str:
        lines = render_warn_outcome_lines(f"<@{SAM}>", "posting ads", outcome)
        return _plain("\n".join(lines))

    last = WarnOutcome(3, 3, True, "timeout", 10)
    return {
        "start": {
            "text": said(WarnOutcome(1, 3)),
            "buttons": [
                {"label": "Warn Sam twice more", "style": "try", "next": "limit"},
            ],
        },
        "limit": {"text": said(WarnOutcome(2, 3)) + "\n" + said(last)},
    }


async def _help(_images: dict[str, bytes]) -> dict[str, Any]:
    from cogs.help_cog import build_categories_overview_embed

    return {"start": {"embed": _embed(build_categories_overview_embed("user"))}}


async def _blackjack(_images: dict[str, bytes]) -> dict[str, Any]:
    from services.blackjack_state import _Game
    from views.blackjack import solo_view
    from views.blackjack.embeds import _game_embed

    shown: list[Any] = []

    async def edit(_interaction: Any, *, embed: Any, view: Any = None) -> bool:
        shown.append((embed, view))
        return True

    you = SimpleNamespace(user=SimpleNamespace(id=YOU), message=None)

    def deal() -> Any:
        game = _Game(YOU, GUILD_ID, 50)
        game.player, game.dealer = ["8 ♠", "5 ♥"], ["10 ♦", "7 ♣"]
        game.deck = ["K ♣", "9 ♦", "7 ♥"]  # drawn from the end: a 7 makes 20
        return solo_view.BlackjackView(game)

    async def settle(_game: Any, gain: int, _reason: str) -> int:
        return 750 + gain

    with (
        patch.object(solo_view, "safe_edit", edit),
        patch.object(solo_view, "safe_defer", AsyncMock(return_value=True)),
        patch.object(solo_view, "_save_game_state", AsyncMock()),
        patch.object(solo_view, "_clear_solo_game", AsyncMock()),
        patch.object(solo_view, "settle_solo_hand", settle),
    ):
        view = deal()
        start = {
            "embed": _embed(_game_embed(view.game)),
            "buttons": _buttons(view, {"Hit": "hit", "Stand": "stand"}),
        }
        await view.stand_btn.callback(you)
        stand = shown[-1]
        view = deal()
        await view.hit_btn.callback(you)
        hit = _game_embed(view.game)
        after_hit = _buttons(view, {"Hit": "bust", "Stand": "win"})
        await view.stand_btn.callback(you)
        win = shown[-1]
        view = deal()
        await view.hit_btn.callback(you)
        await view.hit_btn.callback(you)
        bust = shown[-1]
    again = [{"label": "🔁 Play again", "style": "secondary", "next": "start"}]
    return {
        "start": start,
        "hit": {"embed": _embed(hit), "buttons": after_hit},
        "stand": {"embed": _embed(stand[0]), "buttons": again},
        "win": {"embed": _embed(win[0]), "buttons": again},
        "bust": {"embed": _embed(bust[0]), "buttons": again},
    }


async def _fish(_images: dict[str, bytes]) -> dict[str, Any]:
    from services import fishing_workflow as workflow
    from utils.fishing.fish import Catch, species_for_venue
    from views.fishing import cast_view

    shore = species_for_venue("shore")
    catch = Catch(shore[3], 1.4)
    begun = workflow.CastStart(
        ok=True,
        cast=workflow.Cast(catch=catch, level_before=4),
        energy_current=9,
    )
    said: list[Any] = []

    async def edit(_interaction: Any, *, embed: Any, view: Any = None) -> bool:
        said.append(embed)
        return True

    with (
        patch.object(cast_view, "safe_edit", edit),
        patch.object(workflow, "begin_cast", AsyncMock(return_value=begun)),
        patch.object(cast_view, "_FishingDoneView", lambda *_a: None),
    ):
        embed, view = await cast_view.prepare_cast(YOU, GUILD_ID)
        waiting = view.children[0].label
        await view._arm(
            "🐟 **BITE!** Reel it in — quick!",
            cast_view.SUCCESS_COLOR,
            "Reel it in!",
        )
        reel = view.children[0].label
        bite = view._embed(
            "🐟 **BITE!** Reel it in — quick!",
            cast_view.SUCCESS_COLOR,
        )
        await view._finish_caught(
            SimpleNamespace(user=SimpleNamespace(id=YOU)),
            workflow.FishResult(catch, 4, weight=1.4, new_personal_best=True),
        )
    return {
        "start": {
            "embed": _embed(embed),
            "buttons": [{"label": waiting, "style": "secondary", "next": ""}],
            "then": "bite",
        },
        "bite": {
            "embed": _embed(bite),
            "buttons": [{"label": reel, "style": "success", "next": "caught"}],
        },
        "caught": {
            "embed": _embed(said[-1]),
            "buttons": [
                {"label": "🎣 Cast again", "style": "success", "next": "start"},
            ],
        },
    }


async def _giveaway(_images: dict[str, bytes]) -> dict[str, Any]:
    from services.giveaway_service import STATUS_RUNNING, Giveaway
    from views.giveaways import running_embed

    giveaway = Giveaway(
        id=7,
        guild_id=GUILD_ID,
        channel_id=1,
        message_id=None,
        host_id=YOU,
        prize="Steam gift card",
        winners_count=1,
        required_role_id=None,
        ends_at=datetime(2030, 1, 1, tzinfo=timezone.utc) + timedelta(hours=2),
        status=STATUS_RUNNING,
        winner_ids=(),
    )
    enter = {"label": "🎉 Enter", "style": "success"}
    return {
        "start": {
            "embed": _embed(running_embed(giveaway, 23)),
            "buttons": [{**enter, "next": "entered"}],
        },
        "entered": {
            "embed": _embed(running_embed(giveaway, 24)),
            "buttons": [{**enter, "next": ""}],
        },
    }


SCENES = {
    "welcome": _welcome,
    "blackjack": _blackjack,
    "rank": _rank,
    "warn": _warn,
    "giveaway": _giveaway,
    "fish": _fish,
    "help": _help,
}


async def build_preview() -> tuple[dict[str, Any], dict[str, bytes]]:
    """Every scene, plus the pictures the bot drew for them."""
    _use_bot()
    images: dict[str, bytes] = {}
    scenes = {name: await scene(images) for name, scene in SCENES.items()}
    return {"server": SERVER, "scenes": scenes}, images


# --- the demo server ---------------------------------------------------------

# What the owner of the demo server has set up so far.
_DEMO_VALUES: dict[tuple[str, str], str] = {
    ("welcome", "enabled"): "true",
    ("welcome", "channel"): "102",
    ("welcome", "card_enabled"): "true",
    ("automod", "enabled"): "true",
    ("automod", "spam_enabled"): "true",
    ("automod", "invites_enabled"): "true",
    ("automod", "duplicate_enabled"): "true",
    ("automod", "mentions_enabled"): "true",
    ("automod", "caps_enabled"): "true",
    ("automod", "skip_staff"): "true",
    ("security", "enabled"): "true",
    ("security", "raid_enabled"): "true",
    ("moderation", "warn_threshold"): "4",
    ("ai", "ai_enabled"): "true",
    ("ai", "ai_natural_language_enabled"): "true",
}
_DEMO_OFF = "farm"
# A category's name and its channels; an id never changes, so new ones go last.
_DEMO_PLACES: tuple[tuple[str | None, tuple[tuple[int, str, str], ...]], ...] = (
    (
        None,
        (
            (100, "rules", "text"),
            (101, "general", "text"),
            (102, "welcome", "text"),
            (103, "memes", "text"),
            (104, "staff-room", "text"),
            (105, "Member count", "voice"),
            (110, "partners", "text"),
        ),
    ),
    (
        "Games",
        (
            (106, "the-mine", "text"),
            (107, "the-wilds", "text"),
            (108, "the-arena", "text"),
            (109, "bloons", "text"),
        ),
    ),
)
_DEMO_CATEGORY_ID = 300
_DEMO_ROLES = ("Member", "Regular", "Moderator", "Admin")
_DEMO_MENU = {
    "menu_id": 1,
    "guild_id": GUILD_ID,
    "channel_id": 102,
    "message_id": 1,
    "title": "⭐ Join the regulars",
    "description": "Here often? Pick this role and we call you for **game night**.",
    "style": "button",
    "mode": "normal",
    "max_roles": 0,
    "theme": "pastel",
    "show_counts": True,
}


def _demo_changes() -> list[dict[str, Any]]:
    """A few changes in the demo server, as the bot stores them."""
    rows = [
        (
            "filters",
            "cog_routing",
            "set_place_filters",
            "channel:110",
            {"filter:invites": None},
            {"filter:invites": False},
            YOU,
            "website",
            35,
        ),
        (
            "filters",
            "automod",
            "set_value",
            "setting:automod.invites_action",
            "warn",
            "remove",
            ROBIN,
            "discord",
            34,
        ),
        (
            "ai",
            "ai",
            "set_ai_place",
            "channel:100",
            "inherit",
            "disabled",
            YOU,
            "website",
            20,
        ),
        (
            "filters",
            "cleanup",
            "prohibited_word_add",
            "word:scam*",
            None,
            "scam*",
            ROBIN,
            "discord",
            5,
        ),
        (
            "features",
            "cog_routing",
            "set_place_features",
            "category:300",
            {"mining": None, "fishing": None},
            {"mining": True, "fishing": False},
            YOU,
            "website",
            0,
        ),
        (
            "settings",
            "welcome",
            "set_value",
            "setting:welcome.enabled",
            None,
            "true",
            YOU,
            None,
            0,
        ),
    ]
    names = (
        "topic",
        "subsystem",
        "kind",
        "target",
        "before",
        "after",
        "actor_id",
        "source",
    )
    return [
        {
            **dict(zip(names, row[:-1], strict=True)),
            "id": len(rows) - n,
            "at": datetime(2026, 12, 27 - n // 3, 18, row[-1], tzinfo=timezone.utc),
            "undo_of": None,
            "undone": row[2] == "prohibited_word_add",
            "undone_by": YOU,
            "undone_at": datetime(2026, 12, 26, 19, 10, tzinfo=timezone.utc),
        }
        for n, row in enumerate(rows)
    ]


@contextlib.contextmanager
def _demo_role_menus() -> Any:
    """The menu of the demo server, with channels and roles that are not Discord's own."""
    from services import reaction_role_service
    from views.roles import role_menu_publish

    with (
        patch.object(
            reaction_role_service, "list_menus", AsyncMock(return_value=[_DEMO_MENU])
        ),
        patch.object(
            reaction_role_service,
            "get_menu_options",
            AsyncMock(
                return_value=[reaction_role_service.RoleOption(201, "⭐", "Regular")]
            ),
        ),
        # The made-up channels and roles are not Discord's own objects.
        patch.object(
            role_menu_publish,
            "as_messageable",
            lambda c: c if c.type == "text" else None,
        ),
        patch.object(role_menu_publish, "refused", lambda *_a: None),
    ):
        yield


async def build_demo() -> dict[str, Any]:
    """The demo server's answers, shaped by the real control API."""
    _use_bot()
    for file in sorted((REPO_ROOT / "disbot" / "cogs").glob("*/schemas.py")):
        module = importlib.import_module(f"cogs.{file.parent.name}.schemas")
        if hasattr(module, "register_schemas"):
            with contextlib.suppress(ValueError):  # already there in a test run
                module.register_schemas()

    import control_api
    from core.runtime.subsystem_schema import all_schemas
    from services import channel_slots, command_routing
    from utils.db import settings as settings_db

    stored = {
        spec.settings_key: _DEMO_VALUES[(key, spec.name)]
        for key, schema in all_schemas().items()
        for spec in schema.settings
        if (key, spec.name) in _DEMO_VALUES
    }

    async def get_setting(guild_id: int, key: str, default: str = "") -> str:
        return stored.get(key, default) if guild_id == GUILD_ID else default

    from services.channel_types import TYPES

    mine = next(t for t in TYPES if t.slug == "mine").choices()
    rows = [
        {
            "scope_type": scope,
            "scope_id": place,
            "cog_name": feature,
            "enabled": on,
            "actor_id": YOU,
            "updated_at": None,
        }
        for scope, place, feature, on in (
            ("guild", None, _DEMO_OFF, False),
            ("category", _DEMO_CATEGORY_ID, "utility", False),
            *(("channel", 106, feature, on) for feature, on in mine.items()),
            ("channel", 110, "filter:invites", False),
            ("channel", 103, "filter:caps", False),
            ("channel", 103, "filter:list:1", True),
        )
    ]
    owner = SimpleNamespace(
        id=YOU,
        guild_permissions=SimpleNamespace(administrator=True),
    )
    allowed = SimpleNamespace(
        view_channel=True, send_messages=True, manage_messages=True, embed_links=True
    )
    by_category = [
        (
            name and SimpleNamespace(id=_DEMO_CATEGORY_ID, name=name, type="category"),
            [
                SimpleNamespace(
                    id=channel_id,
                    name=channel,
                    type=kind,
                    permissions_for=lambda _member: allowed,
                )
                for channel_id, channel, kind in channels
            ],
        )
        for name, channels in _DEMO_PLACES
    ]
    roles = [
        SimpleNamespace(
            id=200 + n,
            name=name,
            managed=False,
            is_default=lambda: False,
            color=SimpleNamespace(value=color),
            members=[None] * members,
            permissions=SimpleNamespace(
                ban_members=name == "Moderator", administrator=name == "Admin"
            ),
        )
        for n, (name, color, members) in enumerate(
            zip(
                _DEMO_ROLES,
                (0, 0x3498DB, 0x2ECC71, 0xE74C3C),
                (128, 41, 3, 2),
                strict=True,
            )
        )
    ]
    guild = SimpleNamespace(
        id=GUILD_ID,
        name=SERVER,
        owner_id=YOU,
        by_category=lambda: by_category,
        get_channel=lambda wanted: next(
            (
                c
                for category, channels in by_category
                for c in (category, *channels)
                if c is not None and c.id == wanted
            ),
            None,
        ),
        get_member=lambda wanted: SimpleNamespace(display_name=NAMES[wanted]),
        roles=roles,
        get_role=lambda wanted: next((r for r in roles if r.id == wanted), None),
        features=[],
        # Demo channels explicitly grant the synthetic bot permission to post.
        me=SimpleNamespace(id=900, guild_permissions=allowed),
    )
    for _, channels in by_category:
        for channel in channels:
            channel.guild = guild
    from core.runtime import guild_config
    from services import ai_natural_language_policy, server_logging
    from utils import db as db_package
    from utils.ai_defaults import DEFAULT_AI_COOLDOWN_SECONDS
    from utils.db import ai as ai_db
    from utils.db import change_history as change_history_db
    from utils.db import command_access
    from utils.db import filter_places as filter_places_db
    from utils.db import word_lists as word_lists_db

    # Nothing a test left behind may answer for the demo server, or the other way round.
    guild_config._reset_for_tests()
    ai_natural_language_policy.invalidate(GUILD_ID)

    command_routing_rules = AsyncMock(return_value=rows)
    ai_policy = {
        "enabled": True,
        "natural_language_enabled": True,
        "mention_only": True,
        "cooldown_seconds": DEFAULT_AI_COOLDOWN_SECONDS,
    }
    context = AsyncMock(return_value=(guild, owner))
    with (
        patch.object(settings_db, "get_setting", get_setting),
        patch.object(db_package, "get_setting", get_setting),
        patch.object(channel_slots, "_chosen", AsyncMock(return_value="")),
        patch.object(command_routing.db, "list_for_guild", command_routing_rules),
        patch.object(
            filter_places_db,
            "list_for_guild",
            AsyncMock(
                return_value=[
                    {"scope_type": "channel", "scope_id": 103, "name": n, "value": v}
                    for n, v in (("spam_action", "remove"), ("spam_count", "10"))
                ]
            ),
        ),
        patch.object(
            word_lists_db,
            "list_for_guild",
            AsyncMock(
                return_value=[
                    {
                        "id": 1,
                        "name": "Spoilers",
                        "words": ["ending", "plot twist", "spoiler*"],
                        "enabled": False,
                        "action": "remove",
                        "member_text": "",
                    }
                ]
            ),
        ),
        patch.object(
            change_history_db, "page", AsyncMock(return_value=_demo_changes())
        ),
        patch.object(change_history_db, "people", AsyncMock(return_value=[YOU, ROBIN])),
        patch.object(ai_db, "get_guild_policy", AsyncMock(return_value=ai_policy)),
        patch.object(
            ai_db,
            "list_channel_policies",
            AsyncMock(return_value=[{"channel_id": 100, "mode": "disabled"}]),
        ),
        patch.object(ai_db, "list_category_policies", AsyncMock(return_value=[])),
        patch.object(ai_db, "list_role_policies", AsyncMock(return_value=[])),
        patch.object(command_access, "get_policy", AsyncMock(return_value=None)),
        patch.object(
            db_package,
            "get_prohibited_words",
            AsyncMock(return_value=["badword", "scam*"]),
        ),
        patch.object(
            db_package, "get_wordfilter_strict", AsyncMock(return_value=False)
        ),
        patch.object(server_logging, "is_enabled", AsyncMock(return_value=False)),
        _demo_role_menus(),
        patch.object(control_api, "_authed_read_context", context),
        patch.object(control_api, "is_authorized", lambda *_a: True),
    ):
        request: Any = SimpleNamespace(query={"guild_id": GUILD_ID}, headers={})

        async def answer(handler: Any) -> dict[str, Any]:
            return json.loads((await handler(request)).text)

        settings = await answer(control_api._settings_current_handler)
        routing = await answer(control_api._routing_get_handler)
        places = await answer(control_api._routing_places_handler)
        filters = await answer(control_api._filters_get_handler)
        catalogue = await answer(control_api._help_catalogue_handler)
        history = await answer(control_api._history_get_handler)
        role_menus = await answer(control_api._role_menus_get_handler)
    guild_config._reset_for_tests()
    ai_natural_language_policy.invalidate(GUILD_ID)
    places.pop("ok")
    filters.pop("ok")
    # The demo is a public page; its source does not need a list of slurs.
    filters["ready"] = [one for one in filters["ready"] if one["key"] != "slurs"]
    history.pop("ok")
    role_menus.pop("ok")
    role_menus["menus"][0]["url"] = ""  # there is no such message
    return {
        "guild": {"id": "demo", "name": SERVER, "owner": True},
        "settings": settings["subsystems"],
        "channels": settings["channels"],
        "roles": settings["roles"],
        "places": places,
        "filters": filters,
        "history": history,
        "role_menus": role_menus,
        "routing": {
            k: routing[k]
            for k in (
                "off",
                "parts_off",
                "always_on",
                "groups",
                "switches",
                "runs_without_commands",
            )
        },
        "help_catalogue": {k: catalogue[k] for k in ("hubs", "subsystems")},
    }


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {path.relative_to(REPO_ROOT)}")


def main() -> int:
    preview, images = asyncio.run(build_preview())
    _write(PREVIEW_JSON, preview)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in images.items():
        (IMAGE_DIR / name).write_bytes(data)
        print(f"wrote {name} ({len(data):,} bytes)")
    _write(DEMO_JSON, asyncio.run(build_demo()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
