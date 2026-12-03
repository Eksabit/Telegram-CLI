from __future__ import annotations

from collections.abc import Sequence

from rich.markup import escape
from rich.text import Text
from textual.widgets import Static

from .theme import theme_color


class KeyBar(Static):
    """Bottom function-key bar, like the one in Norton/Midnight Commander."""

    def __init__(
        self,
        items: Sequence[tuple[str, str]],
        id: str | None = None,
    ) -> None:
        super().__init__(id=id)
        self._items = list(items)

    def on_mount(self) -> None:
        self.refresh_theme()

    def set_items(self, items: Sequence[tuple[str, str]]) -> None:
        self._items = list(items)
        self._refresh()

    def refresh_theme(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        key_background = theme_color(self, "tui-key-background")
        key_foreground = theme_color(self, "tui-key-foreground")
        label_foreground = theme_color(self, "tui-menu-foreground")
        parts = [
            (
                f"[bold {key_foreground} on {key_background}] {escape(key)} [/]"
                f"[{label_foreground}] {escape(label)}[/]"
            )
            for key, label in self._items
        ]
        self.update(Text.from_markup("  ".join(parts)))
