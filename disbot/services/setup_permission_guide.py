"""Owner-facing help keyed by discord.py flags, never an authorization source.

The setup evaluator chooses which flags matter. This catalogue only explains
their effect. Names follow Discord's client, including Timeout Members.
See https://docs.discord.com/developers/topics/permissions and the channel
and guild API references for the distinction between creation and edits.
"""

from __future__ import annotations

from dataclasses import dataclass

_CHANNEL = "Limit it to one channel in Edit Channel → Permissions → SuperBot."
_PARENT = "Use Edit Channel → Permissions → SuperBot on the parent channel."
_SERVER = "Server-wide only. Check Server Settings → Roles → SuperBot."
_CREATE = (
    "For creation, check Server Settings → Roles → SuperBot. "
    "For edits, check the target channel’s permissions."
)


@dataclass(frozen=True, slots=True)
class PermissionInfo:
    """Explain one permission without making a recommendation to grant it."""

    name: str
    purpose: str
    alternative: str
    scope: str

    def explain(self) -> str:
        """Return the body under the permission's name in the private guide."""
        return f"{self.purpose}\n{self.alternative}\n{self.scope}"


PERMISSIONS: dict[str, PermissionInfo] = {
    "view_channel": PermissionInfo(
        "View Channel",
        "SuperBot needs access to see this channel and its threads while using them. "
        "This can expose private conversations to the bot.",
        "Choose a channel it can already see. Keep private logs in a staff-only channel.",
        _CHANNEL,
    ),
    "send_messages": PermissionInfo(
        "Send Messages",
        "Lets SuperBot post ordinary replies, reminders and logs whenever they are due. "
        "It can also post without a member asking first.",
        "Choose another suitable channel. Sending in threads has its own permission.",
        _CHANNEL,
    ),
    "embed_links": PermissionInfo(
        "Embed Links",
        "Lets SuperBot send formatted cards for menus, polls and logs, "
        "and lets Discord show link previews. Needed whenever it posts a card.",
        "Plain text still works where supported. Use another channel for cards.",
        _CHANNEL,
    ),
    "attach_files": PermissionInfo(
        "Attach Files",
        "Lets SuperBot upload files, including pictures and charts, each time it sends them.",
        "Text and cards that do not use files can still work.",
        _CHANNEL,
    ),
    "read_message_history": PermissionInfo(
        "Read Message History",
        "Lets SuperBot fetch older messages, including those from before setup. "
        "Discord also requires it every time SuperBot adds a reaction.",
        "Use buttons or new messages where available. Keep polls in a suitable channel.",
        _CHANNEL,
    ),
    "add_reactions": PermissionInfo(
        "Add Reactions",
        "Lets SuperBot start new emoji reactions, including the choices on each poll. "
        "It also needs Read Message History.",
        "With history access it can still join existing reactions. Buttons work separately.",
        _CHANNEL,
    ),
    "send_messages_in_threads": PermissionInfo(
        "Send Messages in Threads",
        "Lets SuperBot post in accessible threads, including each Adventure turn. "
        "It still needs to see the parent channel and have access to the thread.",
        "Start an adventure in an ordinary channel where SuperBot can post.",
        _PARENT,
    ),
    "create_public_threads": PermissionInfo(
        "Create Public Threads",
        "Lets SuperBot start a thread under an Adventure invitation. "
        "Anyone who can see the channel can see the thread. "
        "Posting turns also needs Send Messages in Threads.",
        "Without thread creation, the adventure can stay in its original channel.",
        _PARENT,
    ),
    "create_private_threads": PermissionInfo(
        "Create Private Threads",
        "Lets a bot start private threads. Invited members and thread managers can see them. "
        "SuperBot does not need this for setup or channel-based tickets.",
        "Leave it off. A private thread is separate from a private ticket channel.",
        _PARENT,
    ),
    "manage_threads": PermissionInfo(
        "Manage Threads",
        "Allows archiving and deleting threads and seeing private threads in the channel. "
        "SuperBot does not need this for ordinary thread replies.",
        "Leave thread management to staff. Invite SuperBot where needed.",
        _PARENT,
    ),
    "manage_channels": PermissionInfo(
        "Manage Channels",
        "Lets SuperBot create a setup workspace, categories and log channels. "
        "It also allows editing and deleting channels. Needed for creation, "
        "and again for each private ticket channel it opens or removes.",
        "Use private setup and select existing channels for logs. Keep private tickets off "
        "until access is ready.",
        _CREATE,
    ),
    "manage_roles": PermissionInfo(
        "Manage Roles",
        "Lets SuperBot create, edit, delete and assign ordinary roles below its top role. "
        "Needed for each automatic assignment. It also lets the bot edit channel access.",
        "Choose existing roles for reference or assign them manually.",
        "For roles use Server Settings → Roles → SuperBot. In one channel, "
        "Manage Permissions only controls access there.",
    ),
    "manage_messages": PermissionInfo(
        "Manage Messages",
        "Lets SuperBot delete other people’s messages and remove reactions. "
        "Needed during cleanup and when replacing messages for speech effects.",
        "Keep original messages and let staff clean up manually.",
        _CHANNEL,
    ),
    "manage_webhooks": PermissionInfo(
        "Manage Webhooks",
        "Lets SuperBot create, inspect and delete channel webhooks. "
        "Speech effects use a webhook to repost with a custom name and avatar "
        "and need Manage Messages to remove the original.",
        "Leave speech effects off. Ordinary bot replies work without webhooks.",
        _CHANNEL,
    ),
    "view_audit_log": PermissionInfo(
        "View Audit Log",
        "Lets SuperBot see server-wide administrative activity by people and other bots. "
        "Needed to identify who made changes as they happen.",
        "Basic role-change logs can still show what changed without naming who did it.",
        _SERVER,
    ),
    "manage_guild": PermissionInfo(
        "Manage Server",
        "Lets the bot edit server settings. A staff command that checks your own "
        "Manage Server permission does not require the bot to have it too.",
        "Leave it off for setup. Staff can edit the server directly in Discord.",
        _SERVER,
    ),
    "moderate_members": PermissionInfo(
        "Timeout Members",
        "Lets SuperBot restrict chat, reactions and voice when applying a timeout. "
        "Targets must be below its top role. Owners and administrators are exempt.",
        "Staff can apply timeouts directly in Discord.",
        _SERVER,
    ),
    "kick_members": PermissionInfo(
        "Kick Members",
        "Lets SuperBot remove members below its top role when a kick is requested. "
        "They may return with an invitation. The owner is exempt.",
        "Leave kicks to staff. Other moderation actions have separate permissions.",
        _SERVER,
    ),
    "ban_members": PermissionInfo(
        "Ban Members",
        "Lets SuperBot block people from returning and remove recent messages during a ban. "
        "Members must be below its top role. The owner is exempt.",
        "Staff can ban directly in Discord. A timeout uses a separate permission.",
        _SERVER,
    ),
    "manage_expressions": PermissionInfo(
        "Manage Expressions",
        "Lets a bot edit or delete other people’s server emoji, stickers and soundboard sounds. "
        "SuperBot does not need this to add reactions.",
        "Leave it off. Staff can manage expressions directly in Discord.",
        _SERVER,
    ),
    "administrator": PermissionInfo(
        "Administrator",
        "Grants every server permission and bypasses channel restrictions, "
        "including on private channels. Role hierarchy still applies.",
        "Leave it off. Setup works with individual permissions. "
        "Review access for just the features you choose.",
        _SERVER,
    ),
}
