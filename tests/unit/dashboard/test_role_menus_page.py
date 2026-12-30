"""The page with role menus: its preview is the bot's message, and a change goes to the bot."""

from __future__ import annotations

import base64
import itertools
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from tests.unit.dashboard.test_app import (  # noqa: E402, F401
    _login_cookie,
    _TEST_CSRF,
    app_module,
    client,
    demo,
)

SCRIPT = Path(__file__).resolve().parents[3] / "dashboard" / "assets" / "role-menus.js"


@pytest.fixture
def bot(monkeypatch, demo):  # noqa: F811
    import control_client

    told = SimpleNamespace(
        sent=[], asked=[], answer=(200, {"ok": True, "words": "Members can pick."})
    )

    async def get(path, params=None):
        told.asked.append((path, params))
        if path == "/control/servers":
            return 200, {"ok": True, "servers": []}
        if path == "/control/role-menus/banner":
            return 200, {"ok": True, "png": base64.b64encode(b"picture").decode()}
        assert path == "/control/role-menus"
        return 200, {"ok": True, **demo["role_menus"]}

    async def authority(guild_id, user_id):
        return {"guild_found": True, "member_found": True, "is_admin": True}

    async def post(path, payload, *, seconds=10.0):
        told.sent.append((path, payload, seconds))
        return told.answer

    monkeypatch.setattr(control_client, "is_configured", lambda: True)
    monkeypatch.setattr(control_client, "get", get)
    monkeypatch.setattr(control_client, "get_authority", authority)
    monkeypatch.setattr(control_client, "post", post)
    return told


def _post(client, fields, cookies=None):  # noqa: F811
    return client.post(
        "/admin/111/role-menus",
        content=urlencode({"csrf_token": _TEST_CSRF, **fields}),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        cookies=_login_cookie() if cookies is None else cookies,
        follow_redirects=False,
    )


def test_demo_and_real_server_have_the_page(client, bot):  # noqa: F811
    assert 'href="/demo/role-menus"' in client.get("/demo").text
    for page in (
        client.get("/demo/role-menus"),
        client.get("/admin/111/role-menus", cookies=_login_cookie()),
    ):
        assert page.status_code == 200
        assert "Join the regulars" in page.text
        assert "The current settings could not be loaded" not in page.text
    assert client.get("/assets/role-menus.js").status_code == 200


def test_somebody_who_types_autoroles_finds_the_page(client):  # noqa: F811
    page = client.get("/demo").text
    box = next(
        b for b in re.findall(r'data-find="[^"]*"[^>]*', page) if "autoroles" in b
    )
    assert box
    assert "Make a menu where members pick their own roles" in page


def test_a_new_menu_goes_to_the_bot(client, bot):  # noqa: F811
    draft = {"title": "Colours", "roles": [{"name": "Red"}]}
    said = _post(
        client, {"draft": json.dumps(draft), "allow": '["203"]', "channel_id": "102"}
    ).json()
    assert said["ok"] and said["message"] == "Members can pick."
    assert said["state"]["menus"]
    ((path, payload, seconds),) = bot.sent
    assert path == "/control/role-menus"
    assert seconds >= 30  # making 25 roles takes a while
    assert payload == {
        "guild_id": 111,
        "user_id": 42,
        "draft": draft,
        "allow": ["203"],
        "channel_id": "102",
    }


def test_create_snapshot_reaches_worker(client, bot):  # noqa: F811
    _post(client, {"draft": "{}", "channel_id": "102", "seen_menus": '["7"]'})
    assert bot.sent[0][1]["seen_menus"] == ["7"]


def test_deleting_sends_no_draft(client, bot):  # noqa: F811
    _post(client, {"menu": "1", "do": "delete", "revision": "seen"})
    assert bot.sent[0][1] == {
        "guild_id": 111,
        "user_id": 42,
        "menu": "1",
        "do": "delete",
        "revision": "seen",
    }


def test_a_staff_role_comes_back_as_a_question(client, bot):  # noqa: F811
    bot.answer = (400, {"error": "say yes to the staff roles first", "staff": ["203"]})
    said = _post(client, {"draft": "{}"}).json()
    assert not said["ok"] and said["staff"] == ["203"]


def test_no_answer_is_not_called_a_failure(client, bot):  # noqa: F811
    """The menu may be posted all the same: pressing again would post a second one."""
    bot.answer = (502, {"error": "could not reach the bot control API: timeout"})
    said = _post(client, {"draft": "{}"}).json()
    assert not said["ok"] and "check your menus" in said["message"]


def test_nothing_is_sent_without_a_session_or_the_right_form(
    client,
    bot,  # noqa: F811
):
    assert _post(client, {"draft": "{}"}, cookies={}).status_code == 403
    client.cookies.clear()
    assert not _post(client, {"draft": "{}", "csrf_token": "wrong"}).json()["ok"]
    client.cookies.clear()
    assert not _post(client, {"draft": "{not json"}).json()["ok"]
    assert bot.sent == []


def test_the_banner_is_the_picture_of_the_bot(client, bot):  # noqa: F811
    url = "/admin/111/role-menus/banner?card=banner&theme=neon&title=Hi&text=there&hide_banner_title=1"
    assert client.get(url, follow_redirects=False).status_code == 403
    picture = client.get(url, cookies=_login_cookie())
    assert picture.content == b"picture"
    assert picture.headers["content-type"] == "image/png"
    assert bot.asked[-1][1]["title"] == "Hi"
    assert bot.asked[-1][1]["hide_banner_title"] == 1


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_the_preview_says_what_the_bot_posts(demo, monkeypatch):  # noqa: F811
    """Every rule, look and count: the page and the real message have the same words."""
    from utils.role_menu_draft import RoleMenuDraft
    from views.roles import role_menu_view as real

    state = demo["role_menus"]
    people = {
        int(r["id"]): SimpleNamespace(
            id=int(r["id"]),
            mention=f"@{r['name']}",
        )
        for r in state["roles"]
    }
    monkeypatch.setattr(
        real.resources, "resolve_role", lambda _g, *, role_id: people.get(role_id)
    )
    # The bot counts people, not roles; here nobody has two of them.
    server = SimpleNamespace(
        members=[
            SimpleNamespace(roles=[SimpleNamespace(id=int(r["id"]))])
            for r in state["roles"]
            for _ in range(r["members"])
        ]
    )
    roles = [
        {"id": "201", "name": "Regular", "emoji": "⭐", "color": "#3498db"},
        {"id": "999", "name": "Deleted", "emoji": "", "color": "#3498db"},
        {"id": "", "name": "Gold", "emoji": "🟡", "color": "#f1c40f"},
    ]
    drafts = [
        {
            "title": title,
            "hide_title": hide,
            "description": "Hello",
            "style": style,
            "rule": rule,
            "theme": theme["key"],
            "card_template": "",
            "card_text": "",
            "show_counts": counts,
            "roles": roles,
        }
        for title, style, rule, theme, counts, hide in itertools.product(
            ("", "Colours"),
            ("dropdown", "button"),
            ("one", "any", "keep", "3"),
            state["themes"],
            (True, False),
            (True, False),
        )
    ]
    node = subprocess.run(  # noqa: S603 - our own script
        [
            shutil.which("node"),
            "-e",
            "const {preview}=require(process.argv[1]);let t='';"
            "process.stdin.on('data',d=>t+=d).on('end',()=>{const [s,d]=JSON.parse(t);"
            "console.log(JSON.stringify(d.map(x=>preview(s,x))))})",
            str(SCRIPT),
        ],
        input=json.dumps([state, drafts]),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    for sent, seen in zip(drafts, json.loads(node.stdout), strict=True):
        draft = RoleMenuDraft.from_json(sent)
        embed = real.build_menu_embed(draft.menu_row(), draft.option_rows(), server)
        assert seen["title"] == embed.title
        assert seen["words"] == embed.description
        assert seen["color"] == f"#{embed.color.value:06x}"
        assert seen["foot"] == embed.footer.text.split("  ·  ")[0]
        lines = [
            f"{line['emoji']} @{line['name']}".strip()
            + (f" · 👥 {line['count']}" if seen["counts"] else "")
            for line in seen["lines"]
        ]
        # Discord shows a role that is not made yet in bold; it has no @ there.
        assert "\n".join(lines) == embed.fields[0].value.replace("**Gold**", "@Gold")
        if not seen["buttons"]:
            assert seen["closed"] == real.select_placeholder(draft.mode)


def test_every_ready_made_menu_can_be_sent_back(demo):  # noqa: F811
    from utils.role_menu_draft import RoleMenuDraft

    state = demo["role_menus"]
    drafts = [r["draft"] for r in state["ready"]] + [m["draft"] for m in state["menus"]]
    assert len(drafts) >= 7
    for sent in drafts:
        assert RoleMenuDraft.from_json(sent).as_json() == sent


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_unsaved_role_menu_changes():
    subprocess.run(  # noqa: S603 - our own script
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {hasChanges, createFields} = require(process.argv[1]);
            const opened = [{id: '7', channel_id: '42'}, {id: '8', channel_id: '41'}];
            assert.deepEqual(createFields(opened, '42'), {channel_id:'42', seen_menus:'["7"]'});
            assert.equal(createFields(opened, '43').seen_menus, '[]');
            const saved = {title: 'Games', roles: [{id: '1'}, {id: '2'}]};
            const draft = structuredClone(saved);
            assert.equal(hasChanges(draft, saved, '', 0), false);
            assert.equal(hasChanges(draft, saved, '42', 0), true);
            assert.equal(hasChanges(draft, saved, '', 1), true);
            draft.roles.reverse();
            assert.equal(hasChanges(draft, saved, '', 0), true);
            draft.roles.reverse();
            draft.title = 'New';
            assert.equal(hasChanges(draft, saved, '', 0), true);
            assert.equal(hasChanges(draft, structuredClone(draft), '', 0), false);
            """,
            str(SCRIPT),
        ],
        check=True,
    )


def test_delegated_role_manager_gets_a_discord_route_only(client, bot):
    import auth
    import websession

    guilds = auth.admin_guilds([{"id": "111", "name": "Harbor", "permissions": str(1 << 28)}])
    assert not guilds
    session = {"user": {"id": "42", "username": "mod"}, "guilds": guilds}
    client.cookies.set(websession.COOKIE_NAME, websession.encode(session))
    page = client.get("/admin")
    assert page.status_code == 200 and "!roles" in page.text
    assert "Reaction Roles" in page.text and "Role Menus" in page.text
    assert "/admin/111" not in page.text
    assert client.get("/admin/111/role-menus", follow_redirects=False).status_code == 302
    assert not any(path == "/control/role-menus" for path, _ in bot.asked)
    assert not bot.sent


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_pick_one_cannot_assume_existing_members_hold_only_one_role():
    subprocess.run(  # noqa: S603 - our own script
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {preview} = require(process.argv[1]);
            const roles = [{id:'1', members:1}, {id:'2', members:1}];
            const data = {themes:[{key:'test'}], roles};
            const draft = {roles, rule:'one', show_counts:true};
            // Both roles could belong to the same person before the rule change.
            assert.equal(preview(data, draft).total, null);
            roles[1].members = 0;
            assert.equal(preview(data, draft).total, 1);
            roles[0].members = 0;
            assert.equal(preview(data, draft).total, 0);
            """,
            str(SCRIPT),
        ],
        check=True,
    )


@pytest.mark.asyncio
async def test_role_destinations_keep_voice_chat_and_posting_checks(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    import discord

    import control_api
    from services import reaction_role_service

    text = MagicMock(spec=discord.TextChannel)
    voice = MagicMock(spec=discord.VoiceChannel)
    stage = MagicMock(spec=discord.StageChannel)
    channels = [text, voice, stage]
    for index, channel in enumerate(channels):
        channel.id = 10 + index
        channel.name = "General" if index else "general"
        channel.type = ("text", "voice", "stage_voice")[index]
        channel.permissions_for.return_value = SimpleNamespace(
            view_channel=True, send_messages=channel is not stage, embed_links=True
        )
    guild = SimpleNamespace(
        id=1, roles=[], me=object(), features=[], by_category=lambda: [(None, channels)]
    )
    monkeypatch.setattr(reaction_role_service, "list_menus", AsyncMock(return_value=[]))
    state = await control_api._role_menus_state(guild, object())
    places = state["channels"]
    assert [p["id"] for p in places] == ["10", "11", "12"]
    assert [p.get("chat_kind") for p in places] == [None, "voice", "stage"]
    assert [p["posts"] for p in places] == [True, True, False]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_voice_chat_destination_labels_and_help():
    subprocess.run(  # noqa: S603 - our own script
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {destination} = require(process.argv[1]);
            assert.deepEqual(destination('general'), {label:'#general', hint:''});
            const voice = destination('General', 'voice');
            assert.equal(voice.label, 'Voice chat · General');
            assert.match(voice.hint, /Show Chat.*without joining/);
            assert.equal(destination('General', 'stage').label, 'Stage chat · General');
            """,
            str(SCRIPT),
        ],
        check=True,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_duplicate_destinations_and_partial_retry():
    subprocess.run(  # noqa: S603 - exercise the editor's own helpers
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {placeFor, recoverRoles} = require(process.argv[1]);
            const places = ['Games', 'Staff', 'Games'].map((category, i) =>
              ({id:String(i+1), category, name:'chat'}));
            const labels = places.map(p => placeFor(p, places).label);
            assert.equal(new Set(labels).size, 3);
            assert.match(labels[1], /Staff/);
            assert.match(placeFor({name:'', id:'4'}, places).label, /unavailable/i);
            const roles = [{name:'Blue'}, {name:'Green'}, {id:'9', name:'Red'}];
            const suggestions = new Set(roles.slice(0,2));
            recoverRoles(roles, {Blue:'5', GREEN:'7', Red:'8'});
            assert.equal(roles[0].id, '5');
            assert.ok(!roles[1].id);
            assert.deepEqual(roles.filter(r => !suggestions.has(r)), [{id:'9', name:'Red'}]);
            """,
            str(SCRIPT),
        ],
        check=True,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_duplicate_role_names_keep_distinct_ids_and_safe_group_actions():
    subprocess.run(  # noqa: S603 - exercise the editor's own helpers
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {roleLabels, groupChoice} = require(process.argv[1]);
            const red = {name:'Red', id:'9007199254740993'};
            const other = {name:'RED', id:'9007199254740994', power:'staff'};
            const blue = {name:'Blue', id:'3'};
            const label = roleLabels([red, other, blue]);
            assert.equal(label(red), 'Red · ID 9007199254740993');
            assert.equal(label(other), 'RED · ID 9007199254740994');
            assert.equal(label(blue), 'Blue');
            const chip = {name:'red'};
            assert.equal(label(chip), 'red');
            assert.deepEqual(groupChoice([blue], chip), {selected:false, removable:null});
            assert.equal(groupChoice([blue, red], chip).removable, red);
            assert.deepEqual(groupChoice([red, other], chip), {selected:true, removable:null});
            """,
            str(SCRIPT),
        ],
        check=True,
    )


def test_dashboard_passes_exact_review_and_reload_guidance(client, bot):  # noqa: F811
    review = {
        "id": "9007199254740993", "name": "Mod", "power": "can manage roles",
        "permissions": "18014398509481985",
    }
    bot.answer = (400, {"error": "Reload the page and review staff roles again."})
    response = _post(client, {"draft": "{}", "allow": json.dumps([review])}).json()
    assert bot.sent[0][1]["allow"] == [review]
    assert not response["ok"] and not response["staff"]
    assert "Reload" in response["message"]


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_staff_consent_is_pruned_when_selection_or_role_changes():
    subprocess.run(  # noqa: S603 - exercise the editor's own helpers
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {staffApproval, currentApprovals, pendingReviews} = require(process.argv[1]);
            const role = {id:'9007199254740993', name:'Mod', power:'can manage roles',
                permissions:'18014398509481985', color:'#123456', members:4};
            const consent = staffApproval(role);
            assert.deepEqual(JSON.parse(JSON.stringify(consent)),
                {id:role.id, name:role.name, power:role.power, permissions:role.permissions});
            const keep = (roles, chosen=[role]) => currentApprovals([consent], chosen, roles);
            assert.deepEqual(keep([{...role, members:7}]), [consent]);
            assert.deepEqual(keep([role], []), []);
            assert.deepEqual(keep([]), []);
            assert.equal(staffApproval({...role, permissions:undefined}), null);
            for (const change of [{name:'Renamed'}, {id:'9007199254740992'},
                {power:'new warning'}, {permissions:'18014398509481984'}, {refused:'lost'}]) {
                assert.deepEqual(keep([{...role, ...change}]), []);
            }
            const one = {...role, reviewSelected:true};
            const two = {...one, id:'2'};
            const local = {...role, id:'3'};
            const review = pendingReviews([one, two, local], [two]);
            assert.deepEqual(review, [two, local]);
            assert.deepEqual(staffApproval(review.shift()), {...consent, id:'2'});
            assert.deepEqual(review, [local]);
            assert.deepEqual(pendingReviews([one, two], []), []);
            role.name = 'Changed in place';
            assert.equal(consent.name, 'Mod');
            assert.deepEqual(keep([role]), []);
            """,
            str(SCRIPT),
        ],
        check=True,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_staff_warnings_follow_current_ids_without_leaking_to_the_preview():
    subprocess.run(  # noqa: S603 - exercise the editor's own helpers
        [
            shutil.which("node"),
            "-e",
            """
            const assert = require('node:assert/strict');
            const {staffWarnings, preview, staffApproval} = require(process.argv[1]);
            const id = '9007199254740993';
            const draft = {roles:[{id, name:'Old'}, {name:'Twin'}]};
            const role = {id, name:'Twin', power:'can pin messages', refused:'above you'};
            const other = {...role, id:'9007199254740992', power:'can ban members'};
            const roles = [role, other];
            const warnings = current => staffWarnings(draft.roles, current);
            assert.deepEqual(warnings(roles), ['Twin (ID ' + id + ') can pin messages.']);
            assert.equal(staffApproval(role), null);
            assert.deepEqual(warnings([other]), []);
            assert.deepEqual(warnings([{...role, power:''}]), []);
            assert.deepEqual(staffWarnings(roles, roles),
                [...warnings(roles), 'Twin (ID ' + other.id + ') can ban members.']);
            const shown = preview({roles, themes:[{}]}, draft);
            assert.doesNotMatch(JSON.stringify(shown), /pin messages|ban members|9007199/);
            """,
            str(SCRIPT),
        ],
        check=True,
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
def test_unreached_save_checks_for_the_original_before_reposting():
    subprocess.run(
        [
            shutil.which("node"),
            "-e",
            """
            const {savedMessage} = require(process.argv[1]);
            const assert = require('node:assert/strict');
            const answer = {ok:true, reached:false, message:"Saved, but I can't reach the posted message."};
            const warning = savedMessage(answer);
            assert.match(warning, /check the channel/i);
            assert.match(warning, /only if .*gone/i);
            assert.match(warning, /access.*save again/i);
            for (const other of [{ok:false, reached:false}, {ok:true}, {ok:true, reached:true}]) {
                assert.equal(savedMessage({...other, message:"unchanged"}), "unchanged");
            }
            """,
            str(SCRIPT),
        ],
        check=True,
    )
