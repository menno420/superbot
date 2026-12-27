"""Unit tests for services.setup_change_plan + preflight_operations — PR-04a."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.setup_change_plan import (
    ABSENT,
    UNKNOWN,
    ChangePlanEntry,
    ChangeValue,
)
from services.setup_operations import (
    SetupOperation,
    is_preflight_enabled,
    preflight_operations,
)

# ---------------------------------------------------------------------------
# ChangeValue / sentinels
# ---------------------------------------------------------------------------


class TestChangeValue:
    def test_value_kind_default(self):
        cv = ChangeValue(kind="value", value=42)
        assert cv.kind == "value"
        assert cv.value == 42
        assert repr(cv) == "42"

    def test_absent_singleton_repr(self):
        assert ABSENT.kind == "absent"
        assert "ABSENT" in repr(ABSENT)

    def test_unknown_singleton_repr(self):
        assert UNKNOWN.kind == "unknown"
        assert "UNKNOWN" in repr(UNKNOWN)

    def test_default_kind_is_value(self):
        cv = ChangeValue()
        assert cv.kind == "value"
        assert cv.value is None


# ---------------------------------------------------------------------------
# Feature flag toggle
# ---------------------------------------------------------------------------


class TestPreflightFlag:
    """PR-04b: default flipped to on; explicit off-values opt out."""

    @pytest.mark.parametrize("val", ["1", "true", "TRUE", "yes", "on"])
    def test_truthy_values_enable(self, val: str):
        with patch.dict("os.environ", {"SETUP_PREFLIGHT_DIFF": val}):
            assert is_preflight_enabled() is True


def _now(value):
    """The settings resolver, answering that the setting has *value* now."""
    return AsyncMock(return_value=SimpleNamespace(value=value))


@pytest.mark.asyncio
async def test_the_current_value_is_read_under_the_key_it_is_stored_with():
    """``moderation.dm_on_action`` is stored as ``moderation_dm_on_action``."""
    spec = SimpleNamespace(
        name="dm_on_action",
        settings_key="moderation_dm_on_action",
        value_type=bool,
        default=False,
        validator=None,
        allowed_values=(),
    )
    stored = AsyncMock(return_value="true")
    with (
        patch("services.settings_resolution._find_spec", return_value=spec),
        patch("utils.guild_config_accessors.get_setting_value", stored),
    ):
        op = SetupOperation("set_setting", "moderation", setting_name="dm_on_action", value="true")
        entry = (await preflight_operations([op], guild=_guild()))[0]
    assert stored.await_args.args[1] == "moderation_dm_on_action"
    assert entry.current.value is True
    assert entry.would_change is False


@pytest.mark.asyncio
async def test_an_unknown_setting_is_not_called_empty():
    op = SetupOperation("set_setting", "nowhere", setting_name="nothing", value="1")
    with patch("services.settings_resolution._find_spec", return_value=None):
        entry = (await preflight_operations([op], guild=_guild()))[0]
    assert entry.current.kind == "unknown"


# ---------------------------------------------------------------------------
# preflight_operations — per-op-kind diff coverage
# ---------------------------------------------------------------------------


def _guild(gid: int = 100) -> SimpleNamespace:
    return SimpleNamespace(id=gid)


@pytest.mark.asyncio
async def test_preflight_bind_channel_existing_match_no_change():
    op = SetupOperation(
        kind="bind_channel",
        subsystem="logging",
        binding_name="mod_channel",
        target_id=42,
        target_kind="channel",
    )
    fake_row = {"target_id": 42, "status": "bound", "kind": "channel"}
    with patch(
        "utils.db.bindings.get_one",
        new=AsyncMock(return_value=fake_row),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert len(entries) == 1
    e = entries[0]
    assert e.current.kind == "value"
    assert e.current.value == 42
    assert e.proposed.value == 42
    assert e.would_change is False
    assert e.read_error is None


@pytest.mark.asyncio
async def test_preflight_bind_channel_existing_different_target_changes():
    op = SetupOperation(
        kind="bind_channel",
        subsystem="logging",
        binding_name="mod_channel",
        target_id=99,
        target_kind="channel",
    )
    fake_row = {"target_id": 42, "status": "bound", "kind": "channel"}
    with patch(
        "utils.db.bindings.get_one",
        new=AsyncMock(return_value=fake_row),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].would_change is True
    assert entries[0].current.value == 42
    assert entries[0].proposed.value == 99


@pytest.mark.asyncio
async def test_preflight_bind_channel_absent_current_marks_change():
    op = SetupOperation(
        kind="bind_channel",
        subsystem="logging",
        binding_name="mod_channel",
        target_id=99,
    )
    with patch(
        "utils.db.bindings.get_one",
        new=AsyncMock(return_value=None),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].current.kind == "absent"
    assert entries[0].would_change is True


@pytest.mark.asyncio
async def test_preflight_bind_read_error_isolated_to_entry():
    """A raising adapter populates read_error; the batch continues."""
    op_bad = SetupOperation(
        kind="bind_channel",
        subsystem="logging",
        binding_name="mod_channel",
        target_id=1,
    )
    op_good = SetupOperation(
        kind="bind_role",
        subsystem="logging",
        binding_name="mod_role",
        target_id=2,
    )
    call_count = {"n": 0}

    async def flaky(*args, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("db down")
        return None

    with patch("utils.db.bindings.get_one", side_effect=flaky):
        entries = await preflight_operations([op_bad, op_good], guild=_guild())
    assert len(entries) == 2
    assert entries[0].read_error is not None
    assert "RuntimeError" in entries[0].read_error
    assert entries[1].read_error is None


@pytest.mark.asyncio
async def test_preflight_clear_binding_existing_row_changes():
    op = SetupOperation(
        kind="clear_binding",
        subsystem="logging",
        binding_name="mod_channel",
    )
    fake_row = {"target_id": 42, "status": "bound", "kind": "channel"}
    with patch(
        "utils.db.bindings.get_one",
        new=AsyncMock(return_value=fake_row),
    ):
        entries = await preflight_operations([op], guild=_guild())
    e = entries[0]
    assert e.current.value == 42
    assert e.proposed.kind == "absent"
    assert e.would_change is True


@pytest.mark.asyncio
async def test_preflight_clear_binding_absent_row_is_noop():
    op = SetupOperation(
        kind="clear_binding",
        subsystem="logging",
        binding_name="mod_channel",
    )
    with patch(
        "utils.db.bindings.get_one",
        new=AsyncMock(return_value=None),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].current.kind == "absent"
    assert entries[0].proposed.kind == "absent"
    assert entries[0].would_change is False


@pytest.mark.asyncio
async def test_preflight_set_setting_equal_value_is_noop():
    op = SetupOperation(
        kind="set_setting",
        subsystem="xp",
        setting_name="threshold",
        value="100",
    )
    with patch(
        "services.settings_resolution.resolve_setting",
        new=_now("100"),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].current.value == "100"
    assert entries[0].would_change is False


@pytest.mark.asyncio
async def test_preflight_set_setting_different_value_changes():
    op = SetupOperation(
        kind="set_setting",
        subsystem="xp",
        setting_name="threshold",
        value="200",
    )
    with patch(
        "services.settings_resolution.resolve_setting",
        new=_now("100"),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].would_change is True


@pytest.mark.asyncio
async def test_preflight_set_cog_routing_equal_is_noop():
    # The production draft shape (services/cog_routing_profiles._routing_op).
    op = SetupOperation(
        kind="set_cog_routing",
        subsystem="cog_routing",
        target_id=12345,
        target_kind="channel",
        value="economy",
        metadata={"enabled": "true"},
    )
    with patch(
        "services.command_routing.is_cog_enabled",
        new=AsyncMock(return_value=True),
    ):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].would_change is False


@pytest.mark.asyncio
async def test_preflight_unknown_kind_marks_no_adapter():
    op = SetupOperation(kind="bogus_kind", subsystem="logging")
    entries = await preflight_operations([op], guild=_guild())
    assert entries[0].preflight_skipped_reason == "unknown_op_kind"


@pytest.mark.asyncio
async def test_preflight_create_channel_is_compared():
    op = SetupOperation(
        kind="create_channel",
        subsystem="logging",
        resource_name="mod-log",
    )
    with patch("utils.db.bindings.get_one", new=AsyncMock(return_value=None)):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].preflight_skipped_reason is None


@pytest.mark.asyncio
async def test_preflight_propagates_risk_and_rollback_metadata():
    op = SetupOperation(
        kind="set_setting",
        subsystem="xp",
        setting_name="threshold",
        value="100",
        metadata={
            "risk": "high",
            "rollback_note": "revert to legacy default",
        },
    )
    with patch("services.settings_resolution.resolve_setting", new=_now("100")):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].risk == "high"
    assert entries[0].rollback_note == "revert to legacy default"


@pytest.mark.asyncio
async def test_preflight_entry_carries_op_back():
    op = SetupOperation(
        kind="bind_channel",
        subsystem="logging",
        binding_name="mod_channel",
        target_id=1,
    )
    with patch("utils.db.bindings.get_one", new=AsyncMock(return_value=None)):
        entries = await preflight_operations([op], guild=_guild())
    assert entries[0].op is op
    assert entries[0].label  # non-empty


# ---------------------------------------------------------------------------
# PR-04a (review fix) — normalized comparison via values_equivalent
# ---------------------------------------------------------------------------


from services.setup_change_plan import values_equivalent  # noqa: E402


class TestValuesEquivalent:
    """Pin the normalization table used by _preflight_set_setting.

    The DB stores settings as TEXT but operators stage them via the
    wizard as Python-typed values (bool, int, etc.).  Naive ``str()``
    comparison would either hide real type mismatches or surface false
    diffs; ``values_equivalent`` collapses common equivalent forms.
    """

    # ---- Equivalence cases (must be True) -------------------------------

    @pytest.mark.parametrize(
        ("current", "proposed"),
        [
            (None, None),
            ("", None),
            ("None", None),
            ("null", None),
            ("  ", None),
            # Word-like bool tokens → bool.
            (True, "true"),
            (True, "True"),
            (True, "yes"),
            (True, "ON"),
            (False, "false"),
            (False, "no"),
            (False, "off"),
            # Numeric strings → int.  ``"0"``/``"1"`` are intentionally
            # parsed as int (not bool) so they collapse with int 0/1
            # rather than bool False/True — see
            # ``test_strict_bool_int_separation`` below for the
            # rationale (operator-safe correctness over convenience).
            (1, "1"),
            (100, "100"),
            (0, "0"),
            ("abc", "ABC"),
            ("abc", " abc "),
        ],
    )
    def test_equivalent_pairs(self, current, proposed):
        assert values_equivalent(current, proposed) is True, (
            f"{current!r} should compare equal to {proposed!r}"
        )
        # Must be symmetric.
        assert values_equivalent(proposed, current) is True, (
            f"Equality must be symmetric: {proposed!r} vs {current!r}"
        )

    # ---- Type-sensitive mismatches (must be False) ----------------------

    @pytest.mark.parametrize(
        ("current", "proposed"),
        [
            # Note: "" → None is *intentionally equivalent* (the DB
            # layer stores unset values as the empty string for some
            # keys).  See test_equivalent_pairs above.
            (None, "abc"),
            (True, False),
            (True, "garbage"),
            (1, 2),
            (1, "2"),
            ("abc", "def"),
            (None, 0),  # None != 0 — different observable state
            (None, False),  # None != False — distinct unset vs unchecked
        ],
    )
    def test_type_sensitive_mismatches(self, current, proposed):
        assert values_equivalent(current, proposed) is False, (
            f"{current!r} must NOT compare equal to {proposed!r}"
        )

    # ---- Strict bool/int separation -------------------------------------
    #
    # Python evaluates ``True == 1`` and ``False == 0`` as ``True`` (bool
    # is a subclass of int).  Without the strict-bool guard in
    # ``values_equivalent``, a stored numeric setting would collapse with
    # a staged boolean and the operator would see a misleading "no
    # change" render.  Pin the policy here so a future contributor
    # cannot accidentally re-introduce the collapse.

    @pytest.mark.parametrize(
        ("current", "proposed"),
        [
            (False, 0),
            (True, 1),
            (0, False),
            (1, True),
            ("0", False),  # "0" → int 0; False → bool False; differ
            ("1", True),  # "1" → int 1; True → bool True; differ
            ("yes", 1),  # "yes" → bool True; 1 → int 1; differ
            ("no", 0),  # "no" → bool False; 0 → int 0; differ
        ],
    )
    def test_strict_bool_int_separation(self, current, proposed):
        """Bool/int must NOT collapse.  Operator-safe correctness: a
        false no-op (rendered as "no change" when state would change)
        is worse than a false diff (operator sees noise but no harm
        done).  When in doubt, the renderer should show the diff."""
        assert values_equivalent(current, proposed) is False, (
            f"{current!r} vs {proposed!r} must NOT be equivalent — "
            "Python's True == 1 would otherwise hide a real "
            "type-mismatch in the preflight render."
        )
        assert values_equivalent(proposed, current) is False, (
            "Strict bool/int check must be symmetric."
        )

    def test_bool_vs_string_int_form_is_mismatch(self):
        """Concrete demonstration: a setting stored as numeric ``"1"``
        and a staged boolean ``True`` are NOT equivalent — they
        represent different observable values even though Python's
        ``True == 1`` evaluates to True."""
        assert values_equivalent(True, "1") is False
        assert values_equivalent("1", True) is False
        assert values_equivalent(False, "0") is False
        assert values_equivalent("0", False) is False


# ---------------------------------------------------------------------------
# PR-04a (review fix) — preflight set_setting normalized comparison
# ---------------------------------------------------------------------------


class TestPreflightSetSettingNormalized:
    """Integration: _preflight_set_setting consumes values_equivalent."""

    @pytest.mark.asyncio
    async def test_bool_true_vs_string_true_is_noop(self):
        op = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="enabled",
            value=True,
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("true")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is False

    @pytest.mark.asyncio
    async def test_int_vs_string_int_is_noop(self):
        op = SetupOperation(
            kind="set_setting",
            subsystem="xp",
            setting_name="threshold",
            value=100,
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("100")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is False

    @pytest.mark.asyncio
    async def test_empty_string_vs_none_is_noop(self):
        op = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="channel",
            value=None,
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is False

    @pytest.mark.asyncio
    async def test_real_type_change_still_detected(self):
        """``True`` → ``False`` (or string-equivalents) MUST surface."""
        op = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="enabled",
            value=False,
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("true")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is True

    @pytest.mark.asyncio
    async def test_int_to_different_int_still_detected(self):
        op = SetupOperation(
            kind="set_setting",
            subsystem="xp",
            setting_name="threshold",
            value=200,
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("100")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is True

    @pytest.mark.asyncio
    async def test_string_change_detected(self):
        op = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="prefix",
            value="warn",
        )
        with patch("services.settings_resolution.resolve_setting", new=_now("info")):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is True

    @pytest.mark.asyncio
    async def test_missing_current_value_marks_change(self):
        """None current vs concrete proposed = change."""
        op = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="channel",
            value="123456",
        )
        with patch("services.settings_resolution.resolve_setting", new=_now(None)):
            entries = await preflight_operations([op], guild=_guild())
        assert entries[0].would_change is True

    @pytest.mark.asyncio
    async def test_multi_op_batch_evaluates_each_independently(self):
        """A no-op and a real change in the same batch render
        differently; the normalizer is per-entry."""
        noop = SetupOperation(
            kind="set_setting",
            subsystem="xp",
            setting_name="threshold",
            value=100,
        )
        change = SetupOperation(
            kind="set_setting",
            subsystem="logging",
            setting_name="enabled",
            value=False,
        )

        # Distinct return values for distinct settings; the side_effect
        # is invoked once per setting.
        async def resolve(_gid, subsystem, _name):
            return SimpleNamespace(value={"xp": 100, "logging": True}[subsystem])

        with patch("services.settings_resolution.resolve_setting", resolve):
            entries = await preflight_operations([noop, change], guild=_guild())
        assert entries[0].would_change is False
        assert entries[1].would_change is True


# ---------------------------------------------------------------------------
# PR-04b — default-on + format_change_plan_lines
# ---------------------------------------------------------------------------


class TestPreflightDefaultOn:
    def test_default_when_env_unset_is_on(self):
        import os

        os.environ.pop("SETUP_PREFLIGHT_DIFF", None)
        assert is_preflight_enabled() is True

    @pytest.mark.parametrize("val", ["0", "false", "no", "off", "FALSE"])
    def test_explicit_off_disables(self, val: str):
        with patch.dict("os.environ", {"SETUP_PREFLIGHT_DIFF": val}):
            assert is_preflight_enabled() is False

    @pytest.mark.parametrize("val", ["", "1", "true", "garbage"])
    def test_truthy_or_unrecognised_values_remain_on(self, val: str):
        with patch.dict("os.environ", {"SETUP_PREFLIGHT_DIFF": val}):
            assert is_preflight_enabled() is True


# ---------------------------------------------------------------------------
# PR-04b (review fix) — render_change_plan enforces Discord field limit
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# PR-04b (review fix) — degenerate field_limit edge cases
# ---------------------------------------------------------------------------
