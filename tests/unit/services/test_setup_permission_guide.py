"""The private guide uses real Discord flags and offers a narrower path."""

import discord
import pytest

from core.runtime.refusals import permission_names
from services.setup_permission_guide import PERMISSIONS


@pytest.mark.parametrize("flag", ["manage_roles", "manage_channels"])
def test_zero_permission_install_without_a_managed_role(flag):
    scope = PERMISSIONS[flag].scope
    assert "create a role" in scope and "only to SuperBot" in scope


def test_guide_covers_the_supported_discord_flags_without_alias_duplicates():
    required = """
        view_channel send_messages embed_links attach_files read_message_history
        add_reactions send_messages_in_threads create_public_threads
        create_private_threads manage_threads manage_channels manage_roles
        manage_messages manage_webhooks view_audit_log manage_guild
        moderate_members kick_members ban_members manage_expressions administrator
    """
    assert set(required.split()) <= PERMISSIONS.keys()
    assert len({discord.Permissions.VALID_FLAGS[key] for key in PERMISSIONS}) == len(
        PERMISSIONS
    )
    assert len({entry.name for entry in PERMISSIONS.values()}) == len(PERMISSIONS)


@pytest.mark.parametrize("flag", PERMISSIONS)
def test_explanation_fits_a_small_discord_screen_and_offers_an_alternative(flag):
    info = PERMISSIONS[flag]
    assert info.name and info.purpose and info.alternative and info.scope
    assert info.explain().splitlines() == [info.purpose, info.alternative, info.scope]
    assert len(info.explain()) <= 450
    assert "Edit Channel" in info.scope or "Server Settings" in info.scope
    assert "Administrator" not in info.explain()


@pytest.mark.parametrize("flag", ["manage_guild", "moderate_members", "administrator"])
def test_client_names_match_the_existing_command_refusals(flag):
    assert permission_names([flag]) == f"**{PERMISSIONS[flag].name}**"


def test_scope_and_hierarchy_are_visible_even_when_access_is_broad():
    admin = PERMISSIONS["administrator"]
    assert "bypasses channel restrictions" in admin.purpose
    assert "Leave it off" in admin.alternative
    for flag in ("manage_roles", "kick_members", "ban_members", "moderate_members"):
        assert "below its top role" in PERMISSIONS[flag].purpose
    assert "Read Message History" in PERMISSIONS["add_reactions"].purpose
    assert "private threads" in PERMISSIONS["manage_threads"].purpose
    assert "parent channel" in PERMISSIONS["send_messages_in_threads"].scope
