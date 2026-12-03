from __future__ import annotations

from rich.markup import escape
from rich.text import Text
from textual.widgets import Static

from ..i18n import I18N
from .theme import theme_color

_MENU_KEYS = (
    "menu_file",
    "menu_edit",
    "menu_view",
    "menu_go",
    "menu_commands",
    "menu_options",
    "menu_help",
)


def _hotkey(label: str, color: str) -> str:
    """Render the first letter of a menu label as a highlighted hotkey."""
    if not label:
        return ""
    return f"[bold {color}]{escape(label[0])}[/]{escape(label[1:])}"


class MenuBar(Static):
    """Classic top menu line, in the spirit of Norton/Midnight Commander."""

    def __init__(self, t: I18N, id: str | None = None) -> None:
        super().__init__(id=id)
        self.t = t
        self._user = ""

    def on_mount(self) -> None:
        self.refresh_theme()

    def set_user(self, user: str) -> None:
        self._user = user
        self._refresh()

    def refresh_theme(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        foreground = theme_color(self, "tui-menu-foreground")
        hotkey = theme_color(self, "tui-menu-hotkey")
        items = "  ".join(_hotkey(self.t(key), hotkey) for key in _MENU_KEYS)
        user = (
            f"   [{foreground}]│ {escape(self._user)}[/]" if self._user else ""
        )
        self.update(
            Text.from_markup(
                f"[bold {foreground}]{escape(self.t('app_title'))}[/]   {items}{user}"
            )
        )
