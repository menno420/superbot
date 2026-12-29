"""Final Review applies the rows it showed, once, and leaves the rest alone.

BUG-0037: a change staged after the review was opened disappeared.
BUG-0038: Retry repeated the changes that had already worked.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.setup_change_text import ChangeText
from services.setup_operations import (
    SetupOperation,
    SetupOperationBatchResult,
    SetupOperationResult,
    _reset_apply_inflight_for_tests,
)
from tests.support.draft_store import DraftStore
from views.setup.final_review import (
    FinalReviewView,
    OneByOneView,
    PartialApplyRecoveryView,
    load_final_review,
)

ROLE = SetupOperation("create_managed_role", "roles", resource_name="Helper")
RULE = SetupOperation(
    "add_automation_rule", "automation", automation_rule_name="weekly"
)
SETTING = SetupOperation(
    "set_setting", "moderation", setting_name="dm_on_action", value="true"
)
LATE = SetupOperation(
    "set_setting", "moderation", setting_name="require_reason", value="true"
)


@pytest.fixture(autouse=True)
def _no_lock_left():
    _reset_apply_inflight_for_tests()
    yield
    _reset_apply_inflight_for_tests()


def _owner():
    member = MagicMock(spec=discord.Member)
    member.id = 99
    member.guild = SimpleNamespace(owner_id=99)
    return member


def _press():
    interaction = MagicMock()
    interaction.user = _owner()
    interaction.guild_id = 1
    interaction.guild = MagicMock(id=1)
    interaction.message = MagicMock(id=100)
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.followup.edit_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.original_response = AsyncMock()
    return interaction


async def _describe(ops, _guild):
    return [ChangeText("Setup", op.kind, "off", "on") for op in ops]


class Bench:
    """The draft, what was applied, and which operations fail."""

    def __init__(self, *ops):
        self.store = DraftStore(*ops)
        self.ran: list[str] = []
        self.broken: set[str] = set()
        self.during = None
        self.complete = AsyncMock()
        self.describe = _describe

    async def apply(self, ops, **_kwargs):
        op = ops[0]
        self.ran.append(op.kind)
        if self.during:
            self.during()
            self.during = None
        ok = op.kind not in self.broken
        return SetupOperationBatchResult(
            [
                SetupOperationResult(
                    "applied" if ok else "failed",
                    op,
                    op.kind,
                    error=None if ok else "no",
                )
            ]
        )

    def patches(self):
        return (
            patch("views.setup.final_review.apply_operations", self.apply),
            patch("services.setup_draft.list_rows", self.store.list_rows),
            patch("services.setup_draft.discard", self.store.discard),
            patch("services.setup_session.mark_complete", self.complete),
            patch(
                "services.setup_session.resume_session", AsyncMock(return_value=None)
            ),
            patch("views.setup.final_review.describe_all", self.describe),
        )

    async def press(self, view, button="_apply"):
        interaction = _press()
        one, two, three, four, five, six = self.patches()
        with one, two, three, four, five, six:
            await getattr(view, button).callback(interaction)
        return interaction

    def left(self):
        return [row.op for row in self.store.rows]


def _shown(interaction):
    edit = interaction.followup.edit_message
    kwargs = (
        edit if edit.await_args else interaction.response.edit_message
    ).await_args.kwargs
    embed = kwargs["embed"]
    text = " ".join(
        [
            embed.title or "",
            embed.description or "",
            *(f"{f.name} {f.value}" for f in embed.fields),
        ]
    )
    return text.replace("**", ""), kwargs["view"]


@pytest.mark.asyncio
async def test_a_change_staged_after_opening_stays_and_is_mentioned():
    bench = Bench(SETTING)
    view = FinalReviewView(_owner(), rows=bench.store.rows)
    bench.store.stage(LATE)
    text, _ = _shown(await bench.press(view))
    assert bench.ran == ["set_setting"]
    assert bench.left() == [LATE]
    assert "1 newer change" in text
    assert "All set" not in text
    bench.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_change_staged_while_applying_stays_too():
    bench = Bench(SETTING)
    view = FinalReviewView(_owner(), rows=bench.store.rows)
    bench.during = lambda: bench.store.stage(LATE)
    text, _ = _shown(await bench.press(view))
    assert bench.left() == [LATE]
    assert "1 newer change" in text


@pytest.mark.asyncio
async def test_an_edited_change_is_shown_again_instead_of_applied():
    bench = Bench(SETTING, RULE)
    view = FinalReviewView(_owner(), rows=bench.store.rows)
    bench.store.edit(1, LATE)
    text, fresh = _shown(await bench.press(view))
    assert bench.ran == []
    assert "changed since you opened" in text
    assert isinstance(fresh, FinalReviewView)
    assert fresh.ops == [LATE, RULE]


@pytest.mark.asyncio
async def test_an_edit_while_applying_is_kept():
    bench = Bench(SETTING)
    view = FinalReviewView(_owner(), rows=bench.store.rows)
    bench.during = lambda: bench.store.edit(1, LATE)
    await bench.press(view)
    assert bench.left() == [LATE]


@pytest.mark.asyncio
async def test_a_second_open_review_cannot_apply_the_same_rows_again():
    bench = Bench(ROLE)
    first = FinalReviewView(_owner(), rows=bench.store.rows)
    second = FinalReviewView(_owner(), rows=bench.store.rows)
    await bench.press(first)
    await bench.press(second)
    assert bench.ran == ["create_managed_role"]


@pytest.mark.asyncio
async def test_retry_runs_only_what_did_not_work():
    bench = Bench(ROLE, RULE, SETTING)
    bench.broken = {"set_setting"}
    text, recovery = _shown(
        await bench.press(FinalReviewView(_owner(), rows=bench.store.rows))
    )
    assert isinstance(recovery, PartialApplyRecoveryView)
    assert bench.left() == [SETTING]
    bench.ran.clear()
    bench.broken = set()
    await bench.press(recovery, "_retry")
    assert bench.ran == ["set_setting"]
    assert bench.left() == []
    bench.complete.assert_awaited_once_with(1)


@pytest.mark.asyncio
async def test_leaving_one_out_drops_only_that_one():
    bench = Bench(SETTING, RULE)
    texts = await _describe([SETTING, RULE], None)
    view = OneByOneView(_owner(), rows=bench.store.rows, texts=texts, at=1)
    await bench.press(view, "_leave_out")
    assert bench.left() == [SETTING]
    assert bench.ran == []


@pytest.mark.asyncio
async def test_a_change_that_was_already_so_is_not_called_live():
    bench = Bench(SETTING, RULE)
    same = ChangeText("Setup", "same", "on", "on", changes=False)
    new = ChangeText("Setup", "new", "off", "on")
    bench.describe = AsyncMock(return_value=[same, new])
    view = FinalReviewView(_owner(), rows=bench.store.rows, texts=[same, new])
    assert view._apply.label == "Apply 1 change"
    await bench.press(view)
    assert view.summary.applied == ["new"]
    assert bench.left() == []


@pytest.mark.asyncio
async def test_finish_anyway_drops_only_the_failed_ones():
    bench = Bench(SETTING)
    bench.broken = {"set_setting"}
    _, recovery = _shown(
        await bench.press(FinalReviewView(_owner(), rows=bench.store.rows))
    )
    bench.store.stage(LATE)
    text, _ = _shown(await bench.press(recovery, "_finish_anyway"))
    assert bench.left() == [LATE]
    assert "1 newer change" in text
    bench.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_nothing_runs_when_the_draft_cannot_be_read():
    bench = Bench(SETTING)
    view = FinalReviewView(_owner(), rows=bench.store.rows)
    bench.store.list_rows = AsyncMock(side_effect=RuntimeError("down"))
    interaction = await bench.press(view)
    assert bench.ran == []
    assert "Nothing was applied" in str(interaction.response.send_message.await_args)


@pytest.mark.asyncio
async def test_opening_without_the_draft_says_so_instead_of_empty():
    with patch(
        "services.setup_draft.list_rows", AsyncMock(side_effect=RuntimeError("down"))
    ):
        embed, view = await load_final_review(_owner(), MagicMock(id=1))
    assert "could not read" in embed.title
    apply = next(c for c in view.children if c.custom_id == "setup_final_review:apply")
    assert apply.disabled


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["legacy_kv", "default"])
async def test_clear_the_list_never_writes_or_pins_an_inherited_value(source):
    from services.setup_change_text import describe_all

    bench = Bench(SETTING)
    bench.describe = describe_all
    with patch(
        "services.settings_resolution.resolve_setting",
        AsyncMock(return_value=SimpleNamespace(value=True, provenance=source)),
    ):
        view = FinalReviewView(
            _owner(),
            rows=bench.store.rows,
            texts=await describe_all([SETTING], _press().guild),
        )
        assert view._apply.label == "Clear the list"
        await bench.press(view)
    assert bench.ran == []
    assert bench.left() == []


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True])
async def test_new_explicit_off_after_preview_protects_the_whole_batch(retry):
    from services.setup_change_text import describe_all

    bench = Bench(SETTING, LATE)
    bench.describe = describe_all
    current = SimpleNamespace(value=False, provenance="default")
    with patch(
        "services.settings_resolution.resolve_setting", AsyncMock(return_value=current)
    ):
        view = FinalReviewView(
            _owner(),
            rows=bench.store.rows,
            texts=await describe_all([SETTING, LATE], _press().guild),
        )
        if retry:
            bench.broken.add(SETTING.kind)
            _, view = _shown(await bench.press(view))
            assert isinstance(view, PartialApplyRecoveryView)
            bench.ran.clear()
            bench.broken.clear()
        current.provenance = "legacy_kv"
        text, fresh = _shown(await bench.press(view, "_retry" if retry else "_apply"))
    assert not bench.ran and bench.left() == [SETTING, LATE]
    assert "Nothing was applied" in text
    assert isinstance(fresh, FinalReviewView)


@pytest.mark.asyncio
async def test_two_missing_channels_are_different_even_when_their_labels_match():
    from services.setup_change_text import describe_all

    op = SetupOperation("clear_binding", "logging", binding_name="members")
    bench = Bench(op)
    bench.describe = describe_all
    guild = _press().guild
    guild.get_channel.return_value = None
    row = {"target_id": 41}
    with patch("utils.db.bindings.get_one", AsyncMock(return_value=row)):
        view = FinalReviewView(
            _owner(), rows=bench.store.rows, texts=await describe_all([op], guild)
        )
        row["target_id"] = 42
        await bench.press(view)
    assert not bench.ran and bench.left() == [op]


@pytest.mark.asyncio
async def test_two_failed_reads_do_not_count_as_matching_server_state():
    from services.setup_change_text import describe_all

    bench = Bench(SETTING)
    bench.describe = describe_all
    with patch("services.settings_resolution.resolve_setting", AsyncMock(side_effect=OSError)):
        view = FinalReviewView(_owner(), rows=bench.store.rows,
                               texts=await describe_all([SETTING], _press().guild))
        interaction = await bench.press(view)
    assert "Nothing was applied" in str(interaction.response.send_message.await_args)
    assert not bench.ran and bench.left() == [SETTING]


@pytest.mark.asyncio
async def test_retry_pairs_each_failed_row_with_its_preview_in_apply_order():
    bench = Bench(RULE, SETTING)
    bench.broken = {RULE.kind, SETTING.kind}
    view = FinalReviewView(_owner(), rows=bench.store.rows, texts=await _describe([RULE, SETTING], None))
    _, retry = _shown(await bench.press(view))
    bench.broken.clear()
    bench.ran.clear()
    await bench.press(retry, "_retry")
    assert bench.ran == [SETTING.kind, RULE.kind]
    assert not bench.left()
