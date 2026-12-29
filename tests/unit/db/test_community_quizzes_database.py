"""A server's own quizzes on a real database: who sees them, what can be played,
that no points are stored, and that they go with their member and their server.
"""

import os
from types import SimpleNamespace

import discord
import pytest
import pytest_asyncio

from services import community_quiz_service as own
from services import quiz_plan_service, quiz_service
from services.community_quiz_service import CommunityError
from services.quiz import community, config, topics
from services.quiz.match import MODES, Match
from services.quiz_service import QuizError
from tests.unit.cogs.test_quiz import _channel, _cog, _guild, _member, _press, _said
from utils import db
from utils.db import community_quizzes, pool
from views.quiz import admin, menu, render
from views.quiz import community as screens

pytestmark = pytest.mark.skipif(
    not os.environ.get("REQUIRE_POSTGRES"),
    reason="REQUIRE_POSTGRES unset — real-Postgres test",
)

GUILD = 1398000000000990031
OTHER = 1398000000000990032
MAKER, PLAYER, STAFF, CHANNEL = 5, 6, 7, 100


class _Channel:
    def __init__(self, channel_id=CHANNEL, parent_id=None):
        self.id, self.parent_id = channel_id, parent_id


POLICY = config.QuizPolicy(community_channels=(CHANNEL,))


@pytest_asyncio.fixture
async def clean():
    await db.init()

    async def wipe():
        for guild in (GUILD, OTHER):
            await community_quizzes.delete_for_guild(guild)
            await db.quiz.delete_for_guild(guild)

    try:
        await wipe()
        yield
    finally:
        await wipe()


async def _written(guild=GUILD, author=MAKER, *, questions=3) -> int:
    quiz_id = await own.create(guild, author, "Our server")
    for n in range(questions):
        await own.add_question(
            guild, quiz_id, author, f"Question {n}?", "yes", ("a", "b", "c")
        )
    return quiz_id


async def _approved(guild=GUILD, author=MAKER) -> int:
    quiz_id = await _written(guild, author)
    await own.submit(guild, quiz_id, author)
    quiz = await own.get(guild, quiz_id)
    await own.decide(guild, quiz_id, quiz.revision, approve=True, staff_id=STAFF)
    return quiz_id


async def _draw(quiz_id, guild=GUILD, *, channel=None, mode="classic", policy=POLICY):
    return await quiz_service.prepare(
        guild,
        [PLAYER],
        policy=policy,
        mode=MODES[mode],
        topic=community.key_of(quiz_id),
        length=10,
        channel=channel or _Channel(),
    )


@pytest.mark.asyncio
async def test_a_second_server_cannot_see_or_touch_a_quiz(clean):
    quiz_id = await _approved()

    assert [q.id for q in await own.approved(GUILD)] == [quiz_id]
    assert await own.of_server(OTHER) == []
    for attempt in (
        own.get(OTHER, quiz_id),
        _draw(quiz_id, OTHER),
        own.rename(OTHER, quiz_id, MAKER, "Mine now"),
        own.add_question(OTHER, quiz_id, MAKER, "Q?", "y", ("a", "b", "c")),
        own.submit(OTHER, quiz_id, MAKER),
        own.decide(OTHER, quiz_id, 4, approve=True, staff_id=STAFF),
        own.delete_own(OTHER, quiz_id, MAKER),
        own.remove(OTHER, quiz_id, STAFF),
    ):
        with pytest.raises((CommunityError, QuizError)):
            await attempt
    assert (await own.get(GUILD, quiz_id)).title == "Our server"


@pytest.mark.asyncio
async def test_only_an_approved_quiz_is_played_in_a_chosen_channel(clean):
    quiz_id = await _written()
    for _ in ("draft", "waiting"):
        with pytest.raises(QuizError, match="not approved"):
            await _draw(quiz_id)
        if (await own.get(GUILD, quiz_id)).status == community.DRAFT:
            await own.submit(GUILD, quiz_id, MAKER)

    seen = await own.get(GUILD, quiz_id)
    await own.decide(GUILD, quiz_id, seen.revision, approve=True, staff_id=STAFF)
    assert len(await _draw(quiz_id)) == 3
    assert len(await _draw(quiz_id, channel=_Channel(555, parent_id=CHANNEL))) == 3

    with pytest.raises(QuizError, match="not played in this channel"):
        await _draw(quiz_id, channel=_Channel(555))
    with pytest.raises(QuizError, match="quizadmin"):
        await _draw(quiz_id, policy=config.QuizPolicy())
    with pytest.raises(QuizError, match="endless"):
        await _draw(quiz_id, mode="survival")


@pytest.mark.asyncio
async def test_every_edit_takes_the_approval_away(clean):
    async def edits(quiz_id):
        item = (await own.get(GUILD, quiz_id)).items[0].id
        yield own.rename(GUILD, quiz_id, MAKER, "New name")
        yield own.add_question(GUILD, quiz_id, MAKER, "New?", "y", ("a", "b", "c"))
        yield own.edit_question(
            GUILD, quiz_id, MAKER, item, "Other?", "y", ("a", "b", "c")
        )
        yield own.remove_question(GUILD, quiz_id, MAKER, item)

    for index in range(4):
        quiz_id = await _approved()
        steps = [step async for step in edits(quiz_id)]
        for other, step in enumerate(steps):
            if other != index:
                step.close()
        await steps[index]
        assert (await own.get(GUILD, quiz_id)).status == community.DRAFT
        with pytest.raises(QuizError, match="not approved"):
            await _draw(quiz_id)


@pytest.mark.asyncio
async def test_staff_approve_only_what_they_read(clean):
    quiz_id = await _written()
    await own.submit(GUILD, quiz_id, MAKER)
    seen = await own.get(GUILD, quiz_id)
    await own.add_question(GUILD, quiz_id, MAKER, "Sneaked in?", "y", ("a", "b", "c"))
    await own.submit(GUILD, quiz_id, MAKER)

    with pytest.raises(CommunityError, match="changed"):
        await own.decide(GUILD, quiz_id, seen.revision, approve=True, staff_id=STAFF)
    assert (await own.get(GUILD, quiz_id)).status == community.WAITING


@pytest.mark.asyncio
async def test_somebody_else_cannot_change_a_quiz_and_limits_hold(clean):
    quiz_id = await _written(questions=2)
    with pytest.raises(CommunityError):
        await own.submit(GUILD, quiz_id, MAKER)  # too few questions
    with pytest.raises(CommunityError):
        await own.rename(GUILD, quiz_id, PLAYER, "Mine")
    with pytest.raises(CommunityError, match="two options"):
        await own.add_question(GUILD, quiz_id, MAKER, "Q?", "a", ("a", "b", "c"))
    for _ in range(community.MAX_QUESTIONS - 2):
        await own.add_question(GUILD, quiz_id, MAKER, "Q?", "y", ("a", "b", "c"))
    with pytest.raises(CommunityError, match="at most"):
        await own.add_question(GUILD, quiz_id, MAKER, "Q?", "y", ("a", "b", "c"))
    for _ in range(community.MAX_QUIZZES - 1):
        await own.create(GUILD, PLAYER, "Another")
    with pytest.raises(CommunityError, match="already"):
        await own.create(GUILD, PLAYER, "One too many")
    assert await own.create(OTHER, PLAYER, "Elsewhere")


@pytest.mark.asyncio
async def test_no_points_results_or_xp_are_stored(clean):
    quiz_id = await _approved()
    key = community.key_of(quiz_id)
    questions = await _draw(quiz_id)

    def played(players):
        match = Match(MODES["classic"], questions, players, length=3)
        while match.open_round() is not None:
            for user in players:
                match.submit(user, match.asked, match.current.correct)
            match.close_round()
        assert match.players[players[0]].correct == 3
        return match

    assert await quiz_service.record_solo(GUILD, key, played([PLAYER])) == []
    group = await quiz_service.start_group(
        guild_id=GUILD,
        channel_id=CHANNEL,
        host_id=PLAYER,
        mode=MODES["classic"],
        topic=key,
    )
    assert await quiz_service.record_group(group, GUILD, played([PLAYER, MAKER])) == []

    for table in ("quiz_results", "quiz_scores"):
        row = await pool.fetchone(
            f"SELECT COUNT(*) AS n FROM {table} WHERE guild_id=$1",  # noqa: S608
            (GUILD,),
        )
        assert row["n"] == 0, table
    assert await quiz_service.leaderboard(GUILD) == []
    for user in (PLAYER, MAKER):
        assert (await quiz_service.profile(GUILD, user)).quizzes == 0
    row = await pool.fetchone(
        "SELECT status FROM quiz_matches WHERE id=$1",
        (group,),
    )
    assert row["status"] == "finished"  # a restart must not call it cut off


@pytest.mark.asyncio
async def test_a_planned_quiz_needs_approval(clean):
    quiz_id = await _written()
    plan = {
        "guild_id": GUILD,
        "channel_id": CHANNEL,
        "created_by": STAFF,
        "topic": community.key_of(quiz_id),
        "mode": "classic",
        "length": 10,
        "difficulty": 2,
        "when": quiz_plan_service.read_when("1h", "", ""),
    }
    with pytest.raises(QuizError, match="not approved"):
        await quiz_plan_service.add(**plan)
    plan["topic"] = community.key_of(await _approved())
    stored = await quiz_plan_service.add(**plan)
    assert topics.label(stored.topic) == "✏️ Our server"


@pytest.mark.asyncio
async def test_a_quiz_goes_with_its_member_and_its_server(clean):
    from guild_lifecycle import _teardown_community_quizzes

    mine = await _approved(author=MAKER)
    theirs = await _approved(author=PLAYER)
    elsewhere = await _approved(OTHER, MAKER)

    assert await own.forget_member(GUILD, MAKER) == 1
    assert [q.id for q in await own.of_server(GUILD)] == [theirs]
    with pytest.raises(QuizError, match="gone"):
        await _draw(mine)

    await own.forget_member(GUILD, STAFF)
    row = await pool.fetchone(
        "SELECT decided_by FROM community_quizzes WHERE id=$1",
        (theirs,),
    )
    assert row["decided_by"] is None

    await _teardown_community_quizzes(GUILD)
    assert await own.of_server(GUILD) == []
    assert [q.id for q in await own.of_server(OTHER)] == [elsewhere]
    row = await pool.fetchone(
        """SELECT COUNT(*) AS n FROM community_quiz_questions i
            WHERE NOT EXISTS (SELECT 1 FROM community_quizzes q WHERE q.id=i.quiz_id)
               OR i.quiz_id IN ($1, $2)""",
        (mine, theirs),
    )
    assert row["n"] == 0


# ------------------------------------------------------------------ the screens


def _screen(press):
    """The embed and view a press put on the screen."""
    for mock in (
        press.edit_original_response,
        press.response.edit_message,
        press.followup.edit_message,
        press.followup.send,
    ):
        for call in reversed(mock.await_args_list):
            view = call.kwargs.get("view")
            if view is not None:
                return call.kwargs["embed"], view
    raise AssertionError(f"no screen: {_said(press)}")


def _buttons(view):
    return {c.label: c for c in view.children if isinstance(c, discord.ui.Button)}


def _selects(view):
    return [c for c in view.children if isinstance(c, discord.ui.Select)]


async def _click(view, label, user):
    press = _press(user)
    await _buttons(view)[label].callback(press)
    return press


async def _choose(select, value, user):
    press = _press(user)
    select._values = [value]
    await select.callback(press)
    return press


async def _fill(press, user, *values):
    """Submit the form that ``press`` opened."""
    modal = press.response.send_modal.await_args.args[0]
    modal.to_dict()  # Discord's own limits on labels and lengths
    boxes = [c for c in modal.children if isinstance(c, discord.ui.TextInput)]
    for box, value in zip(boxes, values, strict=True):
        box._value = value
    sent = _press(user)
    await modal.on_submit(sent)
    return sent


@pytest.mark.asyncio
async def test_from_the_menu_to_an_approved_topic(clean):
    maker, staff = _member(MAKER), _member(STAFF, staff=True)
    guild = _guild(GUILD)
    cog = _cog(community_channels=(CHANNEL,))

    press = _press(maker, guild, cog)
    press.channel = _channel(guild)
    home = menu.QuizHomeView(maker, GUILD, cog, await cog.policy(GUILD))
    await _buttons(home)["Make a quiz"].callback(press)
    _, view = _screen(press)

    opened = await _click(view, "New quiz", maker)
    _, view = _screen(await _fill(opened, maker, "Our [server](http://x)"))
    for n in range(3):
        opened = await _click(view, "Add question", maker)
        embed, view = _screen(
            await _fill(opened, maker, f"Q{n}?", "yes", "a", "b", "c"),
        )
    opened = await _click(view, "Add question", maker)
    embed, view = _screen(await _fill(opened, maker, "Bad?", "a", "a", "b", "c"))
    assert "two options are the same" in embed.description
    opened = await _click(view, "Fix your question", maker)  # nothing was lost
    boxes = opened.response.send_modal.await_args.args[0].inputs
    assert [b.default for b in boxes] == ["Bad?", "a", "a", "b", "c"]

    embed, view = _screen(await _click(view, "Send to staff", maker))
    assert "Waiting for staff" in embed.description
    assert "\\[server](http://x)" in embed.title or "[server]" in embed.title
    view.to_components()

    policy = await cog.policy(GUILD)
    _, admin_page = await admin.open_admin(staff, GUILD, cog)
    admin_page.to_components()
    _, listing = _screen(await _click(admin_page, "Community quizzes", staff))
    listing.to_components()
    quiz = (await own.of_server(GUILD))[0]
    embed, review = _screen(await _choose(_selects(listing)[0], str(quiz.id), staff))
    assert [f.value for f in embed.fields].count("Q0?") == 1
    assert "✅ yes" in embed.fields[1].value
    embed, _ = _screen(await _click(review, "Approve", staff))
    assert "Approved" in embed.description

    offered = await menu.community_choices(GUILD, policy, _channel(guild))
    assert [q.id for q in offered] == [quiz.id]
    assert await menu.community_choices(GUILD, policy, _channel(guild, 555)) == []
    setup = menu.QuizSetupView(
        maker, GUILD, cog, policy, purpose=menu.SOLO, quizzes=offered
    )
    assert quiz.key in [o.value for o in _selects(setup)[0].options]
    setup.topic = quiz.key
    setup._lay_out()
    assert "survival" not in [o.value for o in _selects(setup)[1].options]
    assert "no points" in setup.build_embed().description
    endless = menu.QuizSetupView(
        maker, GUILD, cog, policy, purpose=menu.SOLO, quizzes=offered, mode="survival"
    )
    assert quiz.key not in [o.value for o in _selects(endless)[0].options]

    solo_view = await menu.build_solo(
        cog,
        maker,
        GUILD,
        topic=quiz.key,
        mode="classic",
        length=10,
        channel=_channel(guild),
    )
    assert solo_view.match.length == 3


@pytest.mark.asyncio
async def test_the_menu_offers_it_only_when_it_is_on_and_staff_only_review(clean):
    off = _cog()
    home = menu.QuizHomeView(_member(MAKER), GUILD, off, await off.policy(GUILD))
    assert "Make a quiz" not in _buttons(home)

    _, listing = await screens.staff_list(_member(PLAYER), GUILD, off)
    press = _press(_member(PLAYER))
    assert not await listing.interaction_check(press)
    assert "Manage Channels" in _said(press)


@pytest.mark.asyncio
async def test_an_unapproved_quiz_is_never_announced(clean):
    quiz_id = await _written()
    guild = _guild(GUILD)
    channel = _channel(guild)
    cog = _cog(community_channels=(CHANNEL,))
    with pytest.raises(QuizError, match="not approved"):
        await menu.start_group(
            cog,
            guild,
            channel,
            _member(STAFF, staff=True),
            topic=community.key_of(quiz_id),
            mode="classic",
            length=10,
            planned=True,
        )
    channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_leaving_the_server_takes_the_quizzes_along(clean):
    await _written()
    payload = SimpleNamespace(guild_id=GUILD, user=_member(MAKER))
    await _cog().on_raw_member_remove(payload)
    assert await own.of_server(GUILD) == []


@pytest.mark.asyncio
async def test_staff_turn_it_on_by_choosing_channels(clean):
    """Through the real settings pipeline and back into the quiz policy."""
    from cogs.quiz.schemas import register_schemas
    from services.quiz.config import load_policy

    register_schemas()
    await pool.execute("DELETE FROM guild_settings WHERE guild_id=$1", (GUILD,))
    assert (await load_policy(GUILD)).community_channels == ()  # off by default

    admin_member = _member(STAFF, staff=True)
    admin_member.guild_permissions = discord.Permissions.all()
    guild = SimpleNamespace(
        id=GUILD,
        owner_id=STAFF,
        me=object(),
        get_channel=lambda _cid: None,
        get_member=lambda _uid: admin_member,
    )
    admin_member.guild = guild
    cog = _cog()
    cog.policy = load_policy
    cog.bot.get_guild.return_value = guild
    _, listing = await screens.staff_list(admin_member, GUILD, cog)
    try:
        for chosen in ([CHANNEL], [CHANNEL, 101], []):
            press = _press(admin_member, guild, cog)
            await listing.save(press, chosen)
            embed, listing = _screen(press)
            assert (await load_policy(GUILD)).community_channels == tuple(chosen)
        assert "**off**" in embed.description
    finally:
        await pool.execute("DELETE FROM guild_settings WHERE guild_id=$1", (GUILD,))


@pytest.mark.asyncio
async def test_member_text_cannot_hide_a_link(clean):
    link = "[here](https://example.com)"
    quiz_id = await own.create(GUILD, MAKER, link)
    for n in range(3):
        await own.add_question(
            GUILD, quiz_id, MAKER, f"{n} {link}", link, ("a", "b", "c")
        )
    await own.submit(GUILD, quiz_id, MAKER)
    quiz = await own.get(GUILD, quiz_id)
    await own.decide(GUILD, quiz_id, quiz.revision, approve=True, staff_id=STAFF)
    safe = "\\[here\\](https://example.com)"

    match = Match(MODES["classic"], await _draw(quiz_id), [PLAYER], length=3)
    match.open_round()
    asked = render.question_embed(match, deadline=None).description
    helped = render.help_text(match, PLAYER, match.current, None)
    for text in (
        asked,
        helped,
        render.answer_text(match.current),
        screens.quiz_embed(quiz, 0).fields[0].value,
        topics.markdown_label(community.key_of(quiz_id)),
    ):
        assert safe in text
        assert "[here]" not in text
        assert "\\\\[" not in text  # escaped once, or the bracket is live again
    assert link in match.current.options  # a button shows the text as typed


@pytest.mark.asyncio
async def test_practice_needs_the_quiz_as_staff_approved_it(clean):
    quiz_id = await _approved()
    topic = community.key_of(quiz_id)
    asked = [q.question for q in await _draw(quiz_id)]

    async def practise():
        await quiz_service.check_unchanged(
            GUILD, policy=POLICY, topic=topic, channel=_Channel(), asked=asked
        )

    await practise()
    item = (await own.get(GUILD, quiz_id)).items[0].id
    await own.edit_question(
        GUILD, quiz_id, MAKER, item, "Changed?", "y", ("a", "b", "c")
    )
    with pytest.raises(QuizError, match="not approved"):
        await practise()
    await own.submit(GUILD, quiz_id, MAKER)
    quiz = await own.get(GUILD, quiz_id)
    await own.decide(GUILD, quiz_id, quiz.revision, approve=True, staff_id=STAFF)
    with pytest.raises(QuizError, match="was changed"):
        await practise()

    cog = _cog(community_channels=(CHANNEL,))
    solo_view = await menu.build_solo(
        cog,
        _member(PLAYER),
        GUILD,
        topic=topic,
        mode="classic",
        length=10,
        channel=_channel(_guild(GUILD)),
    )
    solo_view.mistakes = solo_view.match.questions[:1]
    menu.add_after_quiz_buttons(solo_view)
    await own.remove(GUILD, quiz_id, STAFF)
    press = _press(_member(PLAYER), _guild(GUILD), cog)
    press.channel = _channel(_guild(GUILD))
    await _buttons(solo_view)["Practise my mistakes"].callback(press)
    assert "gone" in _said(press)


@pytest.mark.asyncio
async def test_turning_pages_does_not_adopt_a_newer_text(clean):
    quiz_id = await _written(questions=4)
    await own.submit(GUILD, quiz_id, MAKER)
    staff = _member(STAFF, staff=True)
    cog = _cog()
    _, review = await screens.staff_quiz(staff, GUILD, cog, quiz_id)

    item = (await own.get(GUILD, quiz_id)).items[0].id
    await own.edit_question(
        GUILD, quiz_id, MAKER, item, "Sneaked in?", "y", ("a", "b", "c")
    )
    await own.submit(GUILD, quiz_id, MAKER)

    embed, review = _screen(await _click(review, "\u25b6", staff))
    embed, review = _screen(await _click(review, "\u25c0", staff))
    assert embed.fields[0].value == "Question 0?"
    press = await _click(review, "Approve", staff)
    assert "changed" in _said(press)
    assert (await own.get(GUILD, quiz_id)).status == community.WAITING
