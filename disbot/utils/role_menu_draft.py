"""What somebody is putting together before a role menu exists.

Pure state without Discord calls or a database, so Discord and the website can
show the same preview. A role that is not in the server yet has no ``role_id``:
it is only made when the menu is posted.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from utils import role_menu_presentation as presentation

#: Discord allows 25 choices in a list and 25 buttons under a message.
MAX_MENU_ROLES = 25

#: How many roles a member may pick: the rule, its name and what it means.
MENU_RULES = (
    ("one", "One", "Choosing another swaps it."),
    ("any", "As many as they like", "They can also give a role back."),
    ("2", "Two at most", ""),
    ("3", "Three at most", ""),
    ("5", "Five at most", ""),
    ("keep", "They keep what they pick", "Nobody can take it off here."),
)

#: What ``set_rule`` takes, besides ``one``, ``any`` and ``keep``.
_MOST = re.compile(r"[1-9]|1\d|2[0-5]")
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
_OWN_EMOJI = re.compile(r"<a?:\w{2,32}:\d{15,20}>")

# What makes a role a staff role. A member who could pick it would get this power.
STAFF_POWERS: tuple[tuple[str, str], ...] = (
    ("administrator", "can do everything"),
    ("manage_guild", "can manage the server"),
    ("manage_roles", "can manage roles"),
    ("manage_channels", "can manage channels"),
    ("manage_webhooks", "can manage webhooks"),
    ("ban_members", "can ban members"),
    ("kick_members", "can kick members"),
    ("moderate_members", "can time out members"),
    ("manage_messages", "can delete messages"),
    ("manage_threads", "can manage threads"),
    ("view_audit_log", "can read the audit log"),
    ("manage_events", "can manage server events"),
    ("manage_expressions", "can manage server expressions"),
    ("view_guild_insights", "can see server insights"),
    ("view_creator_monetization_analytics", "can see monetization analytics"),
    ("pin_messages", "can pin messages"),
    ("manage_nicknames", "can rename members"),
    ("mute_members", "can mute members"),
    ("deafen_members", "can deafen members"),
    ("move_members", "can move members"),
    ("mention_everyone", "can ping everyone"),
)


# Without such a right it can still open the private channels of the staff.
_STAFF_NAME = re.compile(
    r"\b(staff|mods?|moderators?|admins?|administrators?|owners?)\b", re.IGNORECASE
)


def staff_permissions(role: object) -> tuple[str, ...]:
    """Actual staff powers, strongest first. A name alone grants no permission."""
    perms = getattr(role, "permissions", None)
    return tuple(
        words for name, words in STAFF_POWERS if getattr(perms, name, False) is True
    )


def staff_power(role: object) -> str | None:
    """The strongest thing *role* may do that ordinary members may not, in words."""
    if powers := staff_permissions(role):
        return powers[0]
    if _STAFF_NAME.search(str(getattr(role, "name", ""))):
        return "looks like a staff role, which may open private channels"
    return None


@dataclass(frozen=True)
class DraftRole:
    """One role of the menu; ``role_id`` is ``None`` until it exists."""

    name: str
    role_id: int | None = None
    emoji: str | None = None
    color: str = "#99aab5"
    secondary: str | None = None
    # Draft-local identity survives with_id() but is never stored or sent to clients.
    choice_token: object = field(default_factory=object, compare=False, repr=False)

    @property
    def is_new(self) -> bool:
        return self.role_id is None

    def same_as(self, other: DraftRole) -> bool:
        """Whether both stand for one role in the server."""
        if self.role_id is not None or other.role_id is not None:
            return self.role_id == other.role_id
        return self.name.casefold() == other.name.casefold()


@dataclass
class RoleMenuDraft:
    """Everything a role menu is made of, with the same names as its database row."""

    title: str = "Pick your roles"
    description: str | None = None
    style: str = "dropdown"
    mode: str = "normal"
    max_roles: int = 0
    theme: str = presentation.DEFAULT_THEME_KEY
    template: str | None = None
    card_template: str | None = None
    card_text: str | None = None
    hide_title: bool = False
    hide_banner_title: bool = False
    show_counts: bool = False
    roles: list[DraftRole] = field(default_factory=list)

    @classmethod
    def from_menu(cls, menu: dict[str, Any], options: Iterable[Any]) -> RoleMenuDraft:
        """The draft of a saved menu, with the emoji its options already have."""
        return cls(
            title=menu["title"],
            description=menu.get("description"),
            style=menu.get("style") or "dropdown",
            mode=menu.get("mode") or "normal",
            max_roles=int(menu.get("max_roles") or 0),
            theme=menu.get("theme") or presentation.DEFAULT_THEME_KEY,
            template=menu.get("template"),
            card_template=menu.get("card_template"),
            card_text=menu.get("card_text"),
            hide_title=bool(menu.get("hide_title")),
            hide_banner_title=bool(menu.get("hide_banner_title")),
            show_counts=bool(menu.get("show_counts")),
            roles=[
                DraftRole(
                    name=getattr(o, "label", None) or "role",
                    role_id=int(o.role_id),
                    emoji=getattr(o, "emoji", None),
                )
                for o in options
            ],
        )

    @classmethod
    def from_json(cls, data: Any) -> RoleMenuDraft:
        """The draft a web page sends, or a :class:`DraftError` in plain words."""
        if not isinstance(data, dict):
            raise DraftError("reload the page and try again")
        draft = cls(
            title=_text(data, "title", 100) or "Pick your roles",
            description=_text(data, "description", 2000) or None,
            template=None,
            card_text=_text(data, "card_text", 80) or None,
            hide_title=data.get("hide_title") is True,
            hide_banner_title=data.get("hide_banner_title") is True,
            show_counts=data.get("show_counts") is True,
        )
        style, theme = data.get("style"), data.get("theme")
        card, rule = data.get("card_template") or None, str(data.get("rule"))
        if (
            style not in ("dropdown", "button")
            or theme not in {t.key for t in presentation.themes()}
            or card not in {None, *(c.key for c in presentation.card_templates())}
            or not (rule in ("one", "any", "keep") or _MOST.fullmatch(rule))
        ):
            raise DraftError("reload the page and try again")
        draft.style, draft.theme, draft.card_template = style, theme, card
        draft.set_rule(rule)
        roles = data.get("roles")
        if not isinstance(roles, list):
            raise DraftError("reload the page and try again")
        for role in map(_role_from_json, roles):
            if not draft.has(role) and not draft.add(role):
                raise DraftError(f"a menu holds {MAX_MENU_ROLES} roles at most")
        return draft

    def as_json(self) -> dict[str, Any]:
        """What a web page shows and sends back; ids are strings for the browser."""
        return {
            "title": self.title,
            "description": self.description or "",
            "style": self.style,
            "rule": self.rule,
            "theme": self.theme,
            "card_template": self.card_template or "",
            "card_text": self.card_text or "",
            "hide_title": self.hide_title,
            "hide_banner_title": self.hide_banner_title,
            "show_counts": self.show_counts,
            "roles": [
                {
                    "id": str(role.role_id) if role.role_id else "",
                    "name": role.name,
                    "emoji": role.emoji or "",
                    "color": role.color,
                    "secondary": role.secondary or "",
                }
                for role in self.roles
            ],
        }

    @property
    def new_roles(self) -> list[DraftRole]:
        return [role for role in self.roles if role.is_new]

    def has(self, role: DraftRole) -> bool:
        return any(role.same_as(mine) for mine in self.roles)

    def add(self, role: DraftRole) -> bool:
        """Add *role*; ``False`` when it is in the menu already or the menu is full."""
        if self.has(role) or len(self.roles) >= MAX_MENU_ROLES:
            return False
        self.roles.append(role)
        return True

    def drop(self, role: DraftRole) -> None:
        self.roles = [mine for mine in self.roles if not role.same_as(mine)]

    def set_rule(self, rule: str) -> None:
        """``one``, ``any``, ``keep`` or the highest number a member may hold."""
        self.mode = {"one": "unique", "keep": "verify"}.get(rule, "normal")
        self.max_roles = int(rule) if rule.isdigit() else 0

    @property
    def rule(self) -> str:
        if self.mode == "unique":
            return "one"
        if self.mode == "verify":
            return "keep"
        return str(self.max_roles) if self.max_roles else "any"

    @property
    def rule_words(self) -> str:
        fixed = {"one": "Pick one", "keep": "Keep for good", "any": "Pick any"}
        return fixed.get(self.rule) or f"Up to {self.max_roles}"

    def menu_row(self) -> dict[str, Any]:
        """The shape ``role_menus`` rows have, for the code that draws a menu."""
        return {
            "menu_id": 0,
            "title": self.title,
            "description": self.description,
            "style": self.style,
            "mode": self.mode,
            "max_roles": self.max_roles,
            "theme": self.theme,
            "card_template": self.card_template,
            "card_text": self.card_text,
            "hide_title": self.hide_title,
            "hide_banner_title": self.hide_banner_title,
            "show_counts": self.show_counts,
        }

    def option_rows(self) -> list[dict[str, Any]]:
        """The shape ``role_menu_options`` rows have; a new role has id 0."""
        return [
            {
                "role_id": role.role_id or 0,
                "emoji": role.emoji,
                "label": role.name,
                "new": role.is_new,
            }
            for role in self.roles
        ]


class DraftError(ValueError):
    """What a web page sent can not be a menu; the text is for the person."""


def _text(data: dict[str, Any], key: str, longest: int) -> str:
    value = data.get(key) or ""
    if not isinstance(value, str):
        raise DraftError("reload the page and try again")
    # A browser counts a line break as two characters.
    value = value.replace("\r\n", "\n").strip()
    if len(value) > longest:
        raise DraftError(f"that text is too long: {longest} letters at most")
    return value


def _role_from_json(data: Any) -> DraftRole:
    if not isinstance(data, dict):
        raise DraftError("reload the page and try again")
    name, number = _text(data, "name", 100), str(data.get("id") or "")
    if not name:
        raise DraftError("give the new role a name")
    if number and not (number.isascii() and number.isdigit() and len(number) < 21):
        raise DraftError("reload the page and try again")
    emoji = _text(data, "emoji", 64)
    if emoji and not (
        _OWN_EMOJI.fullmatch(emoji) or (len(emoji) <= 16 and not emoji.isascii())
    ):
        raise DraftError(f"{emoji[:20]} is not an emoji")
    color, secondary = data.get("color") or "#99aab5", data.get("secondary") or None
    for colour in (color, secondary):
        if colour and not (isinstance(colour, str) and _COLOUR.fullmatch(colour)):
            raise DraftError("that is not a colour")
    return DraftRole(
        name, int(number) if number else None, emoji or None, color, secondary
    )


def draft_of(recipe: presentation.MenuTemplate) -> RoleMenuDraft:
    """A ready-made menu, its suggested roles included."""
    return RoleMenuDraft(
        title=recipe.title,
        description=recipe.description,
        style=recipe.style,
        mode=recipe.mode,
        theme=recipe.theme,
        template=recipe.key,
        show_counts=recipe.show_counts,
        roles=[
            DraftRole(name=role.name, emoji=role.emoji, color=role.color)
            for role in recipe.roles
        ],
    )


def with_id(role: DraftRole, role_id: int, name: str | None = None) -> DraftRole:
    """*role* now that it exists in the server."""
    return replace(role, role_id=role_id, name=name or role.name)


__all__ = [
    "MAX_MENU_ROLES",
    "MENU_RULES",
    "DraftError",
    "DraftRole",
    "RoleMenuDraft",
    "draft_of",
    "staff_permissions",
    "staff_power",
    "with_id",
]
