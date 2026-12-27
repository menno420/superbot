"""Help Home embed copy tests.

After the routing-consistency PR, every hub row uses the same two-line
shape — purpose + typed entry command — with no ``Includes:`` line and
no internal metadata terms.
"""

from __future__ import annotations

from cogs.help_cog import build_categories_overview_embed


def test_no_includes_line_in_any_row():
    embed = build_categories_overview_embed(member_tier="owner")
    for field in embed.fields:
        assert "Includes:" not in field.value, (
            f"row {field.name!r} contains an Includes: line"
        )


def test_no_internal_metadata_terms():
    embed = build_categories_overview_embed(member_tier="owner")
    body = "\n".join(f.value for f in embed.fields)
    for term in ("primary_children", "cross_link_children", "parent_hub"):
        assert term not in body, f"internal term {term!r} leaked into Help Home"


def test_each_hub_row_has_uniform_two_line_shape():
    r"""Each hub row contains a one-line purpose followed by a
    ``→ \`!command\``` line. Pin the shape, not the exact wording.
    """
    embed = build_categories_overview_embed(member_tier="owner")
    for field in embed.fields:
        if "Advanced" in field.name:
            continue
        assert "→" in field.value, f"row {field.name!r} missing → entry line"
        lines = field.value.split("\n")
        assert len(lines) >= 2, f"row {field.name!r} has fewer than 2 lines"


def test_no_advanced_row_at_any_tier():
    # The redundant "All Commands / Advanced" row was removed (PR #1294).
    for tier in ("user", "moderator", "administrator", "owner"):
        embed = build_categories_overview_embed(member_tier=tier)
        names = [f.name for f in embed.fields]
        assert not any("Advanced" in n or "All Commands" in n for n in names), (
            f"Advanced row still present at tier={tier}"
        )


def test_admin_tier_sees_all_hubs():
    embed = build_categories_overview_embed(member_tier="administrator")
    names = [f.name for f in embed.fields]
    # Help-menu regrouping (PR #1290): the seven top-level sections. Settings /
    # Platform / Server Management are now Server & Admin children, not hubs.
    for label in (
        "Games",
        "Bloons TD 6",
        "Economy",
        "Moderation",
        "Community",
        "Utility",
        "Server & Admin",
    ):
        assert any(label in n for n in names), f"hub {label} missing for admin"


def test_user_tier_hides_admin_only_hubs():
    embed = build_categories_overview_embed(member_tier="user")
    names = [f.name for f in embed.fields]
    for label in ("Admin", "Settings", "Platform"):
        assert not any(label in n for n in names), (
            f"admin-only hub {label} leaked into user-tier Help Home"
        )


def test_restricted_help_uses_controls_in_both_layouts():
    from unittest.mock import MagicMock

    from cogs.help_cog import _can_reply_here
    from governance.models import GovernanceContext

    member = MagicMock()
    ctx = GovernanceContext(guild_id=1, member=member, channel_id=2)
    channel = member.guild.get_channel_or_thread.return_value
    permissions = channel.permissions_for.return_value
    permissions.send_messages = False
    permissions.send_messages_in_threads = True
    assert not _can_reply_here(ctx)
    for compact in (True, False):
        embed = build_categories_overview_embed(
            member_tier="user", compact=compact, show_prefix=_can_reply_here(ctx)
        )
        text = str(embed.to_dict())
        assert "!games" not in text
        assert "Find something" in text
        assert "Games" in text
        assert "Server & Admin" not in text
    permissions.send_messages = True
    assert _can_reply_here(ctx)
    thread = GovernanceContext(guild_id=1, member=member, channel_id=2, thread_id=3)
    permissions.send_messages_in_threads = False
    assert not _can_reply_here(thread)
    member.guild.get_channel_or_thread.assert_called_with(3)


def test_interaction_denial_survives_missing_or_stale_cache():
    from unittest.mock import MagicMock

    import discord

    from cogs.help_cog import _can_reply_here
    from governance.models import GovernanceContext

    permissions = discord.Permissions(
        send_messages=False, send_messages_in_threads=True
    )
    ctx = GovernanceContext(guild_id=1, channel_id=2)
    assert not _can_reply_here(ctx, permissions)
    member = MagicMock()
    ctx = GovernanceContext(guild_id=1, channel_id=2, member=member)
    cached = (
        member.guild.get_channel_or_thread.return_value.permissions_for.return_value
    )
    cached.send_messages = True
    assert not _can_reply_here(ctx, permissions)
    thread = GovernanceContext(guild_id=1, channel_id=2, thread_id=3)
    assert _can_reply_here(thread, permissions)
    permissions.send_messages_in_threads = False
    assert not _can_reply_here(thread, permissions)
    permissions.send_messages = True
    assert _can_reply_here(ctx, permissions)
    cached.send_messages = False
    assert not _can_reply_here(ctx, permissions)
