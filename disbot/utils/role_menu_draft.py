"""What somebody is putting together before a role menu exists.

Pure state without Discord calls or a database, so Discord and the website can
show the same preview. A role that is not in the server yet has no ``role_id``:
it is only made when the menu is posted.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any

from utils import role_menu_presentation as presentation

#: Discord allows 25 choices in a list and 25 buttons under a message.
MAX_MENU_ROLES = 25

# What makes a role a staff role. A member who could pick it would get this power.
_STAFF_POWERS: tuple[tuple[str, str], ...] = (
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
    ("manage_nicknames", "can rename members"),
    ("mute_members", "can mute members"),
    ("deafen_members", "can deafen members"),
    ("move_members", "can move members"),
    ("mention_everyone", "can ping everyone"),
)


def staff_power(role: object) -> str | None:
    """The strongest thing *role* may do that ordinary members may not, in words."""
    perms = getattr(role, "permissions", None)
    for name, words in _STAFF_POWERS:
        if getattr(perms, name, False) is True:
            return words
    return None


@dataclass(frozen=True)
class DraftRole:
    """One role of the menu; ``role_id`` is ``None`` until it exists."""

    name: str
    role_id: int | None = None
    emoji: str | None = None
    color: str = "#99aab5"
    secondary: str | None = None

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
    "DraftRole",
    "RoleMenuDraft",
    "draft_of",
    "staff_power",
    "with_id",
]
